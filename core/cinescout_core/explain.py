"""FactSheet, deterministic template report, and the optional LLM writer (D20).

The report is a list of sections; each section is a list of sentences; every
sentence cites the facts it relies on as [F1] or [F3,F5]. The verifier
(verify.py) checks every sentence against the FactSheet before anything is shown.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, asdict, field

import httpx

from .measure import ImageMetrics
from .select import Selection

GLOSSARY = {
    "homogeneity": "how even the signal is over the heart muscle (1 = perfectly even). Higher is better.",
    "banded_fraction": "share of heart-muscle pixels darker than 60% of the average, i.e. inside a dark band. Lower is better.",
    "null_distance_hz": "how far, in Hz, this offset is from the offsets at which heart pixels go dark. Higher is better.",
    "window": "neighbouring images whose homogeneity is within 5% of the best; all are acceptable.",
}

SECTIONS = ("Recommendation", "Why this image", "Why not the neighbours", "Caveats")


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
         "nullmap": "the band-null distance", "neural": "the neural ranker"}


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
    order = [r.image_no for r in rows]
    i = order.index(sel.image_no)
    for j in (i - 1, i + 1):
        if 0 <= j < len(order) and by[order[j]].homogeneity is not None:
            r = by[order[j]]
            add("neighbour", f"image {r.image_no}: homogeneity and banded fraction",
                [round(r.homogeneity, 3), round(r.banded_fraction, 3)], "", [r.image_no])
    if decision is not None:
        add("decision", "how the image was chosen", decision.route, "", [])
    if sel.abstain:
        why = sel.abstain_reason or ""
        named = [int(n) for m in re.findall(r"\bimages? (\d+(?:(?:, | and )\d+)*)", why) for n in re.findall(r"\d+", m)]
        add("abstain", "reason", why, "", named)
    return F


def _f(facts, kind, pred=lambda f: True):
    return next((f for f in facts if f.kind == kind and pred(f)), None)


def template_report(facts: list[Fact], sel: Selection, decision=None) -> list[dict]:
    """Deterministic report. Always valid by construction (and still verified)."""
    sign = _f(facts, "sign")
    ab = _f(facts, "abstain")
    pick = _f(facts, "pick")
    if pick is None:
        return [
            {"title": "Recommendation", "sentences": [f"No image is recommended; review the series manually [{ab.id}]."]},
            {"title": "Caveats", "sentences": [
                "The heart muscle could not be found, so banding over it was not measured "
                f"[{ab.id}]."]},
        ]
    win = _f(facts, "window")
    hom = _f(facts, "homogeneity")
    bfm = _f(facts, "banded_fraction", lambda f: f.images == pick.images)
    rank = _f(facts, "rank_homogeneity")
    worst = _f(facts, "worst_banding")
    nd = _f(facts, "null_distance")
    nbrs = [f for f in facts if f.kind == "neighbour"]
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
        rec.append(f"Images {lo} to {hi} are also acceptable [{win.id}]." if lo != hi
                   else f"No neighbouring image is within the acceptable range [{win.id}].")
    votes = [f for f in facts if f.kind == "vote"]
    dec_f = _f(facts, "decision")
    vids = ",".join(f.id for f in votes)
    named = " and ".join(f"{f.label.replace(' favours image', '')} favours image {f.value}" for f in votes)
    route = decision.route if decision is not None else None
    if len(votes) >= 2 and route == "llm":
        rec.append(f"The measurements disagreed: {named} [{vids}].")
        rec.append(f"The LLM arbitrator weighed the candidates and chose image {n} [{pick.id},{dec_f.id}].")
    elif len(votes) >= 2 and len({f.value for f in votes}) == 1:
        rec.append(f"The homogeneity measure and the banding detector agree on image {n} [{vids}].")
    elif len(votes) >= 2 and decision is not None and not decision.needs_arbitration:
        rec.append(f"The tools point to neighbouring images: {named} [{vids}].")
    top = rank.value[0] == n
    why = list(decision.rationale) if route == "llm" else []
    why += [f"Image {n} has the most even signal over the heart muscle, with homogeneity "
            f"{hom.value:.3f} [{hom.id},{rank.id}]." if top else
            f"Image {n} has homogeneity {hom.value:.3f} [{hom.id}].",
            f"{pct(bfm.value)} of the heart muscle in image {n} lies inside a dark band [{bfm.id}]."]
    if nd is not None:
        why.append(f"Its offset is {nd.value:.1f} Hz away from the offsets at which heart pixels go dark [{nd.id}].")
    nb = []
    for f in nbrs:
        img = f.images[0]
        nb.append(f"Image {img} has homogeneity {f.value[0]:.3f} with {pct(f.value[1])} of the heart muscle banded "
                  f"[{f.id}].")
    w = worst.value
    nb.append(f"The strongest banding over the heart is in images {w[0]} and {w[1]} [{worst.id}]."
              if len(w) > 1 else f"The strongest banding over the heart is in image {w[0]} [{worst.id}].")
    cav = []
    if decision is not None and decision.needs_arbitration and route != "llm" and len(votes) >= 2:
        imgs = sorted({f.value for f in votes})
        cav.append(f"The tools disagreed ({named}) and no arbitration result was available, so the "
                   f"homogeneity choice is shown [{vids}]." if len(imgs) > 1 else
                   f"The banding over image {n} is borderline and no arbitration result was available [{bfm.id}].")
    if not sign.value:
        cav.append(f"The scanner's sign convention is not confirmed, so use the image number rather than a Hz value [{sign.id}].")
    miss = _f(facts, "missing")
    if miss is not None:
        mv = miss.value
        cav.append(f"Image {mv[0]} was missing from the upload [{miss.id}]." if len(mv) == 1 else
                   f"Images {', '.join(map(str, mv[:-1]))} and {mv[-1]} were missing from the upload [{miss.id}].")
    if sel.abstain:
        cav.append(f"{ab.value} [{ab.id}]")
    cav.append(f"Measurements use one heart outline shared by all {_f(facts, 'count').value} images "
               f"[{_f(facts, 'count').id}].")
    return [{"title": t, "sentences": s} for t, s in zip(SECTIONS, (rec, why, nb, cav)) if s]


# ---------------------------------------------------------------- LLM writer
SYSTEM = (
    "You write a short technical note for an MRI radiographer choosing a bSSFP frequency offset. "
    "Use ONLY the facts provided. Every sentence must end with the IDs of the facts it uses, like [F3] or [F3,F5]. "
    "Copy numbers exactly as given (percentages may be written as value*100 with one decimal). "
    "Do not mention diagnosis, disease, cardiac motion, cine quality over time, or safety. "
    "Refer to images by image number. If the sign convention is not confirmed, never tell anyone to enter a Hz value. "
    'Return JSON: {"sections":[{"title":"Recommendation","sentences":[...]},{"title":"Why this image",...},'
    '{"title":"Why not the neighbours",...},{"title":"Caveats",...}]}'
)


def llm_enabled() -> bool:
    return os.environ.get("LLM_REPORT_ENABLED", "false").lower() == "true" and bool(os.environ.get("LLM_API_KEY"))


def llm_report(facts: list[Fact], timeout: float = 12.0) -> list[dict]:
    payload = {"facts": [f.as_dict() for f in facts], "glossary": GLOSSARY}
    r = httpx.post(
        os.environ.get("LLM_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/") + "/chat/completions",
        headers={"Authorization": f"Bearer {os.environ['LLM_API_KEY']}"},
        json={"model": os.environ.get("LLM_MODEL", "qwen/qwen3.8-27b"), "temperature": 0,
              "response_format": {"type": "json_object"},
              "messages": [{"role": "system", "content": SYSTEM},
                           {"role": "user", "content": json.dumps(payload)}]},
        timeout=timeout)
    r.raise_for_status()
    content = r.json()["choices"][0]["message"]["content"]
    data = json.loads(re.sub(r"^```(json)?|```$", "", content.strip()))
    sections = data["sections"]
    if not isinstance(sections, list) or not all("sentences" in s for s in sections):
        raise ValueError("bad schema")
    return sections
