import json
import io
import random
import zipfile

import numpy as np
import pytest

from cinescout_core.ingest import read_series, IngestError, PHI_KEYWORDS
from cinescout_core.measure import ImageMetrics, measure, offsets_for
from cinescout_core.select import select, load_config, fingerprint_mismatches
from cinescout_core.explain import build_facts, template_report, Fact
from cinescout_core.verify import verify_report, check_sentence
from cinescout_core import pipeline
from cinescout_core.pipeline import analyse, AnalysisFailed

from synth import series_files, FakeSegmenter, dicom_bytes, phantom, ring_masks


# ------------------------------------------------------------------ ingest
def test_orders_by_instance_number_not_filename():
    files = series_files()
    shuffled = [(f"x{random.random()}.dcm", b) for _, b in files]
    random.shuffle(shuffled)
    s, issues = read_series(shuffled)
    assert s.instance_numbers == list(range(1, 14))
    assert not [i for i in issues if i.severity == "block"]


def test_missing_instance_warns_and_keeps_numbering():  # Patient-BVE case
    s, issues = read_series(series_files(skip=(1,)))
    assert s.instance_numbers == list(range(2, 14))
    assert any(i.code == "MISSING_IMAGES" and "1" in i.message for i in issues)


def test_mixed_series_blocks():
    files = series_files(n=6) + series_files(n=6)
    with pytest.raises(IngestError) as e:
        read_series(files)
    assert e.value.issues[0].code == "MIXED_SERIES"


def test_junk_files_skipped():
    files = series_files() + [(".DS_Store", b"junk"), ("DICOMDIR", b"x"), ("notes.txt", b"hello")]
    s, issues = read_series(files)
    assert s.skipped_files == 3
    assert any(i.code == "SKIPPED_FILES" for i in issues)


def test_zip_upload():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for n, b in series_files():
            z.writestr(f"scout/{n}", b)
    s, _ = read_series([("scout.zip", buf.getvalue())])
    assert len(s.images) == 13


def test_not_mr_and_too_few_block():
    with pytest.raises(IngestError) as e:
        read_series(series_files(modality="CT"))
    assert e.value.issues[0].code == "NOT_MR"
    with pytest.raises(IngestError) as e:
        read_series(series_files(n=3))
    assert e.value.issues[0].code == "TOO_FEW"


def test_no_dicom_blocks():
    with pytest.raises(IngestError) as e:
        read_series([("a.txt", b"hello")])
    assert e.value.issues[0].code == "NO_DICOM"


def test_deidentification_removes_phi_and_private_tags(monkeypatch):
    import pydicom
    seen = []
    real = pydicom.dcmread

    def spy(*a, **k):
        ds = real(*a, **k)
        seen.append(ds)
        return ds
    monkeypatch.setattr("cinescout_core.ingest.pydicom.dcmread", spy)
    read_series(series_files(n=6))
    for ds in seen:
        for kw in PHI_KEYWORDS:
            assert kw not in ds, kw
        assert not any(el.tag.is_private for el in ds)


# ------------------------------------------------------------------ measure + select
def _rows(heart=True):
    s, _ = read_series(series_files(heart=heart))
    mask = FakeSegmenter(heart).consensus(s.images)
    rows, _ = measure(s.images, mask, s.instance_numbers, offsets_for(s.instance_numbers, -150, 25))
    return s, rows


def test_phantom_picks_band_free_image():
    _, rows = _rows()
    sel = select(rows, load_config())
    assert sel.image_no == 8 and not sel.abstain
    assert 8 in sel.window and all(abs(w - 8) <= 3 for w in sel.window)
    by = {r.image_no: r for r in rows}
    assert by[8].banded_fraction < by[3].banded_fraction


def test_no_myocardium_abstains():
    _, rows = _rows(heart=False)
    sel = select(rows, load_config())
    assert sel.abstain and "myocardium" in sel.abstain_reason.lower()


