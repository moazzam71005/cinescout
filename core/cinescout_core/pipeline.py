"""analyse(files) -> AnalysisResult. The only public entry point of cinescout_core."""
from __future__ import annotations

import importlib.util
import logging
import os
import time
from pathlib import Path
from typing import Callable, Literal, Optional

import numpy as np
from pydantic import BaseModel

from . import __version__
from .explain import build_evidence, build_facts, template_report, llm_enabled, Fact, SECTIONS
from .advice import scanner_advice
from .arbitrate import Decision, LLMFn, decide, groq_call, llm_model, quota_is_low
from .ingest import Issue as _Issue, IngestError, read_series
from .measure import measure, offsets_for, myo_found, myo_mask
from .render import (render_image, render_overlay, render_null_map, render_agreement, render_labels, heart_box,
                     series_window, body_mask)
from .segment import Segmenter, LV, RV
from .select import load_config, select, fingerprint_mismatches, is_configured_sweep
from .reason import write_reasoning
from .verify import verify_report

log = logging.getLogger(__name__)

Stage = Literal["queued", "reading", "checking", "segmenting", "measuring", "selecting",
                "explaining", "done", "failed"]
STAGE_LABELS: dict[str, str] = {
    "queued": "Waiting in line", "reading": "Reading files", "checking": "Checking series",
    "segmenting": "Segmenting the left ventricle", "measuring": "Measuring banding", "selecting": "Weighing the evidence",
    "explaining": "Writing explanation", "done": "Done", "failed": "Stopped",
}


# ----------------------------------------------------------------------------- contract
class Issue(BaseModel):
    code: str
    severity: Literal["block", "warn"]
    message: str
    fix: str = ""


class ImageRow(BaseModel):
    image_no: int
    offset_hz: float
    homogeneity: Optional[float]
    banded_fraction: Optional[float]
    trough_depth: Optional[float]
    null_distance_hz: Optional[float]
    image_png: str
    overlay_png: str


class SelectionOut(BaseModel):
    image_no: Optional[int]
    offset_hz: Optional[float]
    window: list[int]
    abstain: bool
    abstain_reason: Optional[str]
    margin_to_next: Optional[float]


class VoteOut(BaseModel):
    key: str
    label: str
    image_no: Optional[int]
    enabled: bool
    note: str = ""


class DecisionOut(BaseModel):
    """How the image was chosen (selector v0.2): tool votes, consistency status and arbitration."""
    status: Literal["consensus", "plateau", "borderline", "divergent", "single", "none"]
    route: Literal["deterministic", "llm", "llm_unavailable", "llm_rejected", "llm_error"]
    votes: list[VoteOut]
    candidates: list[int]
    stage_a_image: Optional[int]
    final_image: Optional[int]
    llm_image: Optional[int]
    confidence: Literal["high", "medium", "low"]
    rationale: list[str]
    audit_notes: list[str]
    model: Optional[str]
    tools: list[VoteOut] = []   # the image every measurement tool favours


class FactOut(BaseModel):
    id: str
    kind: str
    label: str
    value: object
    unit: str
    images: list[int]


class FailedClaimOut(BaseModel):
    sentence: str
    reason: str


class ReportSection(BaseModel):
    key: Literal["recommendation", "evidence", "weighing", "alternatives", "ruled_out", "limits"]
    title: str
    sentences: list[str]
    source: Literal["llm", "template"] = "template"


class Report(BaseModel):
    source: Literal["llm", "template"]     # llm: at least one reasoning section was written by the LLM
    sections: list[ReportSection]
    verifier_passed: bool
    failed_claims: list[FailedClaimOut]    # sentences the checker refused; they are not in `sections`
    llm_attempted: bool
    llm_rounds: int = 0                    # 2 = the LLM had to repair its first draft
    model: Optional[str] = None
    llm_error: Optional[str] = None


class Protocol(BaseModel):
    min_hz: float
    step_hz: float
    sign_convention: str
    sign_confirmed: bool


class Versions(BaseModel):
    app: str
    selector: str
    selector_hash: str
    model: str
    report: str


