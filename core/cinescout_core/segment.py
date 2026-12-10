"""LVSA U-Net consensus segmentation (labels: 0 bg, 1 LV blood pool, 2 LV myocardium, 3 RV blood pool).

Ported from the research repo's `seg_advchain/adapter.py` (with the `_unpad` fix).
Per-image inference (D18: batch only if profiling on the host shows >= 30 % gain;
`consensus(..., batched=True)` exists for that profiling).
"""
from __future__ import annotations

import logging
import os
import threading
from pathlib import Path

import numpy as np
import torch

from .unet.unet import UNet

log = logging.getLogger(__name__)
CROP = 256
NUM_CLASSES = 4
LV, MYO, RV = 1, 2, 3  # standard LVSA labels (checked against the exp8 overlays: 1 sits inside the ring)

DEFAULT_WEIGHTS = Path(__file__).resolve().parent.parent / "weights" / "Unet_LVSA_best.pkl"


def weights_path() -> Path:
    return Path(os.environ.get("CINESCOUT_WEIGHTS", str(DEFAULT_WEIGHTS)))


class Segmenter:
    _instance: "Segmenter | None" = None
    _lock = threading.Lock()

    def __init__(self, checkpoint: Path | None = None):
        ckpt = Path(checkpoint or weights_path())
        if not ckpt.exists():
            raise FileNotFoundError(f"U-Net weights not found at {ckpt}. Set CINESCOUT_WEIGHTS.")
        torch.set_num_threads(max(1, os.cpu_count() or 1))
        model = UNet(input_channel=1, num_classes=NUM_CLASSES, feature_scale=1)
        raw = torch.load(str(ckpt), map_location="cpu", weights_only=False)
        state = raw.get("model_state", raw) if isinstance(raw, dict) else raw
        state = {k.replace("module.", "", 1): v for k, v in state.items()}
        missing, unexpected = model.load_state_dict(state, strict=False)
        if missing or unexpected:
            log.warning("U-Net load: missing=%s unexpected=%s", missing[:3], unexpected[:3])
        model.eval()
        self.model = model
        self.checkpoint = ckpt

    @classmethod
    def shared(cls) -> "Segmenter":
        with cls._lock:
            if cls._instance is None:
                cls._instance = cls()
            return cls._instance

    # ---------------------------------------------------------------- preprocessing
    @staticmethod
    def _prep(img: np.ndarray):
        g = img.astype(np.float32)
        lo, hi = float(g.min()), float(g.max())
        if hi > lo:
            g = (g - lo) / (hi - lo)
        g = (g - g.mean()) / max(float(g.std()), 1e-6)
        h, w = g.shape
        pt = (CROP - h) // 2 if h < CROP else 0
        pl = (CROP - w) // 2 if w < CROP else 0
        if h < CROP:
            g = np.pad(g, ((pt, CROP - h - pt), (0, 0)), mode="reflect")
        if w < CROP:
            g = np.pad(g, ((0, 0), (pl, CROP - w - pl)), mode="reflect")
        H, W = g.shape
        sh, sw = (H - CROP) // 2, (W - CROP) // 2
        g = g[sh:sh + CROP, sw:sw + CROP]
        net_h = pt - sh if h < CROP else -sh
        net_w = pl - sw if w < CROP else -sw
        return g, (h, w, net_h, net_w)

    @staticmethod
    def _unpad(pred: np.ndarray, geom) -> np.ndarray:
        h, w, ph, pw = geom
        r0, c0 = max(ph, 0), max(pw, 0)
        out = np.zeros((h, w), np.uint8)
        crop = pred[r0:min(r0 + h, CROP), c0:min(c0 + w, CROP)]
        # when the image was larger than CROP, place the prediction back centred
        rr = max(-ph, 0)
        cc = max(-pw, 0)
        out[rr:rr + crop.shape[0], cc:cc + crop.shape[1]] = crop
        return out

    # ---------------------------------------------------------------- inference
    def segment_one(self, img: np.ndarray) -> np.ndarray:
        g, geom = self._prep(img)
        with torch.inference_mode():
            pred = self.model(torch.from_numpy(g[None, None]).float()).argmax(1)[0].numpy().astype(np.uint8)
        return self._unpad(pred, geom)

    def consensus(self, images: list[np.ndarray], batched: bool = False) -> np.ndarray:
        """Per-pixel majority vote of the per-image label maps."""
        return self.consensus_with_agreement(images, batched)[0]

    def consensus_with_agreement(self, images: list[np.ndarray], batched: bool = False
                                 ) -> tuple[np.ndarray, np.ndarray, list[float]]:
        """Consensus mask; per pixel, the fraction of images whose own mask called it myocardium;
        per image, the Dice overlap of its own myocardium mask with the consensus myocardium."""
        if batched:
            preps = [self._prep(im) for im in images]
            x = torch.from_numpy(np.stack([p[0] for p in preps])[:, None]).float()
            with torch.inference_mode():
                preds = self.model(x).argmax(1).numpy().astype(np.uint8)
            masks = [self._unpad(p, g) for p, (_, g) in zip(preds, preps)]
        else:
            masks = [self.segment_one(im) for im in images]
        stack = np.stack(masks)
        votes = np.stack([(stack == c).sum(0) for c in range(NUM_CLASSES)])
        cons = votes.argmax(0).astype(np.uint8)
        return cons, (votes[MYO] / len(masks)).astype(np.float32), dice_to_consensus(masks, cons)


def dice_to_consensus(masks: list[np.ndarray], cons: np.ndarray) -> list[float]:
    ref = cons == MYO
    out = []
    for m in masks:
        own = m == MYO
        denom = int(own.sum() + ref.sum())
        out.append(round(2 * int((own & ref).sum()) / denom, 3) if denom else 0.0)
    return out