def test_protocol_mismatch_two_or_more_abstains():
    _, rows = _rows()
    cfg = load_config()
    assert not select(rows, cfg, protocol_mismatches=1).abstain
    assert select(rows, cfg, protocol_mismatches=2).abstain
    meta = {"sequence": "*fl2d1", "flip_angle": 12, "rows": 256, "columns": 208, "max_instance": 13}
    assert len(fingerprint_mismatches(meta, cfg)) == 2
    ok = {"sequence": "*tfi2d1_99", "flip_angle": 49, "rows": 256, "columns": 230, "max_instance": 13}
    assert fingerprint_mismatches(ok, cfg) == []


@pytest.mark.parametrize("n", [9, 15])
def test_any_number_of_offsets_is_analysed(n):
    res = analyse(series_files(n=n), segmenter=FakeSegmenter(), use_llm=False)
    assert res.n_images == n and res.selection.image_no == 8 and not res.selection.abstain
    # The sweep is not the configured one, so the Hz values are flagged and never given as an instruction.
    assert [i.code for i in res.issues] == ["OFFSETS_ASSUMED"] and "+150 Hz" in res.issues[0].message
    assert not res.protocol.sign_confirmed and res.report.verifier_passed
    text = " ".join(s for sec in res.report.sections for s in sec.sentences)
    assert "set the frequency offset" not in text and "use the image number" in text


def test_sweep_wider_than_the_band_period_asks_for_review():
    # Bands repeat every 250 Hz in the phantom, so image 17 (400 Hz sweep) is nearly as good as image 8.
    res = analyse(series_files(n=17), segmenter=FakeSegmenter(), use_llm=False)
    assert res.selection.abstain and "images 8 and 17" in res.selection.abstain_reason


def test_a_different_length_does_not_add_to_protocol_mismatches():
    res = analyse(series_files(n=9, flip=30.0), segmenter=FakeSegmenter(), use_llm=False)
    assert [i.code for i in res.issues] == ["PROTOCOL_DIFFERS", "OFFSETS_ASSUMED"] and not res.selection.abstain


# ------------------------------------------------------------------ verifier
def _facts():
    s, rows = _rows()
    sel = select(rows, load_config())
    return s, sel, build_facts(rows, sel, sign_confirmed=False, missing=[])


def test_template_passes_verifier():
    s, sel, facts = _facts()
    rep = template_report(facts, sel)
    assert verify_report(rep, facts, s.instance_numbers, False) == []


def test_ina_only_frame_claim_rejected():  # Exp13 regression
    s, sel, facts = _facts()
    by = {f.id: f for f in facts}
    hom = next(f for f in facts if f.kind == "homogeneity")
    r = check_sentence(f"Image 8 is the only frame below 0.08 banding [{hom.id}].", by, set(s.instance_numbers), False)
    assert r is not None


def test_ms_temporal_instability_claim_rejected():  # Exp13/C9 regression
    s, sel, facts = _facts()
    by = {f.id: f for f in facts}
    r = check_sentence("Image 9 shows temporal instability across the cine [F4].", by, set(s.instance_numbers), False)
    assert r and "forbidden" in r


def test_hz_instruction_rejected_while_sign_unconfirmed():
    s, sel, facts = _facts()
    by = {f.id: f for f in facts}
    off = next(f for f in facts if f.kind == "offset")
    sent = f"Set the scanner to +25 Hz [{off.id}]."
    assert check_sentence(sent, by, set(s.instance_numbers), False)
    assert check_sentence(sent, by, set(s.instance_numbers), True) is None


def test_uncited_unknown_and_wrong_numbers_rejected():
    s, sel, facts = _facts()
    by = {f.id: f for f in facts}
    imgs = set(s.instance_numbers)
    assert check_sentence("Image 8 is good.", by, imgs, False) == "no fact cited"
    assert "unknown" in check_sentence("Image 8 is good [F99].", by, imgs, False)
    hom = next(f for f in facts if f.kind == "homogeneity")
    assert "number" in check_sentence(f"Image 8 has homogeneity 0.123 [{hom.id}].", by, imgs, False)
    assert "does not exist" in check_sentence(f"Image 42 is fine [{hom.id}].", by, imgs, False)


