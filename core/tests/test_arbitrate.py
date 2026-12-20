"""Selector v0.2: tool votes -> consistency check -> gated LLM arbitration -> audit (research Exp 13/18)."""
import json

import pytest

from cinescout_core.arbitrate import decide, cast_votes, consistency
from cinescout_core.explain import build_evidence, build_facts, template_report
from cinescout_core.measure import ImageMetrics
from cinescout_core.select import select, load_config
from cinescout_core.verify import verify_report

CFG = load_config()


def rows(hom: dict[int, float], bfm: dict[int, float]):
    return [ImageMetrics(i, -150 + (i - 1) * 25.0, hom.get(i, 0.5), bfm.get(i, 0.2), 0.3, 100.0, 50.0)
            for i in range(1, 14)]


# image 8 is most homogeneous but carries some banding; image 5 is band-free and nearly as even -> tools disagree
DIVERGENT = rows({7: 0.80, 8: 0.86, 9: 0.79, 5: 0.84, 4: 0.7, 6: 0.7},
                 {7: 0.05, 8: 0.03, 9: 0.06, 5: 0.0, 4: 0.09, 6: 0.04})
CONSENSUS = rows({7: 0.85, 8: 0.9, 9: 0.84}, {7: 0.0, 8: 0.0, 9: 0.01})


def run(r, llm=None, use_llm=True):
    sel = select(r, CFG)
    return sel, *decide(r, sel, CFG, lambda v, c: build_evidence(r, True, [], v, c, CFG["arbitration"]["reject_bfm"]), list(range(1, 14)), True,
                        llm=llm, use_llm=use_llm)


def picker(image, cite_candidate=True, extra=None):
    def llm(system, user):
        facts = json.loads(user)["facts"]
        f = next(f for f in facts if f["kind"] == "candidate" and f["images"] == [image])
        h, b = f["value"]
        sents = [f"Image {image} has homogeneity {h} with {b * 100:.1f}% of the heart muscle banded [{f['id']}]."]
        return json.dumps({"recommended_image": image, "confidence": "medium", "rationale": sents + (extra or [])})
    return llm


def boom(system, user):
    raise AssertionError("LLM must not be called when the tools agree")


def test_neural_ranker_slot_is_shown_disabled():
    sel = select(CONSENSUS, CFG)
    v = {x.key: x for x in cast_votes(CONSENSUS, sel, CFG)}
    assert v["neural"].enabled is False and "Not enabled" in v["neural"].note
    assert v["homogeneity"].image_no == 8 and v["banding"].image_no == 8


def test_consensus_never_calls_llm():
    _, sel, dec = run(CONSENSUS, llm=boom)
    assert dec.status == "consensus" and dec.route == "deterministic" and sel.image_no == 8


def test_divergent_is_arbitrated_and_report_verifies():
    _, sel, dec = run(DIVERGENT, llm=picker(5))
    assert dec.status == "divergent" and dec.route == "llm"
    assert dec.stage_a_image == 8 and sel.image_no == dec.final_image == 5 and not sel.abstain
    assert 5 in dec.candidates and 8 in dec.candidates
    facts = build_facts(DIVERGENT, sel, True, [], dec.votes, dec.candidates, dec, CFG["arbitration"]["reject_bfm"])
    report = template_report(facts, sel, dec)
    assert not verify_report(report, facts, list(range(1, 14)), True)
    text = " ".join(s for sec in report for s in sec["sentences"])
    assert "favoured by" in text and "LLM arbitrator" in text and dec.rationale[0] in text


def test_llm_choice_outside_candidates_is_rejected():
    def bad(system, user):
        return json.dumps({"recommended_image": 4, "confidence": "high", "rationale": ["Image 4 [F1]."]})
    _, sel, dec = run(DIVERGENT, llm=bad)
    assert dec.route == "llm_rejected" and sel.image_no == 8


def test_unverified_rationale_sentence_dropped_or_rejected():
    _, sel, dec = run(DIVERGENT, llm=picker(5, extra=["Image 5 is 99% perfect [F1]."]))
    assert dec.route == "llm" and len(dec.rationale) == 1
    assert any("removed" in n for n in dec.audit_notes)


