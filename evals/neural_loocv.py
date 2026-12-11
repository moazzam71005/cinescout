"""Leave-one-patient-out evaluation of the Exp 17 ViT+BiLSTM ranker, on the product's reader (D12, D13).

Runs locally with the development data, NEVER in CI.

    python evals/neural_loocv.py --data E:/CINE-Test1/Dr-Dataset/1st_cohort_SAX \
        --gt "E:/CINE-Test1/1stcohortSAX (1).xlsx" [--seeds 3] [--save-final core/weights/vit_bilstm.pt]

1. DINOv2-Large features + physics metrics per patient (cached in evals/results/neural_features.local.pt).
2. For each patient: train the BiLSTM on the other 24, score the held-out series. --seeds N averages N training
   seeds (default 1, as in Exp 17; about 90 s per model on a laptop CPU).
3. Writes per-image held-out scores to evals/results/neural_loocv_scores.local.json (folder names: git-ignored)
   for `run_eval.py --arbitrate --neural-scores ...`, and a pseudonymous summary to neural_vit_bilstm_loocv.json.
--save-final trains one model on all patients for the app (its in-sample accuracy is NOT a result).
"""
from __future__ import annotations

import argparse
import json
import platform
import sys
import time
from pathlib import Path

import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
sys.path.insert(0, str(ROOT / "evals"))

from cinescout_core.ingest import read_folder  # noqa: E402
from cinescout_core import neural  # noqa: E402
from run_eval import EXCLUDE, load_gt, wilson  # noqa: E402

RES = ROOT / "evals" / "results"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--gt", required=True)
    ap.add_argument("--seeds", type=int, default=1)
    ap.add_argument("--save-final", default=None)
    args = ap.parse_args()

    gt = load_gt(args.gt)
    folders = sorted(p for p in Path(args.data).iterdir() if p.is_dir() and p.name not in EXCLUDE)
    cache = RES / "neural_features.local.pt"
    feats = torch.load(cache) if cache.exists() else {}
    timing = []
    for f in folders:
        if f.name in feats:
            continue
        series, _ = read_folder(str(f))
        t = time.perf_counter()
        dino = neural.Backbone.shared().features(series.images)
        timing.append(round(time.perf_counter() - t, 2))
        feats[f.name] = {"x": neural.fuse(dino, series.images, series.instance_numbers),
                         "nums": series.instance_numbers}
        print(f"features {f.name}: {len(series.images)} images, DINOv2-L {timing[-1]} s", flush=True)
        torch.save(feats, cache)

    names = [f.name for f in folders]
    X = [feats[n]["x"] for n in names]
    nums = [feats[n]["nums"] for n in names]
    gti = [nums[i].index(gt[n]) for i, n in enumerate(names)]

    torch.set_num_threads(1)  # the tiny BiLSTM trains faster single-threaded (measured)
    held: dict[str, dict[int, float]] = {}
    t0 = time.perf_counter()
    for i, n in enumerate(names):
        tr = [j for j in range(len(names)) if j != i]
        acc = {k: 0.0 for k in nums[i]}
        for s in range(args.seeds):
            m = neural.train([X[j] for j in tr], [gti[j] for j in tr], seed=42 + s)
            for k, v in neural.scores(m, X[i], nums[i]).items():
                acc[k] += v / args.seeds
        held[n] = {k: round(v, 5) for k, v in acc.items()}
        pred = max(held[n], key=held[n].get)
        print(f"P{i + 1:02d} gt={gt[n]:>2} neural={pred:>2} {'exact' if pred == gt[n] else ('±1' if abs(pred - gt[n]) <= 1 else 'miss')}",
              flush=True)

    cases = []
    for i, n in enumerate(names):
        pred = max(held[n], key=held[n].get)
        top3 = sorted(held[n], key=held[n].get, reverse=True)[:3]
        cases.append({"case": f"P{i + 1:02d}", "gt": gt[n], "pred": pred, "top3": top3,
                      "confidence": round(held[n][pred], 3)})
    N = len(cases)
    t1 = sum(c["pred"] == c["gt"] for c in cases)
    pm1 = sum(abs(c["pred"] - c["gt"]) <= 1 for c in cases)
    top3 = sum(c["gt"] in c["top3"] for c in cases)
    summary = {
        "method": "Exp 17 DINOv2-L + physics + BiLSTM (ListNet), leave-one-patient-out, product reader",
        "n": N, "seeds_averaged": args.seeds, "train": neural.TRAIN,
        "top1": t1, "top1_ci95": wilson(t1, N), "pm1": pm1, "pm1_ci95": wilson(pm1, N), "top3": top3,
        "mae_hz": round(sum(abs(c["pred"] - c["gt"]) * 25 for c in cases) / N, 1),
        "const8": {"top1": sum(c["gt"] == 8 for c in cases), "pm1": sum(abs(c["gt"] - 8) <= 1 for c in cases)},
        "dinov2_cpu_s_per_series": round(sum(timing) / len(timing), 1) if timing else None,
        "loocv_train_s": round(time.perf_counter() - t0, 1),
        "machine": platform.processor() or platform.machine(),
        "cases": cases,
    }
    (RES / "neural_vit_bilstm_loocv.json").write_text(json.dumps(summary, indent=1))
    (RES / "neural_loocv_scores.local.json").write_text(json.dumps(held, indent=1))
    print(json.dumps({k: v for k, v in summary.items() if k != "cases"}, indent=1))

    if args.save_final:
        m = neural.train(X, gti, seed=42)
        Path(args.save_final).parent.mkdir(parents=True, exist_ok=True)
        torch.save(m.state_dict(), args.save_final)
        print("saved final model (trained on all patients) to", args.save_final)


if __name__ == "__main__":
    main()
