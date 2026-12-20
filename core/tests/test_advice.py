"""Scanner advice (beta): when it speaks, what it may say, and that it never changes the pick."""
import pytest

from cinescout_core import pipeline
from cinescout_core.advice import load_advice_config, scanner_advice
from cinescout_core.explain import build_facts
from cinescout_core.measure import ImageMetrics
from cinescout_core.pipeline import analyse
from cinescout_core.select import load_config, select
from cinescout_core.verify import check_sentence

from synth import FakeSegmenter, series_files

CFG = load_config()


def _run(banded, hom=None, missing=(), drop=()):
    hom = hom or [0.9 - b for b in banded]
    rows = [ImageMetrics(i, 25.0 * i, h, b, 0.3, 300.0, 50.0)
            for i, (b, h) in enumerate(zip(banded, hom), 1) if i not in drop]
    sel = select(rows, CFG)
    facts = build_facts(rows, sel, True, list(missing), limit=0.08)
    advice, extra = scanner_advice(rows, sel, CFG, facts, list(missing), True)
    by_id = {f.id: f for f in facts + extra}
    assert len(by_id) == len(facts) + len(extra)
    for s in advice.findings:
        assert check_sentence(s, by_id, {r.image_no for r in rows}, True) is None, s
    return advice, sel


def test_a_good_scout_gets_no_advice():
    a, _ = _run([.3, .1, .02, .01, .02, .1, .3])
    assert a.level == "none" and a.steps == [] and a.checks == [] and len(a.findings) == 1


def test_every_offset_banded_asks_for_a_shim_first_and_gre_last():
    a, _ = _run([.3, .2, .12, .091, .15, .2, .3])
    assert a.level == "reshim"
    assert a.steps[0]["title"].startswith("Re-shim") and "gradient-echo" in a.steps[-1]["title"]
    assert "above the banding limit of 8%" in a.findings[0] and "image 4, with 9.1%" in a.findings[1]
    assert a.checks


@pytest.mark.parametrize("lowest, level", [(.08, "consider"), (.0801, "reshim"), (.06, "none"), (.061, "consider")])
def test_the_limits_are_those_of_the_selector(lowest, level):
    assert _run([.3, .2, lowest, .2, .3])[0].level == level


def test_uneven_signal_alone_is_enough():
    a, _ = _run([.07, .05, .07], hom=[.40, .45, .41])
    assert a.level == "reshim" and "0.450, below 0.5" in a.findings[-1]
    assert not any("Every image is above" in s for s in a.findings)


def test_best_offset_at_the_end_asks_to_recentre():
    a, sel = _run([.2, .15, .1, .05, .01])
    assert sel.image_no == 5 and a.level == "recentre"


def test_end_pick_is_ignored_when_an_inner_image_has_less_banding():
    a, sel = _run([.05, .03, .01, .05, .1], hom=[.9, .7, .8, .6, .5])
    assert sel.image_no == 1 and a.level == "none"


def test_the_end_of_an_incomplete_upload_is_not_the_end_of_the_scout():
    assert _run([.2, .15, .1, .05, .01, .2], missing=[6], drop=[6])[0].level == "none"


def test_missing_images_are_mentioned_before_a_rescan():
    a, _ = _run([.3, .2, .12, .2, .3], missing=[3], drop=[3])
    assert a.level == "reshim" and "check the full scout first" in a.findings[-1]


def test_no_heart_asks_for_the_slice_position():
    r = analyse(series_files(heart=False), segmenter=FakeSegmenter(heart=False), use_llm=False, use_arbitration=False)
    assert r.advice.level == "position" and r.advice.findings and r.advice.steps


def test_it_runs_after_the_pick_and_never_changes_it(monkeypatch):
    args = dict(segmenter=FakeSegmenter(), use_llm=False, use_arbitration=False)
    files = series_files()
    on = analyse(files, **args)
    assert on.advice.level == "none"
    monkeypatch.setattr(pipeline, "scanner_advice", lambda *a, **k: 1 / 0)   # a fault in the beta
    off = analyse(files, **args)
    assert off.advice is None and off.selection == on.selection and off.report == on.report


def test_every_step_names_known_sources():
    c = load_advice_config()
    for keys in c["plans"].values():
        for k in keys:
            assert all(s in c["sources"] for s in c["steps"][k]["sources"])