def test_false_comparison_in_the_rationale_is_dropped():
    def llm(system, user):
        facts = {f["images"][0]: f["id"] for f in json.loads(user)["facts"] if f["kind"] == "candidate"}
        d = json.loads(picker(5)(system, user))
        d["rationale"] += [f"Image 5 has more even signal than image 8 [{facts[5]},{facts[8]}].",
                           f"Image 5 has less even signal than image 8 [{facts[5]},{facts[8]}]."]
        return json.dumps(d)
    _, _, dec = run(DIVERGENT, llm)
    assert dec.route == "llm" and len(dec.rationale) == 2 and "less even" in dec.rationale[1]
    assert any("wrong way round" in n for n in dec.audit_notes)


def test_no_key_keeps_stage_a_with_verified_caveat():
    _, sel, dec = run(DIVERGENT, use_llm=False)
    assert dec.route == "llm_unavailable" and sel.image_no == 8
    facts = build_facts(DIVERGENT, sel, True, [], dec.votes, dec.candidates, dec, CFG["arbitration"]["reject_bfm"])
    report = template_report(facts, sel, dec)
    assert not verify_report(report, facts, list(range(1, 14)), True)
    assert any("no arbitration result" in s.lower() for sec in report for s in sec["sentences"])


def test_llm_error_falls_back():
    def down(system, user):
        raise TimeoutError
    _, sel, dec = run(DIVERGENT, llm=down)
    assert dec.route == "llm_error" and sel.image_no == 8


def test_heavily_banded_image_never_a_candidate():
    _, sel, dec = run(DIVERGENT, use_llm=False)
    by = {r.image_no: r for r in DIVERGENT}
    assert all(by[c].banded_fraction <= CFG["arbitration"]["reject_bfm"] for c in dec.candidates)


def test_rationale_citing_limit_and_ranking_facts_passes():
    def llm(system, user):
        facts = json.loads(user)["facts"]
        lim = next(f for f in facts if f["kind"] == "rule")
        rk = next(f for f in facts if f["kind"] == "rank_candidates_banding")
        return json.dumps({"recommended_image": 5, "confidence": "high", "rationale": [
            f"Image 5 has the lowest banded fraction of the candidates [{rk['id']}].",
            f"Every candidate stays under the 8% banding limit [{lim['id']}]."]})
    _, sel, dec = run(DIVERGENT, llm=llm)
    assert dec.route == "llm" and len(dec.rationale) == 2 and not dec.audit_notes


def test_neural_scores_add_a_third_vote_that_can_trigger_arbitration():
    sel = select(CONSENSUS, CFG)
    agree = {i: (0.5 if i == 8 else 0.04) for i in range(1, 14)}
    v = {x.key: x for x in cast_votes(CONSENSUS, sel, CFG, agree)}
    assert v["neural"].enabled and v["neural"].image_no == 8
    assert consistency(CONSENSUS, sel, list(v.values()), CFG) == "consensus"
    far = {i: (0.5 if i == 11 else 0.04) for i in range(1, 14)}
    votes = cast_votes(CONSENSUS, sel, CFG, far)
    assert consistency(CONSENSUS, sel, votes, CFG) == "divergent"   # neural disagrees by 3 images
    _, dec = decide(CONSENSUS, sel, CFG, lambda v, c: build_evidence(CONSENSUS, True, [], v, c, 0.08),
                    list(range(1, 14)), True, llm=picker(8), use_llm=True, neural=far)
    assert dec.route == "llm" and dec.final_image == 8


def test_bilstm_ranker_shapes_and_training_step():
    import torch
    from cinescout_core import neural
    x = [torch.randn(13, neural.FEAT_DIM) for _ in range(3)]
    m = neural.train(x, [6, 7, 5], epochs=2)
    s = neural.scores(m, x[0], list(range(1, 14)))
    assert list(s) == list(range(1, 14)) and abs(sum(s.values()) - 1) < 1e-3


def test_nullmap_voter_picks_largest_null_distance_and_is_off_in_shipped_config():
    from dataclasses import replace
    from cinescout_core.select import CONFIG_DIR
    r = [replace(x, null_distance_hz={6: 75.0, 7: 100.0, 8: 100.0}.get(x.image_no, 25.0)) for x in CONSENSUS]
    sel = select(r, CFG)
    assert "nullmap" not in {v.key for v in cast_votes(r, sel, CFG)}   # not even listed as a disabled tool
    exp = load_config(CONFIG_DIR / "selector_v0_2_nullmap.yaml")
    v = {x.key: x for x in cast_votes(r, sel, exp)}
    assert v["nullmap"].enabled and v["nullmap"].image_no == 8   # tie 7/8 at 100 Hz -> higher homogeneity


