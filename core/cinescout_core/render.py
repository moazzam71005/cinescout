"""PNG rendering: per-image greyscale, overlay (myocardium contour + banded pixels), band-null map."""
from __future__ import annotations

import base64
import io

import numpy as np
from PIL import Image
from scipy import ndimage

from .measure import BAND_THRESHOLD, myo_mask

CONTOUR = (255, 159, 10)    # --contour
BAND = (191, 90, 242)       # --band


def _png(arr: np.ndarray) -> str:
    buf = io.BytesIO()
    Image.fromarray(arr).save(buf, format="PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def series_window(images: list[np.ndarray]) -> tuple[float, float]:
    """One display window for the whole series, so brightness is comparable between offsets."""
    stack = np.stack(images)
    return float(np.percentile(stack, 0.5)), float(np.percentile(stack, 99.5))


def to_uint8(img: np.ndarray, win: tuple[float, float]) -> np.ndarray:
    lo, hi = win
    return (np.clip((img - lo) / max(hi - lo, 1e-6), 0, 1) * 255).astype(np.uint8)


def render_image(img: np.ndarray, win) -> str:
    return _png(to_uint8(img, win))


def render_overlay(img: np.ndarray, mask: np.ndarray, win) -> str:
    """Transparent RGBA layer: contour of the myocardium + banded myocardium pixels."""
    h, w = img.shape
    rgba = np.zeros((h, w, 4), np.uint8)
    myo = myo_mask(mask)
    if myo.any():
        px = img[myo]
        banded = myo & (img < BAND_THRESHOLD * float(px.mean()))
        rgba[banded] = (*BAND, 170)
        edge = myo & ~ndimage.binary_erosion(myo)
        rgba[edge] = (*CONTOUR, 255)
    return _png(rgba)


def render_null_map(nmap: np.ndarray, body: np.ndarray, center_hz: float = 0.0, span_hz: float = 150.0) -> str:
    """Diverging map of the offset at which each pixel goes dark: blue = negative, red = positive."""
    t = np.clip((nmap - center_hz) / span_hz, -1, 1)
    r = np.where(t > 0, 1.0, 1.0 + t)
    g = 1.0 - np.abs(t)
    b = np.where(t < 0, 1.0, 1.0 - t)
    rgb = (np.stack([r, g, b], -1) * 255).astype(np.uint8)
    rgb[~body] = (rgb[~body] * 0.12).astype(np.uint8)
    return _png(rgb)


def body_mask(images: list[np.ndarray]) -> np.ndarray:
    mean = np.stack(images).mean(0)
    thr = np.percentile(mean, 60)
    m = ndimage.binary_opening(mean > thr * 0.5, iterations=2)
    return ndimage.binary_fill_holes(m)
