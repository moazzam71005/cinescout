"""Scanner advice (beta): what to try on the scanner when no offset in the scout is good enough.

Rules only, no LLM. It runs after the image has been chosen and the report written, so it cannot change either.
Each finding cites measured facts and passes the same checker as the report. The steps are general 3T practice
from the sources in the config and are labelled as such.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

import yaml

from .explain import Fact, pct
from .measure import ImageMetrics
from .select import CONFIG_DIR, Selection
from .verify import check_sentence

CONFIG_PATH = CONFIG_DIR / "scanner_advice_v0_1.yaml"

HEADLINES = {
    "none": "No scanner change suggested",
    "consider": "Consider a new shim",
    "reshim": "No offset is good enough: re-shim and repeat the scout",
    "recentre": "The best offset is at the end of the scout",
    "position": "The heart muscle was not found",
}


@dataclass
class Advice:
    level: str                       # none | consider | reshim | recentre | position
    headline: str
    findings: list[str]              # measured, each with fact citations
    steps: list[dict] = field(default_factory=list)
    checks: list[str] = field(default_factory=list)
    version: str = ""

    def as_dict(self):
        return asdict(self)


def load_advice_config() -> dict:
    return yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))


def _level(rows: list[ImageMetrics], sel: Selection, cfg: dict, missing: list[int]) -> str:
    valid = [r for r in rows if r.banded_fraction is not None]
    if not valid:
        return "position"
    lowest = min(r.banded_fraction for r in valid)
    a = cfg["arbitration"]
    if lowest > a["reject_bfm"] or max(r.homogeneity for r in valid) < cfg["abstain"]["min_best_homogeneity"]:
        return "reshim"
    ends = (rows[0].image_no, rows[-1].image_no)
    at_lowest = {r.image_no for r in valid if r.banded_fraction == lowest}
    # An end pick alone is not enough: if an inner image has less banding, the sweep did cover a good region.
    # With images missing, the end of the upload need not be the end of the scout.
    if not sel.abstain and sel.image_no in ends and at_lowest <= set(ends) and not missing:
        return "recentre"
    if lowest > a["borderline_bfm"]:
        return "consider"
    return "none"


def scanner_advice(rows: list[ImageMetrics], sel: Selection, cfg: dict, facts: list[Fact], missing: list[int],
                   sign_confirmed: bool, conf: dict | None = None) -> tuple[Advice | None, list[Fact]]:
    """Returns the advice and the facts it adds. None when it is switched off or the selector has no banding limit."""
    conf = conf or load_advice_config()
    if not conf.get("enabled") or "arbitration" not in cfg:
        return None, []
    level = _level(rows, sel, cfg, missing)
    new: list[Fact] = []

    def add(kind, label, value, images=()):
        new.append(Fact(f"F{len(facts) + len(new) + 1}", kind, label, value, "", list(images)))
        return new[-1]

    def known(kind):
        return next((f for f in facts if f.kind == kind), None)

    found: list[str] = []
    if level == "position":
        found.append(f"The heart muscle could not be measured in this series [{known('abstain').id}].")
    else:
        valid = [r for r in rows if r.banded_fraction is not None]
        low = min(valid, key=lambda r: (r.banded_fraction, -r.homogeneity))
        best = max(valid, key=lambda r: r.homogeneity)
        limit = known("rule") or add("rule", "banded fraction limit for an acceptable image",
                                     cfg["arbitration"]["reject_bfm"])
        lf = add("lowest_banding", f"lowest banded fraction in the series, image {low.image_no}",
                 round(low.banded_fraction, 3), [low.image_no])
        tail = f"image {low.image_no}, with {pct(round(low.banded_fraction, 3))} of the heart muscle in a dark band"
        lim = f"{limit.value * 100:g}%"
        if low.banded_fraction > limit.value:
            found.append(f"Every image is above the banding limit of {lim} [{limit.id},{lf.id}].")
        elif level == "consider":
            found.append(f"The banding is close to the limit of {lim} even at the best offset [{limit.id},{lf.id}].")
        found.append(f"The lowest banding is in {tail} [{lf.id}].")
        floor = cfg["abstain"]["min_best_homogeneity"]
        if best.homogeneity < floor:
            hf = add("best_homogeneity", f"highest homogeneity in the series, image {best.image_no}",
                     round(best.homogeneity, 3), [best.image_no])
            ff = add("rule", "lowest homogeneity that is accepted", floor)
            found.append(f"The signal over the heart is uneven at every offset: the highest homogeneity is "
                         f"{best.homogeneity:.3f}, below {floor:g} [{hf.id},{ff.id}].")
        if level == "recentre":
            ef = add("scout_ends", "first and last image of the scout", [rows[0].image_no, rows[-1].image_no],
                     [rows[0].image_no, rows[-1].image_no])
            found.append(f"Image {sel.image_no} is at the end of the scout, so a better offset may lie just outside it "
                         f"[{ef.id}].")
    if missing and level != "none" and (mf := known("missing")):
        found.append(f"Some images were missing from the upload, so check the full scout first [{mf.id}].")

    by_id = {f.id: f for f in facts + new}
    images = {r.image_no for r in rows}
    found = [s for s in found if check_sentence(s, by_id, images, sign_confirmed) is None]   # never show an unchecked one
    steps = [{"title": s["title"], "detail": s["detail"], "sources": [conf["sources"][k] for k in s["sources"]]}
             for s in (conf["steps"][k] for k in conf["plans"].get(level, []))]
    return Advice(level, HEADLINES[level], found, steps,
                  conf["checks"] if level in ("reshim", "consider") else [], conf["version"]), new
