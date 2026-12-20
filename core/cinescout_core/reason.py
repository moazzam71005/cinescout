"""Agentic reasoning: the LLM explains the selection, a deterministic checker reviews it, the LLM repairs it.

The image is already chosen when this runs, so the text can explain the choice but never change it. The research
reports (Exp 11 to 18) had the same parts, but nothing checked them and some sentences were not true.

    draft -> check every sentence -> drop what fails -> if a whole part is gone, send the problems back once
          -> template for what is still missing

One request is the normal case: a free LLM account has a small daily quota, and the arbitration needs it more.

Besides the general rules in verify.py, a reasoning sentence must agree with the measurements of the image it names,
with what each tool found and with the recommendation (check_reasoning).
"""
from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Callable, Optional

from .explain import Fact, GLOSSARY, REASONING, SHORT
from .measure import ImageMetrics
from .verify import CITE, COMPARATIVE, IMAGE_REF, RANK_KINDS, FailedClaim, check_sentence

log = logging.getLogger(__name__)

MAX_SENTENCES = 5
HIDDEN = {"offset", "null_distance", "sign", "missing"}   # not needed to explain the choice
REPAIR_BUDGET_S = 15.0   # no second round when the first took longer: the reader is waiting

SYSTEM = (
    "You explain to an MRI radiographer why one image of a bSSFP frequency scout was recommended. Each image was "
    "acquired at another frequency offset; dark bands move with the offset. The image is ALREADY chosen: explain the "
    "choice, do not question or change it. You see measured facts only, never the images. Reason from the evidence "
    "to the choice: what each tool found, how the findings fit together or conflict and what settles it, and why "
    "the closest alternatives lost. Say what the numbers mean for the choice; do not just list them. If the margin "
    "is small or the tools disagreed, say so plainly. In 'weighing', connect the findings (because, although, so): what "
    "the chosen image gives up and what it gains against the closest other image. compared_with_recommended lists "
    "these trade-offs.\n"
    "Every sentence is checked by a program and removed if it breaks a rule:\n"
    "- End every sentence with the IDs of the facts it uses, like [F3] or [F3,F5], before the full stop. Cite a fact "
    "about every image you name.\n"
    "- Write 'image N', never 'both images' or 'this image'. A sentence that contains a decimal number or a "
    "percentage names exactly ONE image, and the numbers are that image's own. Compare two images in words.\n"
    "  Right: 'Image 7 has less even signal than image 6 [F15].' Right: 'Image 7 has homogeneity 0.830 [F15].' "
    "Wrong: 'Image 7 has homogeneity 0.830, lower than 0.832 in image 6 [F15].'\n"
    "- Copy numbers exactly. Do not calculate new numbers such as differences.\n"
    "- Words like highest, lowest, best, most, all, every or only need a ranking, vote or limit fact in the citation.\n"
    "- Never write that an image is the only one, unless it is the only image within the banding limit.\n"
    "- Call the tools by the names given under tools and mention no other tool.\n"
    "- Do not mention Hz values, diagnosis, disease, motion, heart function or safety.\n"
    "Short, plain sentences. Reply with JSON only: "
    '{"evidence": [one sentence per tool under tools: what it found], "weighing": [2-4 sentences: how the evidence fits together '
    'and what settles the choice], "alternatives": [1-3 sentences: why the closest other images were not chosen]}'
)

_HOM = r"(?:homogeneity|even signal|signal)"
_BAND = r"(?:band\w*)"
_TOP_HOM = re.compile(rf"\b(?:highest|best|most even|greatest|maximum)\b[^.;]{{0,30}}?\b{_HOM}", re.I)
_LOW_HOM = re.compile(r"\b(?:lowest|worst|least even|minimum)\b[^.;]{0,20}?\bhomogeneity", re.I)
_LOW_BAND = re.compile(rf"\b(?:lowest|least|smallest|minimum)\b[^.;]{{0,40}}?\b{_BAND}", re.I)
_TOP_BAND = re.compile(rf"\b(?:highest|most|strongest|worst|greatest|maximum)\b(?! even)(?:(?!\band\b|\bbut\b|\bwith\b)[^.;,]){{0,40}}?\b{_BAND}", re.I)
_THAN = re.compile(r"\bimage (\d+)\b((?:(?!\bimage )[^.;])*?)\b(higher|lower|more|less|fewer|smaller|larger)\b"
                   r"((?:(?!\bimage )[^.;])*?)\bthan (?:(?!\bimage )[^.;]){0,20}?\bimage (\d+)", re.I)