def test_measurement_attributed_to_another_image_rejected():  # found in mid-defense verification
    s, sel, facts = _facts()
    by = {f.id: f for f in facts}
    hom = next(f for f in facts if f.kind == "homogeneity")
    n, v = hom.images[0], hom.value
    imgs = set(s.instance_numbers)
    assert check_sentence(f"Image {n} has homogeneity {v} [{hom.id}].", by, imgs, False) is None
    assert "not in the cited facts" in check_sentence(f"Image {n - 1} has homogeneity {v} [{hom.id}].", by, imgs, False)


def test_tied_regions_caveat_names_its_images_and_passes_verifier():
    from dataclasses import replace
    s, rows = _rows()
    sel = replace(select(rows, load_config()), abstain=True, abstain_code="rival",
                  abstain_reason="Two separate regions look equally good (images 8 and 2).")
    facts = build_facts(rows, sel, sign_confirmed=False, missing=[])
    assert next(f for f in facts if f.kind == "abstain").images == [8, 2]
    assert verify_report(template_report(facts, sel), facts, s.instance_numbers, False) == []


# ------------------------------------------------------------------ pipeline
def test_analyse_end_to_end_template():
    stages = []
    res = analyse(series_files(), progress=stages.append, segmenter=FakeSegmenter(), use_llm=False)
    assert stages == ["reading", "checking", "segmenting", "measuring", "selecting", "explaining"]
    assert res.selection.image_no == 8 and res.report.source == "template" and res.report.verifier_passed
    assert len(res.images) == 13 and res.images[0].image_png.startswith("data:image/png;base64,")
    assert res.protocol.sign_confirmed is True and res.selection.offset_hz == -25.0  # shipped config: inverted (GT sheet)
    seg = res.segmentation
    assert seg and seg.agreement_png.startswith("data:image/png") and len(seg.dice) == 13 and seg.heart_box
    assert seg.labels_png.startswith("data:image/png") and seg.lv_pixels > 0 and seg.myo_pixels > 0


def test_analyse_block_raises():
    with pytest.raises(AnalysisFailed) as e:
        analyse(series_files(n=3), segmenter=FakeSegmenter(), use_llm=False)
    assert e.value.issues[0].code == "TOO_FEW"


def _written(writer):
    return analyse(series_files(), segmenter=FakeSegmenter(), use_llm=True, use_arbitration=False, writer=writer).report


def _ids(user):
    """The fact IDs a model would read in the prompt."""
    facts = json.loads(user)["facts"]
    pick = next(f["id"] for f in facts if f["fact"] == "recommended image")
    hom = next(f["id"] for f in facts if f["fact"] == "homogeneity of image 8")
    rank = next(f["id"] for f in facts if f["fact"].startswith("images ranked by homogeneity"))
    return pick, hom, rank


def test_llm_failure_falls_back_to_template():
    def boom(system, user):
        raise TimeoutError
    rep = _written(boom)
    assert rep.source == "template" and rep.llm_attempted and rep.llm_error == "TimeoutError" and rep.verifier_passed
    assert {"evidence", "alternatives"} <= {s.key for s in rep.sections}


def test_unverified_llm_text_never_shown():
    rep = _written(lambda s, u: json.dumps({"evidence": ["Image 8 is definitely safe for diagnosis [F1]."],
                                            "weighing": [], "alternatives": []}))
    assert rep.source == "template" and rep.llm_rounds == 2 and rep.failed_claims
    assert all("safe" not in s for sec in rep.sections for s in sec.sentences)


def test_reasoning_leaves_the_last_requests_of_the_day_to_arbitration(monkeypatch):
    from cinescout_core import arbitrate
    monkeypatch.setattr(pipeline, "groq_call", lambda t: pytest.fail("must not call the LLM"))
    arbitrate._note_quota({"x-ratelimit-remaining-requests": "3"})
    try:
        rep = _written(None)
        assert rep.source == "template" and "quota" in rep.llm_error
        monkeypatch.setattr(arbitrate.time, "time", lambda: arbitrate._quota[1] + 3600)
        assert not arbitrate.quota_is_low()
    finally:
        arbitrate._quota = None


def test_one_refused_sentence_does_not_cost_a_second_request():
    asked = []

    def writer(system, user):
        asked.append(1)
        pick, hom, rank = _ids(user)
        ok = f"Image 8 has the highest homogeneity [{pick},{hom},{rank}]."
        return json.dumps({"evidence": [ok, f"Image 3 has the highest homogeneity [{pick},{rank}]."], "weighing": [ok],
                           "alternatives": [ok]})
    rep = _written(writer)
    assert rep.source == "llm" and len(asked) == 1 and len(rep.failed_claims) == 1


