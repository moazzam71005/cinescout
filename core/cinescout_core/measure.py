"""Per-offset measurements over the consensus myocardium, plus the band-null map.

Definitions match the research repo's `freqscout_agent/tools/quality.py`:
  homogeneity          = max(0, 1 - std(myo) / mean(myo))
  banded_fraction_myo  = fraction of myocardium pixels below 0.60 x mean(myo)
  band_trough_depth    = (mean(myo) - P5(myo)) / mean(myo)
Band-null map (audit B2-A): for every pixel, the offset at which its signal is
lowest across the sweep. null_distance(f) = P5 over the dilated myocardium of
|f - f_null(pixel)| (Hz); a larger value means the heart is further from a dark band.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict

import numpy as np
from scipy import ndimage

from .segment import MYO

BAND_THRESHOLD = 0.60
MIN_MYO_PIXELS = 60


@dataclass
class ImageMetrics:
    image_no: int
    offset_hz: float
    homogeneity: float | None
    banded_fraction: float | None
    trough_depth: float | None
    myo_mean: float | None
    null_distance_hz: float | None

    def as_dict(self):
        return asdict(self)


def offsets_for(instance_numbers: list[int], min_hz: float, step_hz: float) -> list[float]:
    """Image n was acquired at min_hz + (n - 1) * step_hz (protocol convention)."""
    return [float(min_hz + (n - 1) * step_hz) for n in instance_numbers]


def myo_mask(mask: np.ndarray) -> np.ndarray:
    return mask == MYO


def myo_found(mask: np.ndarray) -> bool:
    return int(myo_mask(mask).sum()) >= MIN_MYO_PIXELS


def null_map(images: list[np.ndarray], offsets: list[float]) -> np.ndarray:
    stack = np.stack(images).astype(np.float32)
    return np.asarray(offsets, np.float32)[stack.argmin(0)]


def measure(images: list[np.ndarray], mask: np.ndarray, instance_numbers: list[int],
            offsets: list[float]) -> tuple[list[ImageMetrics], np.ndarray]:
    myo = myo_mask(mask)
    found = myo_found(mask)
    nmap = null_map(images, offsets)
    roi = ndimage.binary_dilation(myo, iterations=2) if found else myo
    rows: list[ImageMetrics] = []
    for img, n, f in zip(images, instance_numbers, offsets):
        if not found:
            rows.append(ImageMetrics(n, f, None, None, None, None, None))
            continue
        px = img[myo].astype(np.float64)
        mu = float(px.mean())
        sd = float(px.std())
        if mu > 1e-6:
            hom = max(0.0, 1.0 - sd / mu)
            bfm = float((px < BAND_THRESHOLD * mu).mean())
            trough = max(0.0, (mu - float(np.percentile(px, 5))) / mu)
        else:  # no signal over the whole muscle is the worst case, not a perfectly even one
            hom, bfm, trough = 0.0, 1.0, 1.0
        nd = float(np.percentile(np.abs(f - nmap[roi]), 5)) if roi.any() else None
        rows.append(ImageMetrics(n, f, hom, bfm, trough, mu, nd))
    return rows, nmap
