"""Build the landing-page demo data (web/src/lib/demoScan.json) from one anonymised series.

    python evals/make_demo_scan.py --series <folder with the 13 DICOM files>

Runs the normal pipeline without the LLM and stores what the slider draws: the measurements of each image, the
outline of the heart muscle, and the muscle pixels that count as banded. Coordinates are scan pixels.
"""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.ndimage import gaussian_filter1d

from run_eval import ROOT, files_of  # also puts core/ on the path
from cinescout_core import ingest
from cinescout_core.pipeline import analyse
from cinescout_core.segment import Segmenter

MYO, LV, BANDED = 2, 1, 0.6  # mask labels; a muscle pixel below 60 % of the mean is banded


def outline(region: np.ndarray, centre, n: int = 90) -> str:
    """Closed path around a region that is star-shaped from `centre`, lightly smoothed."""
    cy, cx = centre
    radii = []
    for a in np.linspace(0, 2 * np.pi, n, endpoint=False):
        r = np.arange(0, 90, 0.25)
        y, x = np.round(cy + r * np.sin(a)).astype(int), np.round(cx + r * np.cos(a)).astype(int)
        radii.append(r[region[y, x]].max() + 0.5)
    radii = gaussian_filter1d(radii, 1.5, mode="wrap")
    a = np.linspace(0, 2 * np.pi, n, endpoint=False)
    pts = zip(cx + 0.5 + radii * np.cos(a), cy + 0.5 + radii * np.sin(a))
    return "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in pts) + "Z"


def pixels(mask: np.ndarray) -> str:
    """One path with a 1-pixel-high box per horizontal run."""
    out = []
    for y in np.unique(np.nonzero(mask)[0]):
        xs = np.nonzero(mask[y])[0]
        for run in np.split(xs, np.nonzero(np.diff(xs) > 1)[0] + 1):
            out.append(f"M{run[0]} {y}h{len(run)}v1h-{len(run)}z")
    return "".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--series", required=True, type=Path)
    files = files_of(ap.parse_args().series)
    seg = Segmenter.shared()
    r = analyse(files, segmenter=seg, use_llm=False, use_arbitration=False, neural_scores={})
    series, _ = ingest.read_series(files)
    mask = seg.consensus(series.images)
    centre = [c.mean() for c in np.nonzero(mask == LV)]
    images = []
    for im, row in zip(series.images, r.images):
        dark = (mask == MYO) & (im < BANDED * im[mask == MYO].mean())
        assert abs(dark.sum() / (mask == MYO).sum() - row.banded_fraction) < 1e-9
        images.append(dict(no=row.image_no, hz=int(row.offset_hz), homogeneity=round(row.homogeneity, 3),
                           banded=round(row.banded_fraction, 4), dark=pixels(dark)))
    out = dict(width=mask.shape[1], height=mask.shape[0], pick=r.selection.image_no, window=r.selection.window,
               votes={v.key: v.image_no for v in r.decision.votes if v.enabled},
               epi=outline((mask == MYO) | (mask == LV), centre), endo=outline(mask == LV, centre), images=images)
    path = ROOT / "web/src/lib/demoScan.json"
    path.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(path, path.stat().st_size, "bytes; pick", out["pick"], "votes", out["votes"])


if __name__ == "__main__":
    main()