def test_llm_repairs_a_refused_sentence_and_the_rest_stays_template():
    asked = []

    def writer(system, user):
        asked.append(user)
        pick, hom, rank = _ids(user)
        n = 8 if len(asked) > 1 else 3      # the first draft credits the wrong image
        return json.dumps({"evidence": [f"Image {n} has the highest homogeneity [{pick},{hom},{rank}]."],
                           "weighing": [f"Image 8 was chosen because its signal is the most even [{pick},{rank}]."],
                           "alternatives": []})
    rep = _written(writer)
    by = {s.key: s for s in rep.sections}
    assert rep.source == "llm" and rep.llm_rounds == 2 and rep.model
    assert by["evidence"].source == by["weighing"].source == "llm"
    assert by["evidence"].sentences[0].startswith("Image 8")
    assert by["alternatives"].source == by["recommendation"].source == "template"
    assert any("Image 3" in f.sentence for f in rep.failed_claims) and "rejected_sentences" in asked[1]


def test_hz_values_are_not_given_to_the_reasoning_llm():
    seen = []
    _written(lambda s, u: seen.append(u) or "{}")
    assert "Hz" not in seen[0] and "Jane" not in seen[0] and "image_png" not in seen[0]


@pytest.mark.parametrize("sentence, problem", [
    ("Image 7 has homogeneity {h8} [F1].", "not a measurement of image 7"),
    ("Image 7 has more even signal than image 8 [F1].", "wrong way round"),
    ("Image 8 was chosen although its signal is less even than that of image 7 [F1].", "wrong way round"),
    ("Image 7 has a higher homogeneity [F1].", "wrong way round"),
    ("Image 8 is the only image within the limit [F1].", "only one image"),
    ("The neural ranker also favours image 8 [F1].", "was not run"),
    ("The banding detector ranked image 8 first [F1].", "named image 7"),
    ("Both tools agree on image 8 [F1].", "did not name the same"),
    ("Image 2 is within the banding limit [F1].", "above the banding limit"),
    ("We recommend image 7 [F1].", "recommended image is 8"),
    ("Image 8 has the most even signal, at +25 Hz [F1].", "Hz"),
])
def test_reasoning_must_agree_with_the_measurements(sentence, problem):
    from cinescout_core.reason import check_reasoning
    rows = _rows()[1]
    h8 = f"{next(r.homogeneity for r in rows if r.image_no == 8):.3f}"
    # One fact that "covers" every image and number, so only the stricter reasoning rules can object.
    fact = Fact("F1", "rank_homogeneity", "everything", [x for r in rows for x in (r.homogeneity, r.banded_fraction)] + [25],
                "", [r.image_no for r in rows])
    votes = {"homogeneity": 8, "banding": 7}
    why = check_reasoning(sentence.format(h8=h8), {"F1": fact}, rows, votes, 8, 0.08, True)
    assert why and problem in why
    ok = ["Although image 7 has less banding than image 2, image 8 has the most even signal [F1].",
          "Image 2 has more banding than image 8 and is above the banding limit [F1].",
          f"Image 8 has homogeneity {h8} [F1].", "Image 7 has less even signal than image 8 [F1].",
          "The homogeneity measure favours image 8, while the banding detector favours image 7 [F1]."]
    assert [check_reasoning(x, {"F1": fact}, rows, votes, 8, 0.08, True) for x in ok] == [None] * 5