class SegmentationOut(BaseModel):
    """LV segmentation: per-image LVSA U-Net masks merged by per-pixel majority vote."""
    labels_png: Optional[str] = None  # RGBA layer: LV blood pool, LV myocardium, RV blood pool
    agreement_png: Optional[str]      # RGBA layer: share of images labelling each pixel myocardium
    heart_box: Optional[list[float]]  # [x0, y0, x1, y1] as fractions of the image, for a zoomed view
    dice: list[float]                 # per image (in image order): own mask vs consensus myocardium
    myo_pixels: int
    lv_pixels: int = 0
    rv_pixels: int = 0


class SourceOut(BaseModel):
    label: str
    url: str


class AdviceStep(BaseModel):
    title: str
    detail: str
    sources: list[SourceOut]


class AdviceOut(BaseModel):
    """Beta: what to try on the scanner when no offset is good enough. It never changes the recommended image."""
    level: Literal["none", "consider", "reshim", "recentre", "position"]
    headline: str
    findings: list[str]      # measured; every sentence cites facts and passed the checker
    steps: list[AdviceStep]  # general 3T practice, not measured in this series
    checks: list[str]        # what the images cannot show
    version: str


class AnalysisResult(BaseModel):
    series_label: str
    n_images: int
    issues: list[Issue]
    protocol: Protocol
    selection: SelectionOut
    images: list[ImageRow]
    null_map_png: Optional[str]
    facts: list[FactOut]
    report: Report
    versions: Versions
    timings_s: dict[str, float]
    decision: Optional[DecisionOut] = None
    segmentation: Optional[SegmentationOut] = None
    advice: Optional[AdviceOut] = None


class AnalysisFailed(Exception):
    def __init__(self, issues: list[Issue]):
        super().__init__("; ".join(i.message for i in issues))
        self.issues = issues


def _issue(i: _Issue) -> Issue:
    return Issue(code=i.code, severity=i.severity, message=i.message, fix=i.fix)


