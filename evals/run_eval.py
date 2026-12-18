"""Local 25-patient evaluation of the frozen selector (D9, D12, D13, D18).

Runs on a lab machine / laptop with the development data, NEVER in CI.
Committed output uses pseudonymous case codes (P01..P25); the mapping to the
dataset's folder names is written only to a local, git-ignored file.

    python evals/run_eval.py --data E:/CINE-Test1/Dr-Dataset/1st_cohort_SAX \
        --gt "E:/CINE-Test1/1stcohortSAX (1).xlsx" [--seg-golden E:/CINE-Test1] [--profile]

Ground truth: the spreadsheet's "image no" column (= InstanceNumber). Patient-KP is
excluded (different protocol: 50 Hz steps), as in the research repo.
"""
from __future__ import annotations

import argparse
import json
import math
import platform
import statistics
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))

from cinescout_core.arbitrate import llm_model, llm_usage  # noqa: E402
from cinescout_core.ingest import read_folder  # noqa: E402
from cinescout_core.pipeline import analyse  # noqa: E402
from cinescout_core.segment import Segmenter  # noqa: E402
from cinescout_core.select import load_config  # noqa: E402
from cinescout_core.verify import verify_report  # noqa: E402

EXCLUDE = {"Patient-KP"}


def wilson(k: int, n: int, z: float = 1.96) -> list[float]:
    if n == 0:
        return [0.0, 0.0]
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(c - h, 3), round(c + h, 3)]


def load_gt(path: str) -> dict[str, int]:
    import pandas as pd
    df = pd.read_excel(path, header=None)
    hdr = next(i for i in range(len(df)) if "Anonymized ID" in df.iloc[i].astype(str).tolist())
    cols = df.iloc[hdr].astype(str).tolist()
    body = df.iloc[hdr + 1:]
    idc, imc = cols.index("Anonymized ID"), cols.index("image no")
    return {str(r[idc]).strip(): int(r[imc]) for _, r in body.iterrows() if str(r[idc]).startswith("Patient")}


def files_of(folder: Path):
    return [(p.name, p.read_bytes()) for p in sorted(folder.iterdir()) if p.is_file()]


