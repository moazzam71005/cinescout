"""FactSheet and the deterministic template report (D20). The LLM's reasoning is in reason.py.

The report is a list of sections; each section is a list of sentences; every
sentence cites the facts it relies on as [F1] or [F3,F5]. The verifier
(verify.py) checks every sentence against the FactSheet before anything is shown.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, asdict, field

from .measure import ImageMetrics
from .select import Selection

GLOSSARY = {
    "homogeneity": "how even the signal is over the heart muscle (1 = perfectly even). Higher is better.",
    "banded_fraction": "share of heart-muscle pixels darker than 60% of the average, i.e. inside a dark band. Lower is better.",
    "band_depth": "how far the darkest 5% of heart-muscle pixels fall below the average; a deep dark band gives a large value. Lower is better.",
    "null_distance_hz": "how far, in Hz, this offset is from the offsets at which heart pixels go dark. Higher is better.",
    "window": "neighbouring images whose homogeneity is within 5% of the best; all are acceptable.",
}

SECTIONS = {
    "recommendation": "Recommendation",
    "evidence": "What each tool found",
    "weighing": "How the evidence fits together",
    "alternatives": "Why not the other images",
    "ruled_out": "Images ruled out",
    "limits": "Limits of this result",
}
REASONING = ("evidence", "weighing", "alternatives")   # the parts the LLM writes when it is available


@dataclass
class Fact:
    id: str
    kind: str
    label: str
    value: object
    unit: str = ""
    images: list[int] = field(default_factory=list)

    def as_dict(self):
        return asdict(self)


def pct(x: float) -> str:
    return f"{x * 100:.1f}%"


SHORT = {"homogeneity": "the homogeneity measure", "banding": "the banding detector",
         "banddepth": "the band-depth measure", "nullmap": "the band-null distance", "neural": "the neural ranker"}
TOOL_ORDER = ("homogeneity", "banding", "banddepth", "nullmap", "neural")


def build_evidence(rows: list[ImageMetrics], sign_confirmed: bool, missing: list[int],
                   votes: list | None = None, candidates: list[int] | None = None,
                   limit: float | None = None) -> list[Fact]:
    """Facts that do not depend on the final pick. The LLM arbitrator may cite only these, so their IDs
    are identical before and after arbitration (build_facts starts with exactly this list)."""
    F: list[Fact] = []

    def add(kind, label, value, unit="", images=()):
        F.append(Fact(f"F{len(F) + 1}", kind, label, value, unit, list(images)))

    valid = [r for r in rows if r.homogeneity is not None]
    add("count", "images analysed", len(rows), "", [r.image_no for r in rows])
    if missing:
        add("missing", "missing images", missing, "", missing)
    add("sign", "scanner sign convention confirmed", sign_confirmed)
    if not valid:
        return F
    rank = sorted(valid, key=lambda r: -r.homogeneity)
    add("rank_homogeneity", "images ranked by homogeneity (best first, top 3)",
        [r.image_no for r in rank[:3]], "", [r.image_no for r in rank[:3]])
    worst = sorted(valid, key=lambda r: -r.banded_fraction)[:2]
    add("worst_banding", "images with the most banding (top 2)", [r.image_no for r in worst], "",
        [r.image_no for r in worst])
    for r in worst:
        add("banded_fraction", f"banded fraction of image {r.image_no}", round(r.banded_fraction, 3), "", [r.image_no])
    for v in votes or []:
        if v.enabled:
            add("vote", f"{SHORT.get(v.key, v.key)} favours image", v.image_no, "", [v.image_no])
    by = {r.image_no: r for r in rows}
    if candidates:
        if limit is not None:
            add("rule", "banded fraction limit for an acceptable image", limit, "", [])
        cs = [by[c] for c in candidates]
        add("rank_candidates_homogeneity", "candidate images ranked by homogeneity (best first)",
            [r.image_no for r in sorted(cs, key=lambda r: -r.homogeneity)], "", candidates)
        add("rank_candidates_banding", "candidate images ranked by banded fraction (lowest first)",
            [r.image_no for r in sorted(cs, key=lambda r: r.banded_fraction)], "", candidates)
    for c in candidates or []:
        r = by[c]
        add("candidate", f"image {c}: homogeneity and banded fraction",
            [round(r.homogeneity, 3), round(r.banded_fraction, 3)], "", [c])
    return F


def build_facts(rows: list[ImageMetrics], sel: Selection, sign_confirmed: bool,
                missing: list[int], votes: list | None = None, candidates: list[int] | None = None,
                decision=None, limit: float | None = None) -> list[Fact]:
    F = build_evidence(rows, sign_confirmed, missing, votes, candidates, limit)

    def add(kind, label, value, unit="", images=()):
        F.append(Fact(f"F{len(F) + 1}", kind, label, value, unit, list(images)))

    valid = [r for r in rows if r.homogeneity is not None]
    if not valid:
        add("abstain", "reason", sel.abstain_reason or "", "")
        return F
    by = {r.image_no: r for r in rows}
    p = by[sel.image_no]
    add("pick", "recommended image", sel.image_no, "", [sel.image_no])
    add("offset", "scanner offset of recommended image" if sign_confirmed else "offset of recommended image (image-number convention)",
        p.offset_hz, "Hz", [sel.image_no])
    add("window", "acceptable images", sel.window, "", sel.window)
    add("homogeneity", f"homogeneity of image {p.image_no}", round(p.homogeneity, 3), "", [p.image_no])
    add("banded_fraction", f"banded fraction of image {p.image_no}", round(p.banded_fraction, 3), "", [p.image_no])
    if p.null_distance_hz is not None:
        add("null_distance", f"null distance of image {p.image_no}", round(p.null_distance_hz, 1), "Hz", [p.image_no])
    if p.trough_depth is not None:
        add("band_depth", f"band depth of image {p.image_no}", round(p.trough_depth, 3), "", [p.image_no])
    order = [r.image_no for r in rows]
    i = order.index(sel.image_no)
    for j in (i - 1, i + 1):
        if 0 <= j < len(order) and by[order[j]].homogeneity is not None:
            r = by[order[j]]
            add("neighbour", f"image {r.image_no}: homogeneity and banded fraction",
                [round(r.homogeneity, 3), round(r.banded_fraction, 3)], "", [r.image_no])
    if decision is not None:
        add("decision", "how the image was chosen", decision.route, "", [])
    if limit is not None and _f(F, "rule") is None:
        add("rule", "banded fraction limit for an acceptable image", limit, "", [])
    low = sorted(valid, key=lambda r: (r.banded_fraction, -r.homogeneity))[:3]
    add("rank_banding", "images ranked by banded fraction (lowest first, top 3)", [r.image_no for r in low], "",
        [r.image_no for r in low])
    if limit is not None:
        out = [r.image_no for r in valid if r.banded_fraction > limit]
        add("ruled_out", "images above the banding limit", out, "", out)
    voted = {v.key for v in votes or [] if v.enabled}
    tools = [t for t in getattr(decision, "tools", None) or [] if t.enabled and t.key not in voted]
    for t in tools:   # the other tools' findings, phrased exactly like the votes
        add("tool", f"{SHORT.get(t.key, t.key)} favours image", t.image_no, "", [t.image_no])
        r = by[t.image_no]
        if t.key == "banddepth" and t.image_no != sel.image_no:
            add("band_depth", f"band depth of image {r.image_no}", round(r.trough_depth, 3), "", [r.image_no])
    known = {f.images[0] for f in F if f.kind in ("candidate", "neighbour")} | {sel.image_no}
    for v in list(votes or []) + tools:
        if v.enabled and v.image_no not in known:
            r = by[v.image_no]
            known.add(v.image_no)
            add("voted", f"image {r.image_no}: homogeneity and banded fraction",
                [round(r.homogeneity, 3), round(r.banded_fraction, 3)], "", [r.image_no])
    if sel.abstain:
        why = sel.abstain_reason or ""
        named = [int(n) for m in re.findall(r"\bimages? (\d+(?:(?:, | and )\d+)*)", why) for n in re.findall(r"\d+", m)]
        add("abstain", "reason", why, "", named)
    return F


def _f(facts, kind, pred=lambda f: True):
    return next((f for f in facts if f.kind == kind and pred(f)), None)


def _section(key: str, sentences: list[str]) -> dict:
    return {"key": key, "title": SECTIONS[key], "sentences": sentences, "source": "template"}


def _spans(images: list[int]) -> str:
    """[1, 2, 3, 7, 12, 13] -> "images 1 to 3, 7, 12 and 13"."""
    runs: list[list[int]] = []
    for n in images:
        if runs and n == runs[-1][-1] + 1:
            runs[-1].append(n)
        else:
            runs.append([n])
    parts = [p for r in runs for p in ([f"{r[0]} to {r[-1]}"] if len(r) > 2 else map(str, r))]
    return ("images " if len(images) > 1 else "image ") + (
        parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1])


def template_report(facts: list[Fact], sel: Selection, decision=None) -> list[dict]:
    """Deterministic report. Always valid by construction (and still verified)."""
    sign = _f(facts, "sign")
    ab = _f(facts, "abstain")
    pick = _f(facts, "pick")
    if pick is None:
        return [
            _section("recommendation", [f"No image is recommended; review the series manually [{ab.id}]."]),
            _section("limits", ["The heart muscle could not be found, so banding over it was not measured "
                                f"[{ab.id}]."]),
        ]
    win = _f(facts, "window")
    hom = _f(facts, "homogeneity")
    bfm = _f(facts, "banded_fraction", lambda f: f.images == pick.images)
    rank = _f(facts, "rank_homogeneity")
    worst = _f(facts, "worst_banding")
    nd = _f(facts, "null_distance")
    n = pick.value
    rec = []
    if sel.abstain:
        rec.append(f"Review the series manually; image {n} scored best but the result is uncertain [{pick.id},{ab.id}].")
    else:
        rec.append(f"Use image {n} [{pick.id}].")
        off = _f(facts, "offset")
        if sign.value and off is not None:
            hz = "0" if off.value == 0 else f"{off.value:+g}"
            rec.append(f"On the scanner, set the frequency offset to {hz} Hz [{off.id},{sign.id}].")
        lo, hi = win.value[0], win.value[-1]
        whole = hi - lo + 1 == len(win.value)   # an image missing from the upload is not acceptable, it is unknown
        named = f"Images {lo} to {hi}" if whole else _spans(win.value).capitalize()
        rec.append(f"{named} are also acceptable [{win.id}]." if lo != hi
                   else f"No neighbouring image is within the acceptable range [{win.id}].")

    order = {v: i for i, v in enumerate(SHORT.values())}
    votes = sorted((f for f in facts if f.kind in ("vote", "tool")),
                   key=lambda f: order.get(f.label.replace(" favours image", ""), 99))
    vids = ",".join(f.id for f in votes)
    phrases = [f"{f.label.replace(' favours image', '')} favours image {f.value}" for f in votes]
    route = decision.route if decision is not None else None
    found = [f"{p[0].upper()}{p[1:]} [{f.id}]." for p, f in zip(phrases, votes)]
    found.append(f"Image {n} has the most even signal over the heart muscle, with homogeneity "
                 f"{hom.value:.3f} [{hom.id},{rank.id}]." if rank.value[0] == n else
                 f"Image {n} has homogeneity {hom.value:.3f} [{hom.id}].")
    found.append(f"{pct(bfm.value)} of the heart muscle in image {n} lies inside a dark band [{bfm.id}].")
    depth = _f(facts, "band_depth", lambda f: f.images == pick.images)
    if depth is not None:
        found.append(f"In image {n} the darkest heart-muscle pixels are {pct(depth.value)} below the average "
                     f"[{depth.id}].")

    weigh = []
    if len(votes) >= 2:
        if len({f.value for f in votes}) == 1:
            weigh.append(f"Every tool favours image {votes[0].value} [{vids}].")
        else:
            groups: dict[int, list[str]] = {}
            for f in votes:
                groups.setdefault(f.value, []).append(f.label.replace(" favours image", ""))
            first = True
            parts = []
            for img, names in groups.items():
                who = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
                parts.append(f"image {img} is favoured by {who}" if first else f"image {img} by {who}")
                first = False
            text = "; ".join(parts)
            weigh.append(f"{text[0].upper()}{text[1:]} [{vids}].")
    if route == "llm":
        weigh.append(f"The LLM arbitrator weighed the candidates and chose image {n} "
                     f"[{pick.id},{_f(facts, 'decision').id}].")
        weigh += decision.rationale
    if nd is not None:
        weigh.append(f"The offset of image {n} is {nd.value:.1f} Hz away from the offsets at which heart pixels go dark "
                     f"[{nd.id}].")

    alt = [f"Image {f.images[0]} has homogeneity {f.value[0]:.3f} with {pct(f.value[1])} of the heart muscle banded "
           f"[{f.id}]." for f in facts if f.kind == "neighbour"]

    w, out, rule = worst.value, _f(facts, "ruled_out"), _f(facts, "rule")
    ruled = []
    if out is not None and out.value:
        ruled.append(f"More than {rule.value * 100:g}% of the heart muscle is inside a dark band in {_spans(out.value)} "
                     f"[{out.id},{rule.id}].")
    elif out is not None:
        ruled.append(f"No image is above the limit of {rule.value * 100:g}% of the heart muscle banded [{out.id},{rule.id}].")
    ruled.append(f"The strongest banding over the heart is in images {min(w)} and {max(w)} [{worst.id}]."
                 if len(w) > 1 else f"The strongest banding over the heart is in image {w[0]} [{worst.id}].")

    cav = []
    if decision is not None and decision.needs_arbitration and route != "llm":
        cav.append(f"No arbitration result was available, so image {n}, the image with the most even signal, is shown "
                   f"[{pick.id},{rank.id}]." if decision.status != "borderline" else
                   f"The banding over image {n} is borderline and no arbitration result was available [{bfm.id}].")
    if not sign.value:
        cav.append(f"The Hz values of this series are not confirmed, so use the image number rather than a Hz value [{sign.id}].")
    miss = _f(facts, "missing")
    if miss is not None:
        mv = miss.value
        cav.append(f"Image {mv[0]} was missing from the upload [{miss.id}]." if len(mv) == 1 else
                   f"Images {', '.join(map(str, mv[:-1]))} and {mv[-1]} were missing from the upload [{miss.id}].")
    if sel.abstain:
        cav.append(f"{ab.value} [{ab.id}]")
    cav.append(f"Measurements use one heart outline shared by all {_f(facts, 'count').value} images "
               f"[{_f(facts, 'count').id}].")
    parts = {"recommendation": rec, "evidence": found, "weighing": weigh, "alternatives": alt, "ruled_out": ruled,
             "limits": cav}
    return [_section(k, v) for k, v in parts.items() if v]


def llm_enabled() -> bool:
    """LLM-written reasoning: on when a key is set, unless LLM_REPORT_ENABLED=false."""
    return os.environ.get("LLM_REPORT_ENABLED", "true").lower() == "true" and bool(os.environ.get("LLM_API_KEY"))