_ALONE = re.compile(r"\b(higher|lower|more|less|fewer|smaller|larger)\b([^.;]{0,30})", re.I)
_METRIC = re.compile(r"homogene\w*|even\b|band\w*", re.I)
_SECOND = re.compile(r"\bimage (\d+)(?: \w+){0,2} (?:second|runner-up)\b", re.I)
_VOTE = r"\b(?:favou?r|pick|chose|choose|vot|select|prefer|name|point|rank|identif|found)\w*\b[^.;,]{0,30}?\bimages? (\d+)"
_OVER = re.compile(r"\b(?:above|over|exceed\w*|beyond|fail\w*|break\w*)\b[^.;]{0,30}?\blimit", re.I)
_UNDER = re.compile(r"\b(?:below|under|within|inside|meet\w*|pass\w*|respect\w*)\b[^.;]{0,30}?\blimit", re.I)
_NOT = re.compile(r"\b(?:not|no|never|neither|without)\b|n't\b", re.I)
_RECOMMEND = re.compile(r"\b(?:recommend\w*|use|final choice|selected image|chosen image)\b[^.;,]{0,20}?\bimage (\d+)", re.I)
_HZ = re.compile(r"\bhz\b|\bhertz\b", re.I)
_DECIMAL = re.compile(r"\d+\.\d+|\d+(?:\.\d+)?\s*%")

_SUBJECT_THAN = re.compile(r"\bimage (\d+)\b[^.;]*?\bthan\b[^.;]*?\bimage (\d+)", re.I)
_AGAINST = re.compile(r"\bcompared (?:with|to) image (\d+)\b[^.;]*?\bimage (\d+)", re.I)
_PART = re.compile(r"\b(higher|lower|more|less|fewer|smaller|larger|weaker|stronger|shallower|deeper)\b[^.;,]{0,40}?"
                   r"\b(homogene\w*|even|band\w*|depth)\b", re.I)


@dataclass
class Reasoning:
    steps: dict[str, list[str]] = field(default_factory=dict)   # key -> verified sentences
    removed: list[FailedClaim] = field(default_factory=list)    # what the checker refused, for the record
    rounds: int = 0
    error: Optional[str] = None


def _named(body: str) -> list[int]:
    return [int(g) for m in IMAGE_REF.finditer(body) for g in re.findall(r"\d+", m.group(0))]


def wrong_comparison(body: str, hom: dict[int, float], band: dict[int, float], depth: dict[int, float]) -> str | None:
    """Every comparison in a sentence about exactly two images, also the second one after "and" or "but"."""
    if len(_named(body)) != 2 or _NOT.search(body):
        return None
    m = _SUBJECT_THAN.search(body)
    a, b = map(int, m.groups()) if m else (None, None)
    if m is None and (m := _AGAINST.search(body)):
        b, a = map(int, m.groups())
    if m is None or a == b:
        return None
    for part in re.split(r",|\b(?:and|but|while|although|though|with|despite)\b", body):
        p = _PART.search(part)
        if p is None or re.search(r"\buneven", part, re.I):
            continue
        word, what = p.group(1).lower(), p.group(2).lower()
        if word in ("shallower", "deeper") or re.search(r"\bdepth\b", part, re.I):
            vals = [depth]
        elif what.startswith("band"):
            vals = [band, depth] if word in ("weaker", "stronger") else [band]   # strength may mean extent or depth
        else:
            vals = [hom]
        up = word in ("higher", "more", "larger", "stronger", "deeper")
        known = [v for v in vals if a in v and b in v]
        if known and not any(v[a] > v[b] if up else v[a] < v[b] for v in known):
            return f"the comparison of images {a} and {b} is the wrong way round"
    return None