# ----------------------------------------------------------------------------- pipeline
def analyse(files: list[tuple[str, bytes]], progress: Callable[[str], None] = lambda s: None,
            segmenter: Segmenter | None = None, use_llm: bool | None = None,
            arbiter: LLMFn | None = None, use_arbitration: bool | None = None,
            neural_scores: dict[int, float] | None = None, neural: bool | None = None,
            writer: LLMFn | None = None) -> AnalysisResult:
    """use_llm: let the LLM write the reasoning (default: llm_enabled()). writer: inject that LLM. use_arbitration: LLM arbitrator
    (default: on when LLM_API_KEY is set). arbiter: inject an LLM function (tests, evals).
    neural_scores: precomputed ViT+BiLSTM scores (evals); {} = no neural vote; None = see `neural`.
    neural: run the ViT+BiLSTM ranker as a third voter (default: neural_default())."""
    cfg = load_config()
    T: dict[str, float] = {}
    t = time.perf_counter()

    def lap(name):
        nonlocal t
        now = time.perf_counter()
        T[name] = round(now - t, 3)
        t = now

    progress("reading")
    try:
        series, raw_issues = read_series(files)
    except IngestError as e:
        raise AnalysisFailed([_issue(i) for i in e.issues])
    lap("reading")

    progress("checking")
    issues = [_issue(i) for i in raw_issues]
    mism = fingerprint_mismatches(series.meta, cfg)
    if mism:
        issues.append(Issue(code="PROTOCOL_DIFFERS", severity="warn",
                            message="The scan protocol differs from the development protocol: " + "; ".join(mism) + ".",
                            fix="Check the result carefully; CineScout was developed on one protocol."))
    proto = cfg["protocol"]
    # sign_convention (C1): UNCONFIRMED | scanner (image Hz is what the operator enters) | inverted (enter -Hz)
    sign = -1.0 if proto["sign_convention"] == "inverted" else 1.0
    offsets = [sign * o for o in offsets_for(series.instance_numbers, proto["min_hz"], proto["step_hz"])]
    # False = the Hz values are not trusted: no Hz instruction is shown, the report refers to the image number only.
    sign_confirmed = proto["sign_convention"] != "UNCONFIRMED"
    if not is_configured_sweep(series.meta, cfg):
        sign_confirmed = False
        issues.append(Issue(code="OFFSETS_ASSUMED", severity="warn",
                            message=f"The scout runs to image {max(series.instance_numbers)}, not "
                                    f"{cfg['fingerprint']['n_images']} as in the configured sweep, so the Hz values are "
                                    f"assumed (image 1 at {offsets_for([1], proto['min_hz'], 0)[0] * sign:+g} Hz, "
                                    f"{proto['step_hz']:g} Hz steps).",
                            fix="Go by the image number and read its offset from the scanner."))
    lap("checking")

    progress("segmenting")
    seg = segmenter or Segmenter.shared()
    if hasattr(seg, "consensus_with_agreement"):
        mask, agreement, dice = seg.consensus_with_agreement(series.images)
    else:
        mask, agreement, dice = seg.consensus(series.images), None, []
    lap("segmenting")

    progress("measuring")
    rows, nmap = measure(series.images, mask, series.instance_numbers, offsets)
    if not myo_found(mask):
        issues.append(Issue(code="NO_MYOCARDIUM", severity="warn",
                            message="The heart muscle could not be found in this series.",
                            fix="Check that the series is a short-axis frequency scout through the ventricles."))
    lap("measuring")

    progress("selecting")
    missing = sorted(set(range(1, max(series.instance_numbers) + 1)) - set(series.instance_numbers))
    sel = select(rows, cfg, protocol_mismatches=len(mism))
    dec = None
    limit = cfg.get("arbitration", {}).get("reject_bfm")
    if "arbitration" in cfg:  # v0.2: tools vote -> consistency check -> gated LLM arbitration -> audit
        if neural_scores is None and (neural_default(cfg) if neural is None else neural) and myo_found(mask):
            neural_scores = _neural_scores(series.images, series.instance_numbers)
            if neural_scores is None:
                issues.append(Issue(code="NEURAL_UNAVAILABLE", severity="warn",
                                    message="The neural ranker could not run, so its finding is not included.",
                                    fix="No action needed. The server log has the reason."))
        sel, dec = decide(rows, sel, cfg,
                          lambda votes, cands: build_evidence(rows, sign_confirmed, missing, votes, cands, limit),
                          series.instance_numbers, sign_confirmed, llm=arbiter, use_llm=use_arbitration,
                          neural=neural_scores)
    lap("selecting")

    progress("explaining")
    facts = build_facts(rows, sel, sign_confirmed, missing,
                        dec.votes if dec else None, dec.candidates if dec else None, dec, limit)
    report = _report(facts, rows, sel, series.instance_numbers, sign_confirmed, dec, limit,
                     llm_enabled() if use_llm is None else use_llm, writer)
    advice = None
    try:  # beta: after the report, so it cannot affect the pick or the LLM, and a fault must not cost the result
        advice, extra = scanner_advice(rows, sel, cfg, facts, missing, sign_confirmed)
        facts += extra
    except Exception as e:
        log.error("Scanner advice failed: %r", e)
    win = series_window(series.images)
    images = []
    for img, r in zip(series.images, rows):
        images.append(ImageRow(image_no=r.image_no, offset_hz=r.offset_hz, homogeneity=r.homogeneity,
                               banded_fraction=r.banded_fraction, trough_depth=r.trough_depth,
                               null_distance_hz=r.null_distance_hz, image_png=render_image(img, win),
                               overlay_png=render_overlay(img, mask, win)))
    nm = render_null_map(nmap, body_mask(series.images)) if myo_found(mask) else None
    segmentation = SegmentationOut(
        agreement_png=render_agreement(agreement) if agreement is not None and myo_found(mask) else None,
        labels_png=render_labels(mask) if myo_found(mask) else None,
        heart_box=heart_box(mask), dice=dice, myo_pixels=int(myo_mask(mask).sum()),
        lv_pixels=int((mask == LV).sum()), rv_pixels=int((mask == RV).sum()))
    lap("explaining")

    return AnalysisResult(
        series_label=series.label, n_images=len(rows), issues=issues,
        protocol=Protocol(min_hz=proto["min_hz"], step_hz=proto["step_hz"],
                          sign_convention=proto["sign_convention"], sign_confirmed=sign_confirmed),
        selection=SelectionOut(image_no=sel.image_no, offset_hz=sel.offset_hz, window=sel.window,
                               abstain=sel.abstain, abstain_reason=sel.abstain_reason,
                               margin_to_next=sel.margin_to_next),
        images=images, null_map_png=nm,
        facts=[FactOut(**f.as_dict()) for f in facts], report=report,
        versions=Versions(app=__version__, selector=f"{cfg['method']}-v{cfg['version']}",
                          selector_hash=cfg["hash"], model=seg.checkpoint.name,
                          report="llm-v2" if report.source == "llm" else "template-v2"),
        timings_s=T,
        decision=DecisionOut(**dec.as_dict()) if dec else None,
        segmentation=segmentation,
        advice=AdviceOut(**advice.as_dict()) if advice else None,
    )


