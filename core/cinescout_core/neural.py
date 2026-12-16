"""Exp 17 neural voter: frozen DINOv2-Large (ViT-L/14) features + physics metrics -> BiLSTM sequence ranker.

Ported from the research repo (_test_dinov2_bilstm.py, _gen_exp5.py). Same backbone, features, network,
loss and training settings. Two differences, both corrections:
  * images come from the product's reader, ordered by InstanceNumber (fixes the Patient-BVE off-by-one);
  * the position feature is the image number (offset), not the index, so a missing image keeps positions right.

The ranker gives one score per image; its vote is the top-scoring image. It is one voter among the tools in
selector v0.2 (arbitrate.cast_votes), never the decision on its own.
`transformers` is imported lazily, so the app runs without it when the neural voter is off.
"""
from __future__ import annotations

import logging
import random
import threading
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from PIL import Image
from scipy.ndimage import gaussian_laplace

log = logging.getLogger(__name__)

BACKBONE = "facebook/dinov2-large"
FEAT_DIM = 2 * 1024 + 4 + 1          # CLS + mean patch, 4 physics metrics, position
TRAIN = dict(epochs=45, lr=8e-4, weight_decay=1e-3, sigma=1.2, dropout=0.2, hidden=128, layers=2)


# ----------------------------------------------------------------------------- features
def _minmax_u8(img: np.ndarray) -> np.ndarray:
    lo, hi = float(img.min()), float(img.max())
    return ((img - lo) / (hi - lo + 1e-8) * 255).astype(np.uint8)


def physics_metrics(img: np.ndarray) -> np.ndarray:
    """Exp 17 'CardioTune' metrics on a 256x256 min-max image: SNR, sharpness, homogeneity, CoV (centre disc)."""
    a = np.asarray(img, np.float32)
    res = np.array(Image.fromarray(a).resize((256, 256), resample=Image.BILINEAR), dtype=np.float32)
    lo, hi = res.min(), res.max()
    res = (res - lo) / (hi - lo + 1e-6) if hi > lo else np.zeros_like(res)
    H, W = res.shape
    Y, X = np.ogrid[:H, :W]
    dist = np.sqrt((X - W / 2) ** 2 + (Y - H / 2) ** 2)
    m, bg = dist < 45, dist > 75
    mu, sd, sd_bg = float(res[m].mean()), float(res[m].std()), float(res[bg].std())
    snr = mu / (sd_bg + 1e-6)
    sharp = float(np.var(gaussian_laplace(res, sigma=1.5)[m]))
    cov = sd / (mu + 1e-6)
    return np.array([snr, sharp, 1.0 / (cov + 1.0), cov], np.float32)


class Backbone:
    """Frozen DINOv2-Large. Loaded once per process (about 1.2 GB download on first use, then cached)."""
    _lock = threading.Lock()
    _inst: "Backbone | None" = None

    def __init__(self, name: str = BACKBONE):
        from transformers import AutoImageProcessor, AutoModel
        self.processor = AutoImageProcessor.from_pretrained(name)
        self.model = AutoModel.from_pretrained(name).eval()

    @classmethod
    def shared(cls) -> "Backbone":
        with cls._lock:
            if cls._inst is None:
                cls._inst = cls()
            return cls._inst

    @torch.inference_mode()
    def features(self, images: list[np.ndarray], batch: int = 16) -> torch.Tensor:
        out = []
        for i in range(0, len(images), batch):
            pil = [Image.fromarray(np.stack([_minmax_u8(im)] * 3, -1)) for im in images[i:i + batch]]
            hs = self.model(**self.processor(images=pil, return_tensors="pt")).last_hidden_state
            out.append(torch.cat([hs[:, 0, :], hs[:, 1:, :].mean(1)], -1))
        return torch.cat(out)                                   # [S, 2048]


