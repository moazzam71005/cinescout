import io
import random
import zipfile

import pytest

from cinescout_core.ingest import read_series, IngestError, PHI_KEYWORDS
from cinescout_core.measure import measure, offsets_for
from cinescout_core.select import select, load_config, fingerprint_mismatches
from cinescout_core.explain import build_facts, template_report, Fact
from cinescout_core.verify import verify_report, check_sentence
from cinescout_core import pipeline
from cinescout_core.pipeline import analyse, AnalysisFailed

from synth import series_files, FakeSegmenter, dicom_bytes, phantom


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


def test_llm_failure_falls_back_to_template(monkeypatch):
    def boom(facts, timeout=12.0):
        raise TimeoutError
    monkeypatch.setattr(pipeline, "llm_report", boom)
    res = analyse(series_files(), segmenter=FakeSegmenter(), use_llm=True)
    assert res.report.source == "template" and res.report.llm_attempted and res.report.llm_error == "TimeoutError"


def test_unverified_llm_text_never_shown(monkeypatch):
    monkeypatch.setattr(pipeline, "llm_report", lambda facts, timeout=12.0: [
        {"title": "Recommendation", "sentences": ["Image 8 is definitely safe for diagnosis [F1]."]}])
    res = analyse(series_files(), segmenter=FakeSegmenter(), use_llm=True)
    assert res.report.source == "template"
    assert all("safe" not in s for sec in res.report.sections for s in sec.sentences)


def test_verified_llm_text_is_shown(monkeypatch):
    def good(facts, timeout=12.0):
        pick = next(f for f in facts if f.kind == "pick")
        return [{"title": "Recommendation", "sentences": [f"Use image {pick.value} [{pick.id}]."]}]
    monkeypatch.setattr(pipeline, "llm_report", good)
    res = analyse(series_files(), segmenter=FakeSegmenter(), use_llm=True)
    assert res.report.source == "llm"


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