@pytest.mark.parametrize("sentence, true", [   # image 6: 0.52 even, 6.6% banded, depth 0.44; image 9: 0.67, 6.9%, 0.45
    ("Image 9 has more even signal and less banding than image 6.", False),
    ("Image 9 has a shallower dark band than image 6.", False),
    ("Image 9 shows weaker banding than image 6.", False),
    ("Compared with image 6, image 9 has less banding.", False),
    ("Image 9 has more even signal than image 6, but a lower band depth.", False),
    ("Image 9 has more even signal than image 6.", True),
    ("Image 6 has less even signal but less banding than image 9.", True),
    ("Image 9 has more even signal but slightly more banding than image 6.", True),
    ("Compared with image 6, image 9 has more even signal and a deeper dark band.", True),
    ("Image 9 does not have less banding than image 6.", True),
    ("Image 9 has more even signal than image 6, so it is recommended.", True),
])
def test_every_comparison_in_a_sentence_is_checked(sentence, true):
    from cinescout_core.reason import wrong_comparison
    why = wrong_comparison(sentence, {6: .519, 9: .668}, {6: .066, 9: .069}, {6: .441, 9: .454})
    assert (why is None) is true


def test_a_false_second_comparison_is_refused_by_the_full_check():
    from cinescout_core.reason import check_reasoning
    rows = [ImageMetrics(6, -25, .519, .066, .441, 100, 25), ImageMetrics(9, 50, .668, .069, .454, 100, 25)]
    fact = Fact("F1", "rank_banding", "everything", [.519, .066, .668, .069], "", [6, 9])
    check = lambda s: check_reasoning(s, {"F1": fact}, rows, {}, 9, 0.08, True)  # noqa: E731
    assert "wrong way round" in check("Image 9 has more even signal and less banding than image 6 [F1].")
    assert check("Image 9 has more even signal but more banding than image 6 [F1].") is None


def test_missing_image_caveat_passes_verifier():  # Patient-BVE type: instance 1 absent
    res = analyse(series_files(skip=(1,)), segmenter=FakeSegmenter(), use_llm=False)
    assert res.report.verifier_passed and not res.report.failed_claims
    assert any("Image 1 was missing" in s for sec in res.report.sections for s in sec.sentences)


def test_inverted_sign_convention_flips_displayed_hz(monkeypatch):
    from cinescout_core import select as sel_mod
    real = sel_mod.load_config

    def inverted():
        c = real()
        c["protocol"]["sign_convention"] = "inverted"
        return c
    monkeypatch.setattr(pipeline, "load_config", inverted)
    res = analyse(series_files(), segmenter=FakeSegmenter(), use_llm=False)
    assert res.selection.image_no == 8 and res.selection.offset_hz == -25.0
    assert res.protocol.sign_confirmed
    rec = res.report.sections[0]["sentences"] if isinstance(res.report.sections[0], dict) else res.report.sections[0].sentences
    assert any("set the frequency offset to -25 Hz" in s for s in rec)
    assert res.report.verifier_passed and not res.report.failed_claims


def test_shipped_config_uses_gt_sheet_sign():
    from cinescout_core.select import load_config
    assert load_config()["protocol"]["sign_convention"] == "inverted"


def test_segmentation_block_reports_agreement_and_crop():
    import numpy as np
    from cinescout_core.segment import dice_to_consensus
    from cinescout_core.render import heart_box
    cons = np.zeros((40, 40), np.uint8); cons[10:20, 10:20] = 2
    other = np.zeros_like(cons); other[10:20, 10:15] = 2
    assert dice_to_consensus([cons, other], cons) == [1.0, round(2 * 50 / 150, 3)]
    box = heart_box(cons)
    assert box is not None and 0 <= box[0] < 0.25 and box[2] > 0.5 - 1e-6
    assert heart_box(np.zeros_like(cons)) is None


def test_empty_neural_scores_never_run_the_installed_ranker(monkeypatch):
    """Evaluations pass {} so a NEURAL_VOTER=on in .env can't add a model trained on the evaluated patients."""
    from cinescout_core import pipeline

    def boom(*a):
        raise AssertionError("installed ranker must not run")
    monkeypatch.setattr(pipeline, "_neural_scores", boom)
    res = analyse(series_files(), segmenter=FakeSegmenter(), use_llm=False, use_arbitration=False, neural_scores={})
    assert "neural" not in {v.key for v in res.decision.votes if v.enabled}


def _neural_on(monkeypatch, scores):
    calls = []
    monkeypatch.setattr(pipeline, "neural_default", lambda cfg: True)
    monkeypatch.setattr(pipeline, "_neural_scores", lambda images, numbers: calls.append(1) or scores)
    return calls


