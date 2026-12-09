"""analyse(files) -> AnalysisResult. The only public entry point of cinescout_core."""
from __future__ import annotations

import logging
import time
from typing import Callable, Literal, Optional

import numpy as np
from pydantic import BaseModel

from . import __version__
from .explain import build_facts, template_report, llm_enabled, llm_report, Fact
from .ingest import Issue as _Issue, IngestError, read_series
from .measure import measure, offsets_for, myo_found
from .render import render_image, render_overlay, render_null_map, series_window, body_mask
from .segment import Segmenter
from .select import load_config, select, fingerprint_mismatches
from .verify import verify_report

log = logging.getLogger(__name__)

Stage = Literal["queued", "reading", "checking", "segmenting", "measuring", "selecting",
                "explaining", "done", "failed"]
STAGE_LABELS: dict[str, str] = {
    "queued": "Waiting in line", "reading": "Reading files", "checking": "Checking series",
    "segmenting": "Finding the heart", "measuring": "Measuring banding", "selecting": "Choosing",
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
    title: str
    sentences: list[str]


class Report(BaseModel):
    source: Literal["llm", "template"]
    sections: list[ReportSection]
    verifier_passed: bool
    failed_claims: list[FailedClaimOut]
    llm_attempted: bool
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


class AnalysisFailed(Exception):
    def __init__(self, issues: list[Issue]):
        super().__init__("; ".join(i.message for i in issues))
        self.issues = issues


def _issue(i: _Issue) -> Issue:
    return Issue(code=i.code, severity=i.severity, message=i.message, fix=i.fix)


# ----------------------------------------------------------------------------- pipeline
def analyse(files: list[tuple[str, bytes]], progress: Callable[[str], None] = lambda s: None,
            segmenter: Segmenter | None = None, use_llm: bool | None = None) -> AnalysisResult:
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
    sign_confirmed = proto["sign_convention"] != "UNCONFIRMED"
    lap("checking")

    progress("segmenting")
    seg = segmenter or Segmenter.shared()
    mask = seg.consensus(series.images)
    lap("segmenting")

    progress("measuring")
    rows, nmap = measure(series.images, mask, series.instance_numbers, offsets)
    if not myo_found(mask):
        issues.append(Issue(code="NO_MYOCARDIUM", severity="warn",
                            message="The heart muscle could not be found in this series.",
                            fix="Check that the series is a short-axis frequency scout through the ventricles."))
    lap("measuring")

    progress("selecting")
    sel = select(rows, cfg, protocol_mismatches=len(mism))
    lap("selecting")

    progress("explaining")
    missing = sorted(set(range(1, max(series.instance_numbers) + 1)) - set(series.instance_numbers))
    facts = build_facts(rows, sel, sign_confirmed, missing)
    report = _report(facts, sel, series.instance_numbers, sign_confirmed,
                     llm_enabled() if use_llm is None else use_llm)
    win = series_window(series.images)
    images = []
    for img, r in zip(series.images, rows):
        images.append(ImageRow(image_no=r.image_no, offset_hz=r.offset_hz, homogeneity=r.homogeneity,
                               banded_fraction=r.banded_fraction, trough_depth=r.trough_depth,
                               null_distance_hz=r.null_distance_hz, image_png=render_image(img, win),
                               overlay_png=render_overlay(img, mask, win)))
    nm = render_null_map(nmap, body_mask(series.images)) if myo_found(mask) else None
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
                          report="llm-v1" if report.source == "llm" else "template-v1"),
        timings_s=T,
    )


def _report(facts: list[Fact], sel, image_numbers, sign_confirmed, use_llm: bool) -> Report:
    err = None
    if use_llm:
        try:
            sections = llm_report(facts)
            failed = verify_report(sections, facts, image_numbers, sign_confirmed)
            if not failed:
                return Report(source="llm", sections=[ReportSection(**s) for s in sections],
                              verifier_passed=True, failed_claims=[], llm_attempted=True)
            err = f"verifier rejected {len(failed)} sentence(s)"
            log.info("LLM report rejected: %s", [f.reason for f in failed])
        except Exception as e:  # timeout, HTTP, JSON, schema -> template
            err = type(e).__name__
    sections = template_report(facts, sel)
    failed = verify_report(sections, facts, image_numbers, sign_confirmed)
    if failed:  # never show an unverified sentence, even from the template
        log.error("Template failed verification: %s", [f.as_dict() for f in failed])
        bad = {f.sentence for f in failed}
        sections = [{"title": s["title"], "sentences": [x for x in s["sentences"] if x not in bad]}
                    for s in sections]
    return Report(source="template", sections=[ReportSection(**s) for s in sections if s["sentences"]],
                  verifier_passed=not failed,
                  failed_claims=[FailedClaimOut(**f.as_dict()) for f in failed],
                  llm_attempted=use_llm, llm_error=err)