def _fake_groq(monkeypatch, replies):
    """Serve `replies` (status, headers) in order; returns the recorded sleeps and the number of requests."""
    import httpx
    from cinescout_core import arbitrate
    seen = {"slept": [], "requests": 0}

    def post(url, **kw):
        status, headers = replies[seen["requests"]]
        seen["requests"] += 1
        seen["max_tokens"] = kw["json"].get("max_tokens")
        return httpx.Response(status, headers=headers, request=httpx.Request("POST", url),
                              json={"choices": [{"message": {"content": "{}"}}]})
    monkeypatch.setenv("LLM_API_KEY", "test")
    monkeypatch.delenv("LLM_MAX_RETRY_WAIT_S", raising=False)
    monkeypatch.setattr(arbitrate.httpx, "post", post)
    monkeypatch.setattr(arbitrate.time, "sleep", seen["slept"].append)
    return seen


def test_short_rate_limit_is_waited_out_once(monkeypatch):
    from cinescout_core.arbitrate import groq_call
    seen = _fake_groq(monkeypatch, [(429, {"retry-after": "3"}), (200, {})])
    assert groq_call(12)("s", "u") == "{}"
    assert seen == {"slept": [3.0], "requests": 2, "max_tokens": 480}


def test_answer_length_is_capped(monkeypatch):
    """Without max_tokens the provider assumes 2,048 output tokens and refuses a model limited to 1,000 a minute."""
    from cinescout_core.arbitrate import groq_call
    seen = _fake_groq(monkeypatch, [(200, {})])
    monkeypatch.setenv("LLM_MAX_TOKENS", "300")
    groq_call(12)("s", "u")
    assert seen["max_tokens"] == 300


def test_token_usage_is_counted_and_logged_without_the_text(monkeypatch, caplog):
    import httpx
    from cinescout_core import arbitrate
    _fake_groq(monkeypatch, [])
    body = {"choices": [{"message": {"content": "the answer"}}], "usage": {"prompt_tokens": 1200, "completion_tokens": 90}}
    monkeypatch.setattr(arbitrate.httpx, "post",
                        lambda url, **kw: httpx.Response(200, request=httpx.Request("POST", url), json=body))
    before = arbitrate.llm_usage()
    with caplog.at_level("INFO", logger=arbitrate.__name__):
        arbitrate.groq_call(12)("system text", "user text")
    after = arbitrate.llm_usage()
    assert {k: after[k] - before[k] for k in after} == {"requests": 1, "input_tokens": 1200, "output_tokens": 90}
    assert "1200 input and 90 output" in caplog.text
    assert not any(t in caplog.text for t in ("the answer", "system text", "user text"))


@pytest.mark.parametrize("value", ["480   # longest answer", "many", "0", "-5", "nan", "inf", ""])
def test_unusable_number_setting_falls_back_to_the_default(monkeypatch, value):
    from cinescout_core.arbitrate import groq_call
    seen = _fake_groq(monkeypatch, [(200, {})])
    monkeypatch.setenv("LLM_MAX_TOKENS", value)
    monkeypatch.setenv("LLM_MAX_RETRY_WAIT_S", value)
    assert groq_call(12)("s", "u") == "{}"
    assert seen["max_tokens"] == 480


@pytest.mark.parametrize("replies, requests", [
    ([(429, {"retry-after": "600"})], 1),   # longer than a reader should wait
    ([(429, {}), (429, {})], 2),            # still limited after the retry
    ([(500, {})], 1),                       # not a rate limit
])
def test_other_http_failures_are_raised_for_the_stage_a_fallback(monkeypatch, replies, requests):
    import httpx
    from cinescout_core.arbitrate import groq_call
    seen = _fake_groq(monkeypatch, replies)
    with pytest.raises(httpx.HTTPStatusError):
        groq_call(12)("s", "u")
    assert seen["requests"] == requests