def test_neural_switch_overrides_the_server_default(monkeypatch):
    calls = _neural_on(monkeypatch, {8: 1.0})
    kw = dict(segmenter=FakeSegmenter(), use_llm=False, use_arbitration=False)
    voted = lambda res: "neural" in {v.key for v in res.decision.votes if v.enabled}  # noqa: E731
    assert not voted(analyse(series_files(), neural=False, **kw)) and not calls
    assert voted(analyse(series_files(), neural=True, **kw)) and voted(analyse(series_files(), **kw)) and len(calls) == 2


def test_neural_failure_is_reported_and_two_tools_vote(monkeypatch):
    _neural_on(monkeypatch, None)
    res = analyse(series_files(), segmenter=FakeSegmenter(), use_llm=False, use_arbitration=False)
    assert res.selection.image_no == 8 and [i.code for i in res.issues] == ["NEURAL_UNAVAILABLE"]


def test_neural_needs_its_weights(monkeypatch, tmp_path):
    monkeypatch.setenv("NEURAL_VOTER", "on")
    monkeypatch.setenv("NEURAL_WEIGHTS", str(tmp_path / "none.pt"))
    cfg = load_config()
    assert not pipeline.neural_available(cfg) and not pipeline.neural_default(cfg)


def test_missing_citations_are_completed_but_claims_are_still_checked():
    from cinescout_core.reason import check_reasoning, complete_citations
    _, sel, facts = _facts()
    rows = _rows()[1]
    by, nb = {f.id: f for f in facts}, next(f for f in facts if f.kind == "neighbour")
    n = nb.images[0]
    check = lambda s: check_reasoning(complete_citations(s, facts, 8), by, rows, {}, 8, None, True)  # noqa: E731
    good = f"Image {n} has less even signal than image 8 [{nb.id}]."
    assert check_reasoning(good, by, rows, {}, 8, None, True) and check(good) is None
    assert "wrong way" in check(f"Image {n} has more even signal than image 8 [{nb.id}].")
    assert check("Image 8 was chosen.") == "no fact cited"


def test_region_colours_match_the_anatomy():
    """Label 1 is the blood pool inside the ring. Older research code called it RV, so the order is pinned here."""
    import base64
    import io
    from PIL import Image
    from cinescout_core.render import LABEL_RGB, render_labels
    from cinescout_core.segment import LV, MYO, RV
    blood, myo = ring_masks()
    mask = np.zeros(blood.shape, np.uint8)
    mask[myo], mask[blood], mask[100:110, 20:30] = MYO, LV, RV
    png = render_labels(mask).split(",", 1)[1]
    rgba = np.asarray(Image.open(io.BytesIO(base64.b64decode(png))))
    y, x = (int(v.mean()) for v in np.nonzero(blood))       # centre of the ring
    assert tuple(rgba[y, x, :3]) == LABEL_RGB[LV] == (255, 200, 0)
    assert tuple(rgba[105, 25, :3]) == LABEL_RGB[RV] == (50, 100, 255)
    assert (rgba[mask == 0, 3] == 0).all() and (rgba[mask != 0, 3] > 0).all()


def test_only_the_muscle_is_scored():
    """Changing the blood pools must not move the selector's numbers (they are studied separately, not scored)."""
    from cinescout_core.measure import measure, offsets_for
    blood, myo = ring_masks()
    mask = np.zeros(blood.shape, np.uint8)
    mask[myo], mask[blood] = 2, 1
    images = [phantom(hz, i).astype(float) for i, hz in enumerate(offsets_for(list(range(1, 14)), -150, 25))]
    dark_pool = [np.where(blood, 0.2 * im, im) for im in images]
    nums, offs = list(range(1, 14)), offsets_for(list(range(1, 14)), -150, 25)
    a, b = (measure(x, mask, nums, offs)[0] for x in (images, dark_pool))
    assert [(r.homogeneity, r.banded_fraction, r.trough_depth) for r in a] == [(r.homogeneity, r.banded_fraction, r.trough_depth) for r in b]