def fuse(dino: torch.Tensor, images: list[np.ndarray], image_numbers: list[int]) -> torch.Tensor:
    n_offsets = max(image_numbers)  # position is relative to the sweep, whatever its length
    phys = torch.tensor(np.stack([physics_metrics(im) for im in images]))
    phys = (phys - phys.mean(0, keepdim=True)) / (phys.std(0, keepdim=True) + 1e-5)
    pos = torch.tensor([[-1 + 2 * (n - 1) / (n_offsets - 1)] for n in image_numbers], dtype=torch.float32)
    return torch.cat([dino.float(), phys, pos], -1)            # [S, 2053]


# ----------------------------------------------------------------------------- model
class BiLSTMRanker(nn.Module):
    def __init__(self, in_dim: int = FEAT_DIM, hidden: int = 128, layers: int = 2, dropout: float = 0.2):
        super().__init__()
        self.proj = nn.Sequential(nn.Linear(in_dim, 256), nn.LayerNorm(256), nn.GELU(), nn.Dropout(dropout),
                                  nn.Linear(256, 128), nn.LayerNorm(128), nn.GELU(), nn.Dropout(dropout))
        self.bilstm = nn.LSTM(128, hidden, num_layers=layers, batch_first=True, bidirectional=True,
                              dropout=dropout if layers > 1 else 0.0)
        self.head = nn.Sequential(nn.Linear(2 * hidden, 64), nn.GELU(), nn.Dropout(dropout), nn.Linear(64, 1))

    def forward(self, x: torch.Tensor) -> torch.Tensor:        # [B, S, D] -> [B, S]
        return self.head(self.bilstm(self.proj(x))[0]).squeeze(-1)


def _soft_target(n: int, gt_idx: int, sigma: float) -> torch.Tensor:
    t = torch.exp(-((torch.arange(n, dtype=torch.float32) - gt_idx) ** 2) / (2 * sigma ** 2))
    return t / t.sum()


def train(fused: list[torch.Tensor], gt_idx: list[int], seed: int = 42, **kw) -> BiLSTMRanker:
    """ListNet training against a Gaussian soft target around the expert's image (Exp 17 settings)."""
    p = {**TRAIN, **kw}
    random.seed(seed); np.random.seed(seed); torch.manual_seed(seed)
    model = BiLSTMRanker(hidden=p["hidden"], layers=p["layers"], dropout=p["dropout"])
    opt = torch.optim.AdamW(model.parameters(), lr=p["lr"], weight_decay=p["weight_decay"])
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=p["epochs"])
    model.train()
    for _ in range(p["epochs"]):
        order = list(range(len(fused)))
        random.shuffle(order)
        for i in order:
            target = _soft_target(len(fused[i]), gt_idx[i], p["sigma"]).unsqueeze(0)
            opt.zero_grad()
            loss = -(target * F.log_softmax(model(fused[i].unsqueeze(0)), -1)).sum(-1).mean()
            loss.backward()
            opt.step()
        sched.step()
    return model.eval()


@torch.inference_mode()
def scores(model: BiLSTMRanker, fused: torch.Tensor, image_numbers: list[int]) -> dict[int, float]:
    prob = F.softmax(model(fused.unsqueeze(0)).squeeze(0), -1).tolist()
    return {n: round(float(p), 5) for n, p in zip(image_numbers, prob)}


class NeuralRanker:
    """App-side voter: backbone + trained BiLSTM weights (a .pt file, never committed)."""

    def __init__(self, weights: str | Path):
        state = torch.load(weights, map_location="cpu", weights_only=True)
        self.model = BiLSTMRanker()
        self.model.load_state_dict(state)
        self.model.eval()
        self.backbone = Backbone.shared()
        self.checkpoint = Path(weights)

    def score(self, images: list[np.ndarray], image_numbers: list[int]) -> dict[int, float]:
        return scores(self.model, fuse(self.backbone.features(images), images, image_numbers), image_numbers)
