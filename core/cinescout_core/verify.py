"""Deterministic claim verifier — the safety contract for every report sentence.

A sentence passes only if:
  1. it cites at least one existing fact ID;
  2. every number in it matches a value of a cited fact (raw, x100 for %, rounded);
  3. every "image N", also inside a list or a range, exists in the series and belongs to a cited fact;
  4. comparatives (lowest/highest/best/worst/most/least/only/all/every) cite a ranking fact;
  5. it avoids forbidden topics (diagnosis, motion over time, safety claims);
  6. while the Hz values are unconfirmed, it gives no instruction to set a Hz value.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, asdict

from .explain import Fact

CITE = re.compile(r"\[(F\d+(?:\s*,\s*F\d+)*)\]")
NUM = re.compile(r"(?<![A-Za-z])[-+−]?\d+(?:\.\d+)?")
_RANGE = r"(?:to|through|–|-)"
IMAGE_REF = re.compile(rf"\bimages?\s+\d+(?:\s*(?:,\s*(?:and|or)\b|,|and\b|or\b|{_RANGE})\s*\d+)*", re.I)
IMAGE_RANGE = re.compile(rf"(\d+)\s*{_RANGE}\s*(\d+)", re.I)
SIGNED_HZ = re.compile(r"(?<![\w.])([-+−])(\d+(?:\.\d+)?)\s*(?:hz|hertz)\b", re.I)
COMPARATIVE = re.compile(r"\b(lowest|highest|best|worst|most|least|only|all|every|strongest|weakest|minimum|maximum)\b", re.I)
RANK_KINDS = {"rank_homogeneity", "worst_banding", "pick", "window", "count", "abstain", "vote", "tool", "decision",
              "rank_candidates_homogeneity", "rank_candidates_banding", "rule", "rank_banding", "ruled_out",
              "lowest_banding", "best_homogeneity"}
FORBIDDEN = re.compile(
    r"\b(diagnos\w*|disease|patholog\w*|infarct\w*|ischemi\w*|ischaemi\w*|cardiomyopath\w*|ejection|"
    r"temporal(ly)?\s+(instab\w*|variab\w*)|cardiac motion|wall motion|motion artefact|motion artifact|"
    r"safe(ly|ty)?|guarantee\w*|definitely|certainly)\b", re.I)
# The gap may hold a decimal point, but no full stop: "12.5 Hz" is as much an instruction as "12 Hz".
HZ_INSTRUCTION = re.compile(r"\b(set|enter|use|tune|adjust|choose|select|apply)\b(?:[^.]|\.(?=\d)){0,60}?\d\s*(?:hz|hertz)\b", re.I)


@dataclass
class FailedClaim:
    sentence: str
    reason: str

    def as_dict(self):
        return asdict(self)


def _numbers_of(f: Fact) -> set[float]:
    out: set[float] = set()

    def walk(v):
        if isinstance(v, bool):
            return
        if isinstance(v, (int, float)):
            out.add(float(v))
            out.add(round(float(v) * 100, 1))
        elif isinstance(v, (list, tuple)):
            for x in v:
                walk(x)
        elif isinstance(v, str):
            for m in NUM.findall(v):
                out.add(float(m.replace("−", "-")))
    walk(f.value)
    for i in f.images:
        out.add(float(i))
    return out


def _matches(x: float, allowed: set[float]) -> bool:
    for a in allowed:
        for nd in (0, 1, 2, 3):
            if round(a, nd) == x or abs(abs(a) - abs(x)) < 1e-9:
                return True
    return False


def verify_report(sections: list[dict], facts: list[Fact], image_numbers: list[int],
                  sign_confirmed: bool) -> list[FailedClaim]:
    by_id = {f.id: f for f in facts}
    failed: list[FailedClaim] = []
    if not sections:
        return [FailedClaim("", "empty report")]
    for sec in sections:
        for s in sec.get("sentences", []):
            reason = check_sentence(s, by_id, set(image_numbers), sign_confirmed)
            if reason:
                failed.append(FailedClaim(s, reason))
    return failed


def check_sentence(s: str, by_id: dict[str, Fact], images: set[int], sign_confirmed: bool) -> str | None:
    if not isinstance(s, str) or not s.strip():
        return "empty sentence"
    cites = [c.strip() for m in CITE.findall(s) for c in m.split(",")]
    if not cites:
        return "no fact cited"
    unknown = [c for c in cites if c not in by_id]
    if unknown:
        return f"unknown fact {unknown[0]}"
    cited = [by_id[c] for c in cites]
    body = CITE.sub("", s)
    if FORBIDDEN.search(body):
        return f"forbidden topic: '{FORBIDDEN.search(body).group(0)}'"
    if not sign_confirmed and HZ_INSTRUCTION.search(body):
        return "Hz instruction while the Hz values are unconfirmed"
    about = {i for f in cited for i in f.images}
    known = set(images) | about  # e.g. a "missing images" fact
    for m in IMAGE_REF.finditer(body):
        for g in re.findall(r"\d+", m.group(0)):
            if int(g) not in known:
                return f"image {g} does not exist"
            if int(g) not in about:
                return f"image {g} is not in the cited facts"
        for lo, hi in IMAGE_RANGE.findall(m.group(0)):  # "images 5 to 9" also speaks for 6, 7 and 8
            for i in range(int(lo) + 1, int(hi)):
                if i in images and i not in about:
                    return f"image {i} is not in the cited facts"
    allowed: set[float] = set()
    for f in cited:
        allowed |= _numbers_of(f)
    # image numbers named as "image N" / "images N to M" are checked above, not as values
    for tok in NUM.findall(IMAGE_REF.sub(" ", body)):
        x = float(tok.replace("−", "-").replace("+", ""))
        if not _matches(x, allowed) and not _matches(-x, allowed):
            return f"number {tok} not supported by cited facts"
    for sign, digits in SIGNED_HZ.findall(body):  # the wrong sign is another image, on the other side of 0 Hz
        x = float(digits) if sign == "+" else -float(digits)
        if x and x not in allowed:
            return f"{sign}{digits} Hz has the wrong sign for the cited facts"
    if COMPARATIVE.search(body) and not any(f.kind in RANK_KINDS for f in cited):
        return f"comparative '{COMPARATIVE.search(body).group(0)}' without a ranking fact"
    return None