def summarise(cases: list[dict], key: str) -> dict:
    n = len(cases)
    t1 = sum(c[key] == c["gt"] for c in cases)
    pm1 = sum(abs(c[key] - c["gt"]) <= 1 for c in cases)
    err = [abs(c[key] - c["gt"]) * 25 for c in cases]
    sev = sum(e >= 75 for e in err)
    return {"n": n, "top1": t1, "top1_rate": round(t1 / n, 3), "top1_wilson95": wilson(t1, n),
            "pm1": pm1, "pm1_rate": round(pm1 / n, 3), "pm1_wilson95": wilson(pm1, n),
            "mae_hz": round(statistics.mean(err), 1), "severe_misses_ge_3_steps": sev}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--gt", required=True)
    ap.add_argument("--seg-golden", help="research repo root; compare masks with its LVSA adapter (D18)")
    ap.add_argument("--profile", action="store_true", help="time per-image vs batched inference (D18)")
    ap.add_argument("--llm", action="store_true", help="try the LLM writer (needs LLM_API_KEY etc.); D20 gate = verifier pass rate")
    ap.add_argument("--arbitrate", action="store_true",
                    help="v0.2: call the LLM arbitrator on disagreements (needs LLM_API_KEY); off = Stage-A fallback")
    ap.add_argument("--neural-scores", default=None,
                    help="held-out ViT+BiLSTM scores from neural_loocv.py (adds the neural voter, out-of-sample)")
    ap.add_argument("--limit", type=int, default=None, help="only the first N patients: a smoke test, needs --out")
    ap.add_argument("--out", default=None, help="default: evals/results/<selector>.json")
    args = ap.parse_args()
    if args.limit is not None and (args.limit < 1 or args.out is None):
        ap.error("--limit needs a positive number and --out, so that a partial run never replaces a full result")

    gt = load_gt(args.gt)
    neural_held = json.loads(Path(args.neural_scores).read_text()) if args.neural_scores else {}
    folders = sorted(p for p in Path(args.data).iterdir() if p.is_dir() and p.name not in EXCLUDE)[:args.limit]
    seg = Segmenter.shared()
    cfg = load_config()
    cases, mapping, explain_rows = [], {}, []
    golden, prof = [], []
    for k, folder in enumerate(folders, 1):
        code = f"P{k:02d}"
        mapping[code] = folder.name
        t0 = time.perf_counter()
        res = analyse(files_of(folder), segmenter=seg, use_llm=args.llm, use_arbitration=args.arbitrate,
                       # {} (not None) = never fall back to the installed ranker: its weights were trained on
                       # these very patients, so NEURAL_VOTER=on in .env would leak the answers into the result
                       neural_scores={int(k): v for k, v in neural_held.get(folder.name, {}).items()})
        dt = time.perf_counter() - t0
        s = res.selection
        pred = s.image_no
        cases.append({"case": code, "gt": gt[folder.name], "pred": pred, "abstain": s.abstain,
                      "abstain_reason": s.abstain_reason, "window": s.window, "margin": s.margin_to_next,
                      "in_window": gt[folder.name] in s.window, "const8": 8,
                      "seconds": round(dt, 2), "timings": res.timings_s,
                      "issues": [i.code for i in res.issues],
                      "homogeneity": {r.image_no: r.homogeneity for r in res.images},
                      "banded_fraction": {r.image_no: r.banded_fraction for r in res.images}})
        d = res.decision
        if d is not None:
            cases[-1].update({"status": d.status, "route": d.route, "stage_a": d.stage_a_image,
                              "votes": {v.key: v.image_no for v in d.votes if v.enabled},
                              "candidates": d.candidates, "llm_image": d.llm_image,
                              "gt_in_candidates": gt[folder.name] in d.candidates if d.candidates else None,
                              "audit_notes": d.audit_notes, "rationale": d.rationale})
        failed = verify_report([sec.model_dump() for sec in res.report.sections],
                               _facts(res), [r.image_no for r in res.images],
                               res.protocol.sign_confirmed)
        explain_rows.append({"case": code, "source": res.report.source, "verifier_passed": not failed,
                             "llm_error": res.report.llm_error,
                             "n_sentences": sum(len(x.sentences) for x in res.report.sections)})
        print(f"{code} gt={gt[folder.name]:>2} pred={pred} win={s.window} abstain={s.abstain} {dt:.1f}s", flush=True)

        if args.seg_golden or args.profile:
            series, _ = read_folder(str(folder))
            if args.profile:
                t = time.perf_counter(); m1 = seg.consensus(series.images); a = time.perf_counter() - t
                t = time.perf_counter(); m2 = seg.consensus(series.images, batched=True); b = time.perf_counter() - t
                prof.append({"case": code, "per_image_s": round(a, 2), "batched_s": round(b, 2),
                             "dice_batched_vs_per_image": dice(m1, m2)})
            if args.seg_golden:
                ref = research_mask(args.seg_golden, series.images)
                golden.append({"case": code, "dice_myo_vs_research": dice(seg.consensus(series.images), ref)})

    scored = cases
    if args.out is None:
        args.out = str(ROOT / "evals" / "results" / f"selector_v{cfg['version'].rsplit('.', 1)[0].replace('.', '_')}"
                       f"{'_neural' if neural_held else ''}{'_arbitrated' if args.arbitrate else ''}.json")
    arb = [c for c in cases if c.get("status") in ("divergent", "borderline")]
    out = {
        "selector": f"{cfg['method']}-v{cfg['version']}", "config_hash": cfg["hash"],
        "note": "Parameter-free selector with a-priori constants: these 25-case numbers are honest "
                "(nothing was tuned on them). Cases are development cases.",
        "machine": platform.processor() or platform.machine(),
        "selector_all": summarise(scored, "pred"),
        "baseline_constant_image8": summarise(scored, "const8"),
        "gt_in_window": sum(c["in_window"] for c in cases),
        "window_mean_size": round(statistics.mean(len(c["window"]) for c in cases), 2),
        "abstained": sum(c["abstain"] for c in cases),
        "accuracy_vs_coverage": coverage_curve(cases),
        "latency_s": {"median": round(statistics.median(c["seconds"] for c in cases), 1),
                      "max": round(max(c["seconds"] for c in cases), 1)},
        "explanations": {"template_verifier_pass_rate":
                         round(sum(r["verifier_passed"] for r in explain_rows) / len(explain_rows), 3),
                         "rows": explain_rows},
        "cases": cases,
    }
    if any("status" in c for c in cases):
        llm = [c for c in arb if c["route"] == "llm"]
        def err(c, k):
            return abs((c[k] if c[k] is not None else 99) - c["gt"])
        out["arbitration_v0_2"] = {
            "status_counts": {s: sum(c["status"] == s for c in cases)
                              for s in ("consensus", "plateau", "borderline", "divergent", "single", "none")},
            "routed_to_arbitration": len(arb),
            "gt_in_candidates": sum(bool(c["gt_in_candidates"]) for c in arb),
            "stage_a_top1_on_routed": sum(c["stage_a"] == c["gt"] for c in arb),
            "llm_accepted": len(llm),
            "llm_rejected_or_error": sum(c["route"] in ("llm_rejected", "llm_error") for c in arb),
            "improved": sum(err(c, "pred") < err(c, "stage_a") for c in llm),
            "worse": sum(err(c, "pred") > err(c, "stage_a") for c in llm),
            "same": sum(err(c, "pred") == err(c, "stage_a") for c in llm),
            "stage_a_all": summarise([{**c, "sa": c["stage_a"] or 0} for c in cases], "sa"),
        }
    used = llm_usage()
    if used["requests"]:
        out["llm_usage"] = {"model": llm_model(), **used,
                            "per_case": {k: round(v / len(cases), 1) for k, v in used.items()}}
    if prof:
        out["profile_d18"] = {"rows": prof,
                              "mean_per_image_s": round(statistics.mean(r["per_image_s"] for r in prof), 2),
                              "mean_batched_s": round(statistics.mean(r["batched_s"] for r in prof), 2),
                              "min_dice": min(r["dice_batched_vs_per_image"] for r in prof)}
    if golden:
        out["seg_golden_d18"] = {"rows": golden, "min_dice_myo": min(g["dice_myo_vs_research"] for g in golden)}
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(out, indent=1))
    local = Path(args.out).with_name("case_mapping.local.json")
    local.write_text(json.dumps(mapping, indent=1))
    print(json.dumps({k: out[k] for k in ("selector_all", "baseline_constant_image8", "gt_in_window",
                                          "abstained", "latency_s", "arbitration_v0_2", "llm_usage") if k in out}, indent=1))
    if prof:
        print("profile", {k: v for k, v in out["profile_d18"].items() if k != "rows"})
    if golden:
        print("golden min dice", out["seg_golden_d18"]["min_dice_myo"])


