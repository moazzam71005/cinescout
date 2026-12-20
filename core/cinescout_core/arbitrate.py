"""Agentic selection, selector v0.2 — the research Exp 13/18 architecture in the product.

    measurement tools vote  ->  consistency check  ->  (only if they disagree) LLM arbitrator  ->  audit
                                       |                                                         |
                                  agree: Stage-A pick                          fail: fall back to Stage-A pick

Ported from the research repo (metrics_lab5/agentic_reasoning/core/consistency_checker.py and
llm_arbitrator.py). Differences, all toward safety:
  * the LLM sees numbers only (no images, no patient data) and may choose only among audited candidates;
  * its rationale must cite facts and pass the same verifier as the report, or the sentence is dropped;
  * without an API key, or on any error/audit failure, the deterministic Stage-A (v0.1) result stands.
The Exp 17 ViT+BiLSTM ranker (neural.py) votes when scores are supplied, i.e. when its weights are installed.
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
from dataclasses import dataclass, field, asdict
from typing import Callable, Optional

import httpx

from .explain import Fact
from .measure import ImageMetrics
from .reason import wrong_comparison
from .select import Selection, window_around
from .verify import CITE, check_sentence

log = logging.getLogger(__name__)


@dataclass
class Vote:
    key: str
    label: str
    image_no: Optional[int]
    enabled: bool
    note: str = ""


@dataclass
class Decision:
    status: str          # consensus | plateau | borderline | divergent | single | none
    route: str           # deterministic | llm | llm_unavailable | llm_rejected | llm_error
    votes: list[Vote]
    candidates: list[int] = field(default_factory=list)
    stage_a_image: Optional[int] = None
    final_image: Optional[int] = None
    llm_image: Optional[int] = None
    confidence: str = "high"
    rationale: list[str] = field(default_factory=list)
    audit_notes: list[str] = field(default_factory=list)
    model: Optional[str] = None
    tools: list[Vote] = field(default_factory=list)   # what every measurement tool found (evidence for the report)

    @property
    def needs_arbitration(self) -> bool:
        return self.status in ("divergent", "borderline")

    def as_dict(self):
        return asdict(self)


# ----------------------------------------------------------------------------- votes + consistency
def cast_votes(rows: list[ImageMetrics], sel: Selection, cfg: dict,
               neural: Optional[dict[int, float]] = None) -> list[Vote]:
    """neural: per-image scores from the ViT+BiLSTM ranker; supplying them switches its vote on."""
    vc = cfg["arbitration"]["voters"]
    valid = [r for r in rows if r.homogeneity is not None]
    votes = []
    for key in ("homogeneity", "banding", "nullmap", "neural"):
        if key not in vc:   # not part of this selector version: don't list it at all
            continue
        c = dict(vc[key])
        if key == "neural" and neural:
            c["enabled"] = True
        img, note = None, ""
        if c["enabled"] and valid:
            if key == "homogeneity":
                img = sel.image_no  # Stage A (v0.1) pick
            elif key == "banding":
                lo = min(r.banded_fraction for r in valid)
                tied = [r for r in valid if abs(r.banded_fraction - lo) < 1e-4]
                img = max(tied, key=lambda r: (r.homogeneity, -abs(r.offset_hz))).image_no
            elif key == "nullmap":
                # Band-null voter (pre-specified, untuned): the offset whose heart muscle is furthest from the
                # offsets at which its pixels go dark; ties -> higher homogeneity, then nearer the centre.
                nd = [r for r in valid if r.null_distance_hz is not None]
                if nd:
                    img = max(nd, key=lambda r: (r.null_distance_hz, r.homogeneity, -abs(r.offset_hz))).image_no
                else:
                    note = "No band-null distances were measured."
            elif neural:
                img = max(neural, key=neural.get)
                note = f"score {neural[img]:.2f} (softmax over the series)"
            else:
                note = "Neural ranker weights are not loaded."
        elif not c["enabled"]:
            note = "Not enabled for this analysis."
        votes.append(Vote(key, c["label"], img, bool(c["enabled"] and img is not None), note))
    return votes


TOOLS = {   # every tool CineScout runs; each names the image it favours
    "homogeneity": "Signal homogeneity (1 − CoV)",
    "banding": "Banding detector (least myocardium in a band)",
    "banddepth": "Band depth (shallowest dark band over the myocardium)",
    "nullmap": "Band-null distance (heart muscle furthest from a dark band)",
    "neural": "ViT + BiLSTM sequence ranker",
}


def find_tools(rows: list[ImageMetrics], sel: Selection, neural: Optional[dict[int, float]] = None) -> list[Vote]:
    """The image each tool favours, for the evidence shown to the reader. Ties -> higher homogeneity, then nearer
    the centre of the sweep."""
    valid = [r for r in rows if r.homogeneity is not None]
    tie = lambda r: (r.homogeneity, -abs(r.offset_hz))  # noqa: E731
    out = []
    for key, label in TOOLS.items():
        img, note = None, ""
        if valid:
            if key == "homogeneity":
                img = max(valid, key=tie).image_no
            elif key == "banding":
                lo = min(r.banded_fraction for r in valid)
                img = max((r for r in valid if abs(r.banded_fraction - lo) < 1e-4), key=tie).image_no
            elif key == "banddepth":
                lo = min(r.trough_depth for r in valid)
                img = max((r for r in valid if abs(r.trough_depth - lo) < 1e-4), key=tie).image_no
            elif key == "nullmap":
                nd = [r for r in valid if r.null_distance_hz is not None]
                if nd:
                    img = max(nd, key=lambda r: (r.null_distance_hz,) + tie(r)).image_no
            elif neural:
                img = max(neural, key=neural.get)
                note = f"score {neural[img]:.2f} (softmax over the series)"
            else:
                note = "Off for this analysis. Switch on the neural ranker in the Engine card."
        out.append(Vote(key, label, img, img is not None, note))
    return out


def consistency(rows: list[ImageMetrics], sel: Selection, votes: list[Vote], cfg: dict) -> str:
    """Exp 13 decision tree, adapted to the active voters."""
    if sel.image_no is None or sel.abstain_code in ("no_myocardium", "low_homogeneity", "protocol"):
        return "none"
    active = [v for v in votes if v.enabled]
    if len(active) < 2:
        return "single"
    a = cfg["arbitration"]
    order = [r.image_no for r in rows]
    pos = [order.index(v.image_no) for v in active]
    pick_bfm = next(r.banded_fraction for r in rows if r.image_no == sel.image_no)
    if sel.abstain_code == "rival":
        return "divergent"           # two separate regions tie: the research "conflict" case
    if pick_bfm is not None and pick_bfm > a["borderline_bfm"]:
        return "borderline"
    if len(set(pos)) == 1:
        return "consensus"
    if max(pos) - min(pos) <= a["plateau_images"]:
        return "plateau"
    return "divergent"


def candidates_for(rows: list[ImageMetrics], votes: list[Vote], cfg: dict) -> list[int]:
    """As in Exp 13: the arbitrator sees the whole series and may choose any image that passes the banding limit."""
    lim = cfg["arbitration"]["reject_bfm"]
    return [r.image_no for r in rows if r.banded_fraction is not None and r.banded_fraction <= lim]


# ----------------------------------------------------------------------------- LLM
SYSTEM = (
    "You are a cardiac MRI physics assistant resolving a disagreement between automated tools that choose the "
    "best bSSFP frequency-scout image. You see measured facts only. Rules: (1) banded fraction is the share of "
    "heart muscle inside a dark band; lower is better and an image above 8% is never acceptable; (2) among images "
    "with similarly low banded fraction prefer higher homogeneity; (3) avoid the extreme offsets unless clearly "
    "better; (4) choose ONLY from the candidate images given. Write 1-3 short sentences of rationale. Every "
    "sentence must end with the IDs of the facts it uses, like [F5] or [F5,F7], copy numbers exactly as given "
    "(a fraction may be written as a percentage with one decimal), refer to images as 'image N', and never mention "
    "diagnosis, disease, motion or safety. When you mention the banding limit, cite the limit fact; when you use "
    "words like highest, lowest or best, cite a ranking fact. Reply with JSON only: "
    '{"recommended_image": <int>, "confidence": "high|medium|low", "rationale": ["...", "..."]}'
)

LLMFn = Callable[[str, str], str]   # (system, user) -> raw text


def llm_available() -> bool:
    return bool(os.environ.get("LLM_API_KEY")) and os.environ.get("LLM_ARBITRATION_ENABLED", "true").lower() == "true"


def llm_model() -> str:
    return os.environ.get("LLM_MODEL", "qwen/qwen3.8-27b")


RESERVED_REQUESTS = 10          # of the provider's daily quota, kept for arbitration
_quota: tuple[int, float] | None = None   # (requests left, when the provider said so)


def _note_quota(headers) -> None:
    global _quota
    try:
        _quota = (int(headers["x-ratelimit-remaining-requests"]), time.time())
    except (KeyError, ValueError):
        pass


def quota_is_low() -> bool:
    """Whether optional LLM calls should stop. An old answer is ignored, because the quota refills during the day."""
    return _quota is not None and _quota[0] < RESERVED_REQUESTS and time.time() - _quota[1] < 1800


_usage = {"requests": 0, "input_tokens": 0, "output_tokens": 0}   # since the process started


def _note_usage(body: dict) -> None:
    """Count the tokens of one answer. Only the counts are logged, never the prompt or the answer."""
    u = body.get("usage") or {}
    tokens_in, tokens_out = int(u.get("prompt_tokens") or 0), int(u.get("completion_tokens") or 0)
    _usage["requests"] += 1
    _usage["input_tokens"] += tokens_in
    _usage["output_tokens"] += tokens_out
    log.info("LLM request used %d input and %d output tokens", tokens_in, tokens_out)


def llm_usage() -> dict[str, int]:
    """Answered LLM requests and their tokens since the process started."""
    return dict(_usage)


def retry_wait(r: httpx.Response, limit: float) -> float | None:
    """Seconds to wait before repeating a rate-limited request, or None when the server asks for more than `limit`."""
    try:
        wait = max(0.0, float(r.headers.get("retry-after", "")))
    except ValueError:  # missing, or an HTTP date
        wait = 2.0
    return wait if wait <= limit else None


def _env_number(name: str, default: float, lowest: float) -> float:
    """A numeric setting. A typo must not stop the analysis, so an unusable value is logged and replaced."""
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        value = float("nan")
    if lowest <= value < float("inf"):
        return value
    log.warning("%s is not a usable number; using %g", name, default)
    return default


def groq_call(timeout: float) -> LLMFn:
    """One retry on a dropped connection or a short rate limit; anything else falls back to Stage A.

    LLM_MAX_RETRY_WAIT_S caps the rate-limit wait. The default keeps a reader from waiting long; an evaluation
    can raise it so that throttling is not mistaken for an arbitration result.

    LLM_MAX_TOKENS caps each answer. Without a cap the provider assumes a long answer (2,048 tokens) and
    refuses the request outright when the model allows fewer output tokens per minute (1,000 on Groq's
    free tier). Arbitration and reasoning answers are short JSON, well under the default of 480.
    """
    limit = _env_number("LLM_MAX_RETRY_WAIT_S", 10, lowest=0)
    max_tokens = int(_env_number("LLM_MAX_TOKENS", 480, lowest=1))

    def call(system: str, user: str) -> str:
        try:
            return _post(system, user)
        except (httpx.ConnectError, httpx.ConnectTimeout):
            pass
        except httpx.HTTPStatusError as e:
            wait = retry_wait(e.response, limit) if e.response.status_code == 429 else None
            if wait is None:
                raise
            log.info("LLM rate limit reached; retrying in %.1f s", wait)
            time.sleep(wait)
        return _post(system, user)

    def _post(system: str, user: str) -> str:
        r = httpx.post(
            os.environ.get("LLM_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/") + "/chat/completions",
            headers={"Authorization": f"Bearer {os.environ['LLM_API_KEY']}"},
            json={"model": llm_model(), "temperature": 0, "max_tokens": max_tokens, "response_format": {"type": "json_object"},
                  "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]},
            timeout=timeout)
        _note_quota(r.headers)
        r.raise_for_status()
        body = r.json()
        _note_usage(body)
        return body["choices"][0]["message"]["content"]
    return call


def _prompt(status: str, votes: list[Vote], candidates: list[int], facts: list[Fact]) -> str:
    return json.dumps({
        "situation": status,
        "votes": [{"tool": v.label, "image": v.image_no} for v in votes if v.enabled],
        "candidate_images": candidates,
        "facts": [f.as_dict() for f in facts],
    })


def audit(raw: str, candidates: list[int], rows: list[ImageMetrics], facts: list[Fact],
          image_numbers: list[int], sign_confirmed: bool, cfg: dict):
    """Returns (image, confidence, verified sentences, notes); image is None if the audit fails."""
    notes: list[str] = []
    m = re.search(r"\{.*\}", raw, re.S)
    if not m:
        return None, "low", [], ["no JSON in the reply"]
    try:
        d = json.loads(m.group(0))
        img = int(d["recommended_image"])
    except (ValueError, KeyError, TypeError) as e:
        return None, "low", [], [f"unreadable reply ({type(e).__name__})"]
    if img not in candidates:
        return None, "low", [], [f"image {img} is not one of the candidates {candidates}"]
    bfm = next(r.banded_fraction for r in rows if r.image_no == img)
    if bfm is None or bfm > cfg["arbitration"]["reject_bfm"]:
        return None, "low", [], [f"image {img} has too much banding"]
    conf = str(d.get("confidence", "medium")).lower()
    if conf not in ("high", "medium", "low"):
        notes.append(f"confidence '{conf}' normalised to medium")
        conf = "medium"
    by_id = {f.id: f for f in facts}
    measured = [{r.image_no: round(v, 3) for r in rows if (v := getattr(r, key)) is not None}
                for key in ("homogeneity", "banded_fraction", "trough_depth")]
    kept = []
    raw_sents = d.get("rationale") or []
    if isinstance(raw_sents, str):
        raw_sents = [raw_sents]
    for s in raw_sents[:3]:
        why = (check_sentence(str(s), by_id, set(image_numbers), sign_confirmed)
               or wrong_comparison(CITE.sub("", str(s)), *measured))
        if why:
            notes.append(f"rationale sentence removed: {why}")
        else:
            kept.append(str(s))
    if not kept:
        return None, "low", [], notes + ["no rationale sentence passed the verifier"]
    return img, conf, kept, notes


def decide(rows: list[ImageMetrics], sel: Selection, cfg: dict,
           evidence_fn: Callable[[list[Vote], list[int]], list[Fact]],
           image_numbers: list[int], sign_confirmed: bool,
           llm: Optional[LLMFn] = None, use_llm: Optional[bool] = None,
           neural: Optional[dict[int, float]] = None) -> tuple[Selection, Decision]:
    votes = cast_votes(rows, sel, cfg, neural)
    status = consistency(rows, sel, votes, cfg)
    dec = Decision(status=status, route="deterministic", votes=votes, stage_a_image=sel.image_no,
                   final_image=None if sel.abstain else sel.image_no,
                   confidence={"consensus": "high", "plateau": "high", "single": "medium"}.get(status, "low"))
    dec.tools = find_tools(rows, sel, neural)
    if not dec.needs_arbitration:
        return sel, dec
    dec.candidates = candidates_for(rows, votes, cfg)
    enabled = llm_available() if use_llm is None else use_llm
    if not enabled or not dec.candidates:
        dec.route = "llm_unavailable"
        dec.audit_notes.append("LLM arbitration is not configured; the Stage-A result stands."
                               if dec.candidates else "No candidate passes the banding limit.")
        return sel, dec
    evidence = evidence_fn(votes, dec.candidates)  # same IDs as the final FactSheet's first facts
    fn = llm or groq_call(cfg["arbitration"].get("timeout_s", 12))
    dec.model = llm_model() if llm is None else "injected"
    try:
        raw = fn(SYSTEM, _prompt(status, votes, dec.candidates, evidence))
    except Exception as e:  # timeout, HTTP, quota -> Stage A
        log.warning("LLM arbitration call failed: %r", e)
        dec.route = "llm_error"
        dec.audit_notes.append(f"LLM call failed ({type(e).__name__}); the Stage-A result stands.")
        return sel, dec
    img, conf, sents, notes = audit(raw, dec.candidates, rows, evidence, image_numbers, sign_confirmed, cfg)
    dec.audit_notes += notes
    if img is None:
        dec.route = "llm_rejected"
        dec.audit_notes.append("The arbitration failed the audit; the Stage-A result stands.")
        return sel, dec
    dec.route, dec.llm_image, dec.final_image, dec.confidence, dec.rationale = "llm", img, img, conf, sents
    r = next(r for r in rows if r.image_no == img)
    new = Selection(img, r.offset_hz, window_around(rows, img, cfg["window"]["fraction_of_best"]),
                    False, None, sel.scores, None, None)
    return new, dec