def check_reasoning(s: str, facts: dict[str, Fact], rows: list[ImageMetrics], votes: dict[str, int], pick: int,
                    limit: float | None, sign_confirmed: bool) -> str | None:
    """None when the sentence may be shown, else the reason it may not (also sent to the LLM for the repair)."""
    why = check_sentence(s, facts, {r.image_no for r in rows}, sign_confirmed)
    if why:
        return why
    body = CITE.sub("", s)
    if _HZ.search(body):
        return "mentions a Hz value"
    by = {r.image_no: r for r in rows if r.homogeneity is not None}
    named = _named(body)

    nums = _DECIMAL.findall(body)
    if nums:
        if len(set(named)) != 1:
            return "a sentence with a decimal number or percentage must name exactly one image"
        r = by.get(named[0])
        own = [] if r is None else [r.homogeneity, r.banded_fraction, r.banded_fraction * 100] + (
            [] if r.trough_depth is None else [r.trough_depth, r.trough_depth * 100])
        own += [] if limit is None else [limit, limit * 100]
        for t in nums:
            x, nd = float(t.rstrip("% ")), len(t.rstrip("% ").partition(".")[2])
            if not any(abs(round(v, nd) - x) < 1e-9 or abs(round(round(v, 3), nd) - x) < 1e-9 for v in own):
                return f"{t} is not a measurement of image {named[0]}"

    hom = {n: round(r.homogeneity, 3) for n, r in by.items()}
    band = {n: round(r.banded_fraction, 3) for n, r in by.items()}
    if named:
        for pat, vals, best, what in ((_TOP_HOM, hom, max, "highest homogeneity"), (_LOW_HOM, hom, min, "lowest homogeneity"),
                                      (_LOW_BAND, band, min, "least banding"), (_TOP_BAND, band, max, "most banding")):
            m = pat.search(body)
            if m is None:
                continue
            n = (_named(body[:m.start()]) or named[:1])[-1]   # the image mentioned just before the superlative
            if n in vals and vals[n] != best(vals.values()):
                return f"image {n} does not have the {what}"
    def wrong_way(a: int, word: str, before: str, after: str, b: int) -> bool:
        """The measure may follow the comparative ("less banding than") or come before it ("its banding is lower")."""
        near, far = _METRIC.findall(after), _METRIC.findall(before)
        what = (near or far[-1:] or [""])[0].lower()
        vals = band if what.startswith("band") else hom if what else None
        if vals is None or a not in vals or b not in vals:
            return False
        up = word.lower() in ("higher", "more", "larger")
        return not (vals[a] > vals[b] if up else vals[a] < vals[b])

    for a, before, word, after, b in _THAN.findall(body):
        if wrong_way(int(a), word, before, after, int(b)):
            return f"the comparison of images {a} and {b} is the wrong way round"
    depth = {n: round(r.trough_depth, 3) for n, r in by.items() if r.trough_depth is not None}
    why = wrong_comparison(body, hom, band, depth)
    if why:
        return why
    m = _ALONE.search(body)
    if m and not re.search(r"\bthan\b", body) and len(set(named)) == 1 and named[0] != pick:
        if wrong_way(named[0], m.group(1), body[:m.start()], m.group(2), pick):   # compared with the chosen image
            return f"the comparison of image {named[0]} with the recommended image is the wrong way round"
    if _SECOND.search(body):
        return "says which image came second; name only the first choice of each tool"
    if re.search(r"\b(?:only|sole|single)\b(?: \w+){0,2} (?:image|one|candidate|option)\b", body, re.I):
        ok = [n for n, r in by.items() if limit is not None and r.banded_fraction <= limit]
        window = next((f.value for f in facts.values() if f.kind == "window"), None)
        if re.search(r"\bacceptable\b", body, re.I) and not re.search(r"limit|threshold|band", body, re.I):
            if window != named[:1]:
                return f"says only one image is acceptable; the acceptable images are {window}"
        elif not re.search(r"limit|threshold", body, re.I) or ok != named[:1]:
            return f"says only one image qualifies; the images within the limit are {ok}"
    for key, name in SHORT.items():
        short = name.removeprefix("the ")
        if key not in votes and re.search(rf"\b{short.split()[0] if key == 'neural' else short}\b", body, re.I):
            return f"{name} was not run in this analysis, so do not mention it"
        for m in re.finditer(rf"\b{short}\b[^.;,]{{0,30}}?{_VOTE}", body, re.I):
            if int(m.group(1)) != votes[key]:
                return f"{name} named image {votes[key]}, not image {m.group(1)}"
    if re.search(r"\b(?:all|both|two|three)\b[^.;]{0,30}\bagree", body, re.I) and len(set(votes.values())) != 1:
        return "the tools did not name the same image"
    if re.search(r"\b(?:disagree\w*|conflict\w*|differ\w*)\b", body, re.I) and len(set(votes.values())) == 1 \
            and not _NOT.search(body):
        return "the tools named the same image"
    if limit is not None and named and not _NOT.search(body):
        for n in named[:1] if re.search(r"\bthan\b", body) else set(named):
            if n in by and _OVER.search(body) and by[n].banded_fraction <= limit:
                return f"image {n} is not above the banding limit"
            if n in by and _UNDER.search(body) and by[n].banded_fraction > limit:
                return f"image {n} is above the banding limit"
    if limit is not None and re.search(r"\b(?:settled|decided|decisive|deciding)\b", body, re.I) and "limit" in body.lower():
        if not any(n in by and by[n].banded_fraction > limit for n in votes.values() if n != pick):
            return "the banding limit did not settle it: every image the tools named is within the limit"
    m = _RECOMMEND.search(body)
    if m and int(m.group(1)) != pick and not _NOT.search(body):
        return f"the recommended image is {pick}"
    return None