def _facts(res):
    from cinescout_core.explain import Fact
    return [Fact(**f.model_dump()) for f in res.facts]


def dice(a: np.ndarray, b: np.ndarray, label: int = 2) -> float:
    x, y = a == label, b == label
    s = x.sum() + y.sum()
    return 1.0 if s == 0 else round(float(2 * (x & y).sum() / s), 5)


def coverage_curve(cases: list[dict]) -> list[dict]:
    """Accuracy when we only answer the cases with the largest score margin (D12)."""
    ranked = sorted([c for c in cases if c["margin"] is not None], key=lambda c: -c["margin"])
    rows = []
    for k in range(5, len(ranked) + 1, 5):
        sub = ranked[:k]
        rows.append({"coverage": round(k / len(cases), 2),
                     "top1": round(sum(c["pred"] == c["gt"] for c in sub) / k, 3),
                     "pm1": round(sum(abs(c["pred"] - c["gt"]) <= 1 for c in sub) / k, 3)})
    return rows


_research = None


def research_mask(repo: str, images):
    global _research
    if _research is None:
        sys.path.insert(0, str(Path(repo) / "freqscout_agent" / "tools"))
        from seg_advchain.adapter import LVSASegAdapter  # type: ignore
        _research = LVSASegAdapter(str(Path(repo) / "Unet_LVSA_best.pkl"))
    return _research.segment_consensus(images)


if __name__ == "__main__":
    main()