def _neural_weights() -> Path:
    return Path(os.environ.get("NEURAL_WEIGHTS", Path(__file__).resolve().parents[1] / "weights" / "vit_bilstm.pt"))


def neural_available(cfg: dict) -> bool:
    """Whether the ViT+BiLSTM voter can be switched on here: a selector that votes, the weights and transformers."""
    return ("neural" in cfg.get("arbitration", {}).get("voters", {}) and _neural_weights().exists()
            and importlib.util.find_spec("transformers") is not None)


def neural_default(cfg: dict) -> bool:
    """Whether it votes when the caller does not say (NEURAL_VOTER, or the selector config)."""
    on = (cfg.get("arbitration", {}).get("voters", {}).get("neural", {}).get("enabled")
          or os.environ.get("NEURAL_VOTER", "").lower() in ("1", "on", "true"))
    return bool(on) and neural_available(cfg)


def _neural_scores(images, image_numbers) -> dict[int, float] | None:
    """Run the ViT+BiLSTM voter; never fail the analysis."""
    try:
        from .neural import NeuralRanker
        global _RANKER
        if _RANKER is None:
            _RANKER = NeuralRanker(_neural_weights())
        return _RANKER.score(images, image_numbers)
    except Exception as e:  # missing transformers, download failure, bad weights -> two-tool vote
        log.warning("Neural voter unavailable: %r", e)
        return None


_RANKER = None


def _report(facts: list[Fact], rows, sel, image_numbers, sign_confirmed, dec, limit, use_llm: bool,
            writer: LLMFn | None) -> Report:
    """Template report; the LLM replaces the reasoning sections where its sentences pass the checker."""
    sections = template_report(facts, sel, dec)
    failed = verify_report(sections, facts, image_numbers, sign_confirmed)
    if failed:  # never show an unverified sentence, even from the template
        log.error("Template failed verification: %s", [f.as_dict() for f in failed])
        bad = {f.sentence for f in failed}
        sections = [{**s, "sentences": [x for x in s["sentences"] if x not in bad]} for s in sections]
    passed, rounds, err, by_llm = not failed, 0, None, False
    ask = use_llm and sel.image_no is not None and not sel.abstain
    if ask and writer is None and quota_is_low():
        err = "daily LLM quota nearly used; kept for arbitration"
    elif ask:
        r = write_reasoning(facts, rows, sign_confirmed, sel.image_no, dec, limit, writer or groq_call(20))
        rounds, err, by_llm = r.rounds, r.error, bool(r.steps)
        failed += r.removed
        done = {s["key"]: s for s in sections}
        for k, sents in r.steps.items():
            done[k] = {"key": k, "title": SECTIONS[k], "sentences": sents, "source": "llm"}
        sections = [done[k] for k in SECTIONS if k in done]
        if not by_llm and err is None:
            err = "no sentence passed the checker"
    return Report(source="llm" if by_llm else "template",
                  sections=[ReportSection(**s) for s in sections if s["sentences"]], verifier_passed=passed,
                  failed_claims=[FailedClaimOut(**f.as_dict()) for f in failed], llm_attempted=ask, llm_error=err,
                  llm_rounds=rounds, model=(llm_model() if writer is None else "injected") if by_llm else None)