def complete_citations(s: str, facts: list[Fact], pick: int) -> str:
    """Add the measured fact of an image, ranking or limit that the sentence uses but forgot to cite.

    This changes only the reference list: check_reasoning compares the claim itself with the measurements.
    """
    groups = list(CITE.finditer(s))
    if not groups:
        return s
    have = [c.strip() for g in groups for c in g.group(1).split(",")]
    cited = [f for f in facts if f.id in have]
    body, add = CITE.sub("", s), []

    def need(kinds: tuple[str, ...], image: int | None = None) -> None:
        f = next((f for k in kinds for f in facts if f.kind == k and (image is None or image in f.images)), None)
        if f is not None and f.id not in have + add:
            add.append(f.id)

    covered = {i for f in cited for i in f.images}
    for n in dict.fromkeys(_named(body)):
        if n not in covered:
            own = ("banded_fraction", "homogeneity") if re.search(r"band", body, re.I) else ("homogeneity", "banded_fraction")
            need((own if n == pick else ()) + ("candidate", "neighbour", "voted", "ruled_out"), n)
    if COMPARATIVE.search(body) and not any(f.kind in RANK_KINDS for f in cited):
        need(("rank_banding",) if re.search(r"band", body, re.I) else ("rank_homogeneity",))
    if re.search(r"\blimit\b", body, re.I) and not any(f.kind == "rule" for f in cited):
        need(("rule",))
    if not add:
        return s
    g = groups[-1]
    return f"{s[:g.start()]}[{g.group(1)},{','.join(add)}]{s[g.end():]}"


def _parse(raw: str) -> dict[str, list[str]]:
    m = re.search(r"\{.*\}", raw, re.S)
    d = json.loads(m.group(0)) if m else None
    if not isinstance(d, dict) or not any(k in d for k in REASONING):
        raise ValueError("bad schema")
    out = {}
    for k in REASONING:
        v = d.get(k) or []
        text = " ".join(x for x in ([v] if isinstance(v, str) else v) if isinstance(x, str))
        # one entry may hold several sentences; each ends with its citation
        sents = re.findall(r"[^\[\]]+(?:\[[^\]]*\]\s*)+\.?|[^\[\]]+$", text)
        out[k] = [t for t in (x.strip() for x in sents) if t][:MAX_SENTENCES]
    return out