def test_muscle_without_signal_scores_worst_not_best():
    _, myo = ring_masks()
    mask = np.where(myo, 2, 0).astype(np.uint8)
    good = phantom(25).astype(float)
    dark = np.where(myo, 0.0, good)
    rows, _ = measure([good, dark], mask, [1, 2], [0.0, 25.0])
    assert rows[1].homogeneity == 0.0 and rows[1].banded_fraction == 1.0 and rows[1].trough_depth == 1.0
    assert rows[0].homogeneity > 0.9


# ------------------------------------------------------------------ verifier: signs, lists and ranges
_LISTED = {"F1": Fact("F1", "window", "", [7, 9], "", [7, 9]), "F2": Fact("F2", "offset", "", -25.0, "Hz", [8]),
           "F3": Fact("F3", "count", "", 12, "", [7, 8])}


@pytest.mark.parametrize("sentence, ok", [
    ("Image 8 is at -25 Hz [F2].", True), ("Image 8 is at −25 Hz [F2].", True), ("Images are 25 Hz apart [F2].", True),
    ("Image 8 is at +25 Hz [F2].", False),
])
def test_an_offset_with_the_wrong_sign_is_refused(sentence, ok):
    assert (check_sentence(sentence, _LISTED, set(range(1, 14)), True) is None) is ok


@pytest.mark.parametrize("sentence", [  # 12 is a value of F3, so it used to pass as a number
    "Images 7, 8, and 12 are even [F3].", "Images 7 or 12 are even [F3].", "Images 7 through 12 are even [F3].",
])
def test_every_way_of_listing_images_is_checked(sentence):
    assert "image" in check_sentence(sentence, _LISTED, set(range(1, 14)), True)


def test_a_range_also_speaks_for_the_images_inside_it():
    assert check_sentence("Images 7 to 9 are even [F1].", _LISTED, set(range(1, 14)), True) == "image 8 is not in the cited facts"
    assert check_sentence("Images 7 to 9 are even [F1].", _LISTED, {7, 9}, True) is None  # 8 was never uploaded


@pytest.mark.parametrize("sentence", [
    "Set the frequency offset to 12.5 Hz [F1].", "Set the frequency offset to +12.5 Hz [F1].",
    "Enter 12.5 hertz on the scanner [F1].", "Use image 8, at 12.5Hz [F1]."])
def test_a_decimal_or_spelled_out_hz_instruction_is_refused_too(sentence):
    """The decimal point used to end the search, so "12.5 Hz" passed where "12 Hz" was refused."""
    f = {"F1": Fact("F1", "offset", "offset of image 8", 12.5, "Hz", [8])}
    assert "Hz instruction" in check_sentence(sentence, f, {8}, sign_confirmed=False)
    assert check_sentence(sentence, f, {8}, sign_confirmed=True) is None


def test_a_hz_value_that_is_no_instruction_still_passes():
    f = {"F1": Fact("F1", "null_distance", "null distance of image 8", 37.5, "Hz", [8])}
    for s in ("The offset of image 8 is 37.5 Hz away from its dark band [F1].",
              "Use image 8 [F1]. Its dark band is 37.5 Hz away [F1]."):
        assert check_sentence(s, f, {8}, sign_confirmed=False) is None


def test_the_sign_is_checked_when_hertz_is_spelled_out():
    f = {"F1": Fact("F1", "offset", "offset of image 8", -25.0, "Hz", [8])}
    assert "wrong sign" in check_sentence("The offset of image 8 is +25 hertz [F1].", f, {8}, sign_confirmed=True)


@pytest.mark.parametrize("skip, sentence", [
    ((), "Images 7 to 9 are also acceptable"), ((9,), "Images 7, 8 and 10 are also acceptable")])
def test_a_missing_image_is_not_called_acceptable(skip, sentence):
    rows = [ImageMetrics(n, -150 + 25.0 * (n - 1), h, 0.0, 0.1, 100.0, 50.0)
            for n, h in zip(range(6, 12), (0.5, 0.88, 0.9, 0.89, 0.5 if not skip else 0.87, 0.5)) if n not in skip]
    sel = select(rows, load_config())
    facts = build_facts(rows, sel, True, list(skip))
    report = template_report(facts, sel)
    assert any(s.startswith(sentence) for s in report[0]["sentences"])
    assert verify_report(report, facts, [r.image_no for r in rows], True) == []
