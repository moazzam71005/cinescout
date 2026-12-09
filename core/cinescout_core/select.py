"""Frozen selector: pick, acceptable window and abstain rules (config-driven, never tuned)."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field, asdict
from pathlib import Path

import yaml

from .measure import ImageMetrics

CONFIG_PATH = Path(__file__).resolve().parent / "config" / "selector_v0_1.yaml"


def load_config(path: Path = CONFIG_PATH) -> dict:
    raw = path.read_bytes()
    cfg = yaml.safe_load(raw)
    cfg["hash"] = hashlib.sha256(raw).hexdigest()[:8]
    return cfg


@dataclass
class Selection:
    image_no: int | None
    offset_hz: float | None
    window: list[int]
    abstain: bool
    abstain_reason: str | None
    scores: dict[int, float | None] = field(default_factory=dict)
    margin_to_next: float | None = None

    def as_dict(self):
        d = asdict(self)
        d["scores"] = {str(k): v for k, v in self.scores.items()}
        return d


def fingerprint_mismatches(meta: dict, cfg: dict) -> list[str]:
    fp = cfg["fingerprint"]
    out = []
    if not str(meta.get("sequence", "")).startswith(fp["sequence_prefix"]):
        out.append(f"sequence {meta.get('sequence') or 'unknown'} (expected {fp['sequence_prefix']}…)")
    if meta.get("flip_angle") and abs(float(meta["flip_angle"]) - fp["flip_angle"]) > fp.get("flip_angle_tolerance", 5):
        out.append(f"flip angle {meta['flip_angle']:g}° (expected {fp['flip_angle']}°)")
    if meta.get("max_instance", meta.get("n_images")) != fp["n_images"]:
        out.append(f"{meta.get('max_instance')} offsets (expected {fp['n_images']})")
    return out


def select(rows: list[ImageMetrics], cfg: dict, protocol_mismatches: int = 0) -> Selection:
    scores = {r.image_no: r.homogeneity for r in rows}
    valid = [r for r in rows if r.homogeneity is not None]
    if not valid:
        return Selection(None, None, [], True,
                         "No myocardium was found, so banding over the heart can't be measured.", scores)
    best = max(valid, key=lambda r: (r.homogeneity, -abs(r.offset_hz)))
    frac = cfg["window"]["fraction_of_best"]
    order = [r.image_no for r in rows]
    by_no = {r.image_no: r for r in rows}
    i = order.index(best.image_no)
    lo = hi = i

    def ok(j):
        h = by_no[order[j]].homogeneity
        return h is not None and h >= frac * best.homogeneity

    while lo > 0 and ok(lo - 1):
        lo -= 1
    while hi < len(order) - 1 and ok(hi + 1):
        hi += 1
    window = order[lo:hi + 1]
    others = [r.homogeneity for r in valid if r.image_no != best.image_no]
    margin = (best.homogeneity - max(others)) if others else None

    reason = None
    ab = cfg["abstain"]
    if best.homogeneity < ab["min_best_homogeneity"]:
        reason = (f"Every offset has uneven signal over the heart (best homogeneity "
                  f"{best.homogeneity:.2f}, below {ab['min_best_homogeneity']:.2f}).")
    else:
        rivals = [r for r in valid if r.image_no not in window and abs(order.index(r.image_no) - i) >= 2
                  and r.homogeneity >= best.homogeneity * (1 - ab["rival_margin"])]
        if rivals:
            reason = (f"Two separate regions look equally good (images {best.image_no} and "
                      f"{rivals[0].image_no}).")
    if reason is None and protocol_mismatches > 1:
        reason = "The scan protocol differs from the one CineScout was developed on in more than one way."
    return Selection(best.image_no, best.offset_hz, window, reason is not None, reason, scores, margin)
