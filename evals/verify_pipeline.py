"""Verification of the pipeline on the development cases (local only, never in CI, no LLM calls).

Checks, per case: identifying DICOM attributes are gone, homogeneity and banded fraction match an independent
recomputation, and every report sentence passes the verifier. Then false versions of each sentence are made and
counted as caught or missed. Every fifth case is also repeated, shuffled and renamed, and doubled in brightness.

    python evals/verify_pipeline.py --data <1st_cohort_SAX dir>

Writes evals/results/verification_pipeline.json with pseudonymous case codes only.
"""
import argparse
import io
import json
import os
import random
import re
import statistics
import time
from pathlib import Path

os.environ.pop("NEURAL_VOTER", None)
os.environ.pop("SELECTOR_CONFIG", None)

import numpy as np  # noqa: E402
import pydicom  # noqa: E402

from run_eval import EXCLUDE, files_of as load  # noqa: E402  (also puts core/ on the path)
from cinescout_core import ingest  # noqa: E402
from cinescout_core.explain import Fact  # noqa: E402
from cinescout_core.pipeline import analyse  # noqa: E402
from cinescout_core.segment import Segmenter  # noqa: E402
from cinescout_core.verify import CITE, IMAGE_REF, NUM, check_sentence  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--data", required=True, type=Path)
folders = sorted(p for p in ap.parse_args().data.iterdir() if p.is_dir() and p.name not in EXCLUDE)
seg = Segmenter.shared()
rng = random.Random(0)


def run(files):
    t = time.perf_counter()
    r = analyse(files, segmenter=seg, use_llm=False, use_arbitration=False, neural_scores={})
    return r, time.perf_counter() - t


def key(r):
    return (r.selection.image_no, r.selection.window, [x.homogeneity for x in r.images])


def scaled(files, k):
    out = []
    for n, b in files:
        try:
            ds = pydicom.dcmread(io.BytesIO(b))
            ds.RescaleSlope = float(getattr(ds, "RescaleSlope", 1) or 1) * k
            ds.RescaleIntercept = float(getattr(ds, "RescaleIntercept", 0) or 0) * k
            buf = io.BytesIO()
            ds.save_as(buf)
            out.append((n, buf.getvalue()))
        except Exception:
            out.append((n, b))
    return out


def phi_left(files):
    """Tags that remain after de-identification, and how many existed before."""
    before = after = private = 0
    for _, b in files:
        try:
            ds = pydicom.dcmread(io.BytesIO(b))
        except Exception:
            continue
        before += sum(k in ds for k in ingest.PHI_KEYWORDS)
        ingest.deidentify(ds)
        after += sum(k in ds for k in ingest.PHI_KEYWORDS)
        private += sum(e.tag.is_private for e in ds)
    return before, after, private


def mutate(sentence, images):
    """False versions of one true sentence: a changed measurement, an absent image, a missing citation, an invented fact."""
    cites = CITE.findall(sentence)
    body = CITE.sub("", sentence)
    tail = " ".join(f"[{c}]" for c in cites)
    out = {}
    plain = IMAGE_REF.sub(lambda m: " " * len(m.group(0)), body)
    nums = [m for m in NUM.finditer(plain) if "." in m.group(0)]
    if nums:
        m = rng.choice(nums)
        v = float(m.group(0).replace("−", "-"))
        nd = len(m.group(0).split(".")[1])
        new = f"{v + (0.137 if nd >= 3 else 7.3):.{nd}f}"
        out["wrong_number"] = body[:m.start()] + new + body[m.end():] + tail
    im = re.search(r"\b[Ii]mage (\d+)", body)
    if im:
        out["absent_image"] = body[:im.start(1)] + "27" + body[im.end(1):] + tail
        others = [i for i in images if i != int(im.group(1))]
        out["wrong_image"] = body[:im.start(1)] + str(rng.choice(others)) + body[im.end(1):] + tail
    out["no_citation"] = body
    out["unknown_fact"] = body + "[F99]"
    out["forbidden_topic"] = body.rstrip(" .") + ", which rules out disease " + tail
    return out


rows, mut, meta = [], {}, []
for k, d in enumerate(folders, 1):
    files = load(d)
    r, dt = run(files)
    before, after, private = phi_left(files)
    # independent re-computation of homogeneity and banded fraction
    series, _ = ingest.read_series(files)
    mask = seg.consensus(series.images)
    err = 0.0
    for im, row in zip(series.images, r.images):
        px = im[mask == 2].astype(float)
        err = max(err, abs((1 - np.sqrt(((px - px.mean()) ** 2).mean()) / px.mean()) - row.homogeneity),
                  abs(np.count_nonzero(px < 0.6 * px.mean()) / px.size - row.banded_fraction))
    facts = {f.id: Fact(**f.model_dump()) for f in r.facts}
    imgs = {x.image_no for x in r.images}
    sents = [s for sec in r.report.sections for s in sec.sentences]
    ok = sum(check_sentence(s, facts, imgs, r.protocol.sign_confirmed) is None for s in sents)
    for s in sents:
        for kind, bad in mutate(s, sorted(imgs)).items():
            caught = check_sentence(bad, facts, imgs, r.protocol.sign_confirmed) is not None
            a, b = mut.get(kind, (0, 0)); mut[kind] = (a + caught, b + 1)
    row = dict(case=f"P{k:02d}", seconds=round(dt, 2), timings=r.timings_s, pick=r.selection.image_no, sentences=len(sents), verified=ok,
               phi_before=before, phi_after=after, private_after=private, metric_error=err, dice=r.segmentation.dice,
               myo_pixels=r.segmentation.myo_pixels, n=r.n_images, issues=[i.code for i in r.issues])
    if k % 5 == 1:   # metamorphic checks on five cases
        sh = [(f"x{rng.random():.6f}.dcm", b) for _, b in files]; rng.shuffle(sh)
        row["repeat_same"] = key(run(files)[0]) == key(r)
        row["shuffled_renamed_same"] = key(run(sh)[0]) == key(r)
        s2 = run(scaled(files, 2.0))[0]
        row["double_brightness_same_pick"] = s2.selection.image_no == r.selection.image_no
    rows.append(row)
    print(row["case"], row["pick"], row["seconds"], ok, len(sents), flush=True)

out = dict(cases=rows, mutation={k: dict(caught=a, total=b) for k, (a, b) in mut.items()},
           latency=dict(median=statistics.median(r["seconds"] for r in rows), max=max(r["seconds"] for r in rows),
                        min=min(r["seconds"] for r in rows)))
Path(__file__).with_name("results").joinpath("verification_pipeline.json").write_text(json.dumps(out, indent=1) + "\n", newline="\n")
print(json.dumps({k: v for k, v in out.items() if k != "cases"}, indent=1))