def _trade_offs(facts: list[Fact], rows: list[ImageMetrics], pick: int, limit: float | None) -> list[str]:
    """Each voted or neighbouring image against the chosen one, worked out here so the LLM does not have to."""
    by = {r.image_no: r for r in rows if r.homogeneity is not None}
    ours, out = by[pick], []
    for n in sorted({f.images[0] for f in facts if f.kind in ("vote", "tool", "neighbour")} - {pick}):
        r = by[n]
        dh = round(r.homogeneity, 3) - round(ours.homogeneity, 3)
        db = round(r.banded_fraction, 3) - round(ours.banded_fraction, 3)
        say = lambda d, more, less, same: more if d > 0 else less if d < 0 else same  # noqa: E731
        over = "" if limit is None else ("; above the banding limit" if r.banded_fraction > limit else "; within the banding limit")
        out.append(f"image {n}: {'slightly ' if 0 < abs(dh) < .02 else ''}{say(dh, 'more even', 'less even', 'equally even')} signal and "
                   f"{'slightly ' if 0 < abs(db) < .01 else ''}{say(db, 'more', 'less', 'equal')} banding than image {pick}{over}")
    return out


def _readable(f: Fact) -> dict:
    """The fact as the LLM sees it: percentages instead of fractions, so that it copies what a reader expects."""
    v = f.value
    if f.kind in ("candidate", "neighbour", "voted"):
        v = f"homogeneity {v[0]:.3f}, {v[1] * 100:.1f}% of the heart muscle banded"
        return {"id": f.id, "fact": f"image {f.images[0]}: {v}"}
    if f.kind in ("banded_fraction", "rule"):
        v = f"{v * 100:.1f}%" if f.kind == "banded_fraction" else f"{v * 100:g}%"
    elif isinstance(v, float):
        v = f"{v:.3f}"
    return {"id": f.id, "fact": f.label.replace("banded fraction", "heart muscle banded"), "value": v}


def write_reasoning(facts: list[Fact], rows: list[ImageMetrics], sign_confirmed: bool, pick: int, decision,
                    limit: float | None, llm: Callable[[str, str], str]) -> Reasoning:
    by_id = {f.id: f for f in facts}
    tools = (getattr(decision, "tools", None) or decision.votes) if decision else []
    votes = {v.key: v.image_no for v in tools if v.enabled}
    task = {"recommended_image": pick, "facts": [_readable(f) for f in facts if f.kind not in HIDDEN],
            "glossary": {"homogeneity": GLOSSARY["homogeneity"], "heart muscle banded": GLOSSARY["banded_fraction"],
                         "band depth": GLOSSARY["band_depth"], "acceptable images": GLOSSARY["window"]}}
    if decision is not None:
        task["tools"] = {"favoured_image": {SHORT[k]: n for k, n in votes.items()}}
        if decision.route == "llm":
            task["arbitration"] = {"chosen": decision.llm_image, "rationale": decision.rationale}
    if limit is not None:
        task["images_within_banding_limit"] = [r.image_no for r in rows if (r.banded_fraction or 0) <= limit]
    task["compared_with_recommended"] = _trade_offs(facts, rows, pick, limit)
    out, user, t0 = Reasoning(), json.dumps(task), time.perf_counter()
    for round_no in (1, 2):
        try:
            draft = _parse(llm(SYSTEM, user))
        except Exception as e:  # timeout, HTTP, JSON: keep what an earlier round gave
            log.warning("LLM reasoning failed in round %d: %r", round_no, e)
            out.error = type(e).__name__
            break
        out.rounds = round_no
        bad = []
        for k, sents in draft.items():
            good = []
            for s in (complete_citations(x, facts, pick) for x in sents):
                why = check_reasoning(s, by_id, rows, votes, pick, limit, sign_confirmed)
                if why:
                    bad.append(FailedClaim(s, why))
                elif s not in good:
                    good.append(s)
            if not sents and k not in out.steps:
                bad.append(FailedClaim(k, "this part is empty"))
            if good and len(good) >= len(out.steps.get(k, [])):
                out.steps[k] = good
        out.removed += [b for b in bad if b.sentence not in REASONING]
        if all(out.steps.get(k) for k in REASONING) or time.perf_counter() - t0 > REPAIR_BUDGET_S:
            break
        user = json.dumps({**task, "your_previous_draft": draft,
                           "rejected_sentences": [{"sentence": b.sentence, "problem": b.reason} for b in bad],
                           "instruction": "Return the whole JSON again. Keep the sentences that were not rejected and "
                                          "rewrite the rejected ones so that the problem is gone."})
    return out
