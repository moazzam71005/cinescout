# CineScout — Project Context

*Read this first if you're new to the project. Last updated 2026-12-09.*

This document explains what CineScout is, why it exists, where the data and research come from, what has been
decided and why, and what is still open. For how to run the code see the [README](../README.md). For tasks still
waiting on a person see [HANDOFF.md](../HANDOFF.md).

---

## 1. In one paragraph

Cardiac cine MRI at 3 T uses a bSSFP sequence, which is very sensitive to magnetic-field inhomogeneity. Where the
field is off, dark **banding artefacts** appear, and if a band crosses the heart the cine is hard to read. Before the
cine, the radiographer runs a **frequency scout**: the same short-axis slice acquired at a set of centre-frequency
offsets (13 in our dataset: −150 to +150 Hz in 25 Hz steps). They look at all the images and pick the offset where the heart is free of bands.
Today this is done by eye and takes up to ~5 minutes per patient. **CineScout automates the choice** and shows the
recommended image, the acceptable range and a short explanation whose every sentence is checked against
measurements. When it isn't confident, it says "review manually".

## 2. Who and what

| | |
|---|---|
| Project | Final-year project, NUST SEECS. Full title: *CineScout: Agentic Reasoning for Enhanced Automatic Frequency Offset Selection in bSSFP CINE MRI at 3.0T* (formerly "FreqScout") |
| Team | Muhammad Moazzam Imran · Mohammad Taimoor Asad · Muhammad Hassan Jawad |
| Advisor / Co-advisor | Dr. Momina Moetesum / Dr. Faisal Shafait |
| Clinical partner | A cardiac imaging doctor who provided the data and ground truth, and reviews the explanations |
| Two outputs | (1) a research paper with honest numbers; (2) this tool — a web app a doctor can test on unseen patients |

**Two repositories:**

| Repo | Role |
|---|---|
| `CINE-Test1` (research, local path `E:\CINE-Test1`) | Experiments 1–18, notebooks, the honesty audit (`AUDIT_AND_PLAN.md`), the MVP plan (`CINESCOUT_MVP_PLAN.md`), the design spec (`CINESCOUT_DESIGN.md`), the expert ground-truth template |
| `cinescout` (this repo, `E:\cinescout`) | The product only: frozen pipeline, API, web app, tests, Dockerfile, local evaluation |

The product imports no research code. The needed pieces (U-Net model definition, metric definitions) were copied
in once, cleaned up and tested.

## 3. Background you need

- **bSSFP banding.** bSSFP signal drops to near zero at specific off-resonance frequencies. Shifting the scanner's
  centre frequency moves where those dark bands fall. The goal is to move them away from the heart.
- **Frequency scout.** One slice, a set of single-frame images (13 in our dataset), each acquired at a different frequency offset. The DICOM
  files do **not** record which offset each image used (all share the same `ImagingFrequency`). The offset comes
  from the image's position in the sweep: image *n* ↔ −150 + (n−1)·25 Hz.
- **What "best" means.** The doctor picks the image where the myocardium (heart muscle) is uniformly bright with no
  dark band. Usually neighbouring offsets are also acceptable.

## 4. Data and ground truth

- **Cohort:** 26 patients, SAX frequency scouts, 3 T Siemens (`*tfi2d1` bSSFP sequence, flip angle 49–50°).
  **Patient-KP is excluded** because it used a different protocol (7 offsets, 50 Hz steps). That leaves **n = 25**.
- **Location:** `E:\CINE-Test1\Dr-Dataset\1st_cohort_SAX\Patient-*\img00NN-*.dcm`. It is anonymised by the doctor
  but still patient data. **Never commit it, never put it in CI, never upload it to a third-party service
  without approval** (plan decisions D13/D14).
- **Ground truth:** `E:\CINE-Test1\1stcohortSAX (1).xlsx`. The column `image no` is the expert's chosen image
  (= DICOM InstanceNumber). The GT is concentrated: 21/25 patients chose image 7, 8 or 9.
- **Two data traps found in the audit (both handled in this repo):**
  - **C1 — sign convention.** The spreadsheet's "Manual frequency (Hz)" is exactly −1 × the Hz derived from the
    image number, for every row, and that column is the value entered on the scanner. So the config is set to
    `inverted` (image 1 = +150 Hz on the scanner). The app shows the image number and the scanner value, and the
    report says which value to set. (Were it set back to `UNCONFIRMED`, the verifier would again block Hz instructions.)
  - **C2 — Patient-BVE missing image.** `img0001` is absent. The research loaders used file position, so every BVE
    image was mislabelled by one. CineScout orders strictly by `InstanceNumber` and shows the gap.

## 5. Research history (short, honest)

Experiments 1–18 in the research repo tried CNNs, DINOv2 features, BiLSTMs, hand-tuned rules, vision-language
models and LLM "agents". The **honesty audit (2026-11-12)** re-computed everything on n = 25 and found:

- Several headline numbers (48–52 % Top-1) came from rules tuned on the same 25 patients, so they were in-sample.
- **Always guessing image 8** already gets 28 % Top-1 and **84 % within ±1**, because the GT is concentrated. A
  "Top-3 / ±1" metric alone can't show progress.
- The best honest, untuned methods were ~44 % Top-1 / ~80 % ±1 (argmax homogeneity; EfficientNet under LOOCV).
- Earlier LLM reports contained false claims, e.g. "the only frame below 0.08" when another frame was lower (INA),
  and "temporal instability" for a metric that varies across *frequency*, not time (MS). This is why CineScout
  verifies every sentence.

## 6. What CineScout does (selector v0.2, agentic)

1. **Ingest:** read the uploaded files (folder or .zip), skip non-DICOM junk, remove PHI in memory (DICOM PS3.15
   basic profile + private tags), require one MR series, order by InstanceNumber, and flag missing images or
   protocol differences.
2. **Segment:** LVSA U-Net (4 classes; label 2 = myocardium) on each image, then a per-pixel majority vote across
   all images gives one consensus heart outline. Bands corrupt single images but rarely the vote.
3. **Measure, per image:** *homogeneity* = 1 − coefficient of variation of myocardial signal; *banded fraction* =
   share of myocardial pixels below 60 % of the mean; *band depth*; and the *band-null map* (for each pixel, the
   offset at which it is darkest), which is shown as evidence only.
4. **Select (frozen, parameter-free):** pick the image with the highest homogeneity. The acceptable window is the
   contiguous neighbours within 5 % of the best. **Abstain** if no myocardium is found, if two separate regions score
   within 2 %, if every image is poor (best < 0.50), or if the protocol differs in more than one way. All constants
   were fixed before evaluation.
   This is **Stage A**. Selector v0.2 adds the research Exp 13/18 architecture on top
   (`core/cinescout_core/arbitrate.py`, config `selector_v0_2.yaml`):
   - **Tools vote:** homogeneity (Stage A pick) and the banding detector (least myocardium in a band, ties by
     homogeneity). The Exp 17 ViT + BiLSTM ranker (`neural.py`) is a third voter, **off by default**: switch it on
     per analysis with the "Neural ranker" switch in the workspace (`NEURAL_VOTER=on` makes it start on) once `core/weights/vit_bilstm.pt` exists (made by `evals/neural_loocv.py --save-final`).
     DINOv2-Large adds ~15–50 s per analysis on a laptop CPU and ~1.2 GB of memory.
   - **Consistency check:** consensus / neighbouring images → keep Stage A, no LLM call. Disagreement, a borderline
     banded pick (> 6 %), or Stage A's "two regions tie" abstain → **LLM arbitration**.
   - **LLM arbitrator** (Groq, temperature 0): sees numbers only (votes + per-image homogeneity and banded fraction),
     may choose any image with ≤ 8 % banding, and must give 1–3 sentences citing facts.
   - **Audit:** the choice must be a candidate; every rationale sentence must pass the verifier (failing ones are
     dropped, none left → reject). On any failure, error or missing key, Stage A stands.
   - The result screen draws this path for every case ("How this image was chosen").
   - Dry run without an LLM (25 cases): 18 agree, 7 would be arbitrated; results equal v0.1 (12/25, 20/25).
   - **With the LLM** (Groq `qwen/qwen3.8-27b`, the Exp 13 model; `evals/results/selector_v0_2_arbitrated.json`):
     7 arbitrated, 7 passed the audit; 2 improved, 1 worse, 4 unchanged. Top-1 12/25 (48 %), within ±1 21/25 (84 %),
     MAE 26 → 20 Hz, severe misses (≥ 3 images) 3 → 1, "review manually" 2 → 0. Constant image 8: 28 % / 84 % / 25 Hz.
   - Disclosure: run 1 (`selector_v0_2_arbitrated_run1.json`) rejected 3 arbitrations because the verifier could not
     trace "8 %" and "highest" to facts; the limit and candidate rankings were then added as citable facts (no
     decision rule changed), and a connection retry was added after two timeouts. Same rules otherwise.
   `SELECTOR_CONFIG=selector_v0_1.yaml` restores the frozen v0.1.
5. **Explain:** build a FactSheet of numbered facts (F1, F2, …). The report has six parts: the
   recommendation, three reasoning steps (what each tool found, how the evidence fits together, why not the other
   images), the images ruled out, and the limits. Every sentence cites its facts. The LLM writes the three reasoning
   steps after the image is chosen (`reason.py`), so its text cannot change the pick. A **deterministic verifier**
   checks citations, numbers, image references, comparatives ("only", "lowest") and forbidden topics (diagnosis,
   motion, safety). LLM sentences get further checks on tool votes, comparisons and the banding limit.
   Sentences that fail are dropped; if a whole step is missing the LLM is asked once more, then the template fills it.
   Results on the 25 cases: `evals/results/reasoning_25_cases.json` (recorded before the last changes to the checks).

   ![Checks applied to each report sentence](figures/verifier.png)

6. **Show:** a web page with the answer, a filmstrip of all offsets with banding bars, the
   recommended image next to its alternatives (muscle and banding, all three heart regions, or plain), the report with a check
   mark per sentence that opens its measured facts in plain words, measurement tables, the band-null map, checks,
   versions, doctor feedback and a printable report.
   The web app has three routes: a landing page (`#/`), a sign-in screen for the access code (`#/signin`, checked
   against `GET /api/session`), and the workspace (`#/app`) with an Upload → Analyse → Review stepper.
   The landing page has a slider over one real scout (case P01: CineScout picks image 6, the expert picked 7) and a
   scroll-driven scanner drawing. Their data comes from `evals/make_demo_scan.py`, so rerun it if the selector changes.

## 7. Results so far (development set, n = 25)

| | Top-1 | Within ±1 image | MAE |
|---|---|---|---|
| CineScout v0.1 (argmax homogeneity) | 12/25 = 48 % (95 % CI 30–67) | 20/25 = 80 % (61–91) | 26 Hz |
| Constant "image 8" | 7/25 = 28 % (14–48) | 21/25 = 84 % (65–94) | 25 Hz |

- Abstained on 2/25; both would have been misses. The window contains the expert's image in 15/25.
- Ranking cases by score margin doesn't improve accuracy, so the margin is not yet a useful confidence signal.
- The audit measured argmax homogeneity at 11/25. The product gets 12/25 with the corrected loader (BVE) and the
  consensus mask.
- **These are development cases.** There is no unseen test set yet; asking the doctor for one is a to-do.
- Speed: ~7–11 s per analysis on a 12-thread laptop CPU (U-Net dominates). The masks match the research code
  exactly (Dice 1.0).
- Full numbers: `evals/results/selector_v0_1.json`. Reproduce with `evals/run_eval.py` (local only).

**Phase 2 check: the ViT + BiLSTM voter (Dec 2026).** Exp 17 retrained leave-one-patient-out on the product's
reader (InstanceNumber order, same settings, 1 seed), then added as a third voter to v0.2 with LLM arbitration.
The neural scores are fully held-out; the arbitration rules are the same as before.

| | Top-1 | Within ±1 image | MAE | ≥2 images off | LLM calls |
|---|---|---|---|---|---|
| ViT + BiLSTM alone (LOOCV) | 4/25 | 19/25 | 27 Hz | 6 | – |
| v0.2, 2 tools + LLM | 12/25 | 21/25 | 20 Hz | 4 | 7 |
| v0.2, 3 tools (+ neural) + LLM | 12/25 | 22/25 | 19 Hz | 3 | 15 |

- Alone the network is below the constant-image-8 prior. As a voter it changed 3 final picks (2 better, 1 worse):
  one more case within ±1. With n = 25 that is one case, inside the noise.
- It doubles the LLM calls, because it often disagrees with the two measurement tools.
- The research Exp 18 figure (48 % / 92 % / 15.5 Hz) used in-sample rules and the earlier loader; it is not
  reproduced here.
- Files: `evals/results/neural_vit_bilstm_loocv.json`, `selector_v0_2_neural_arbitrated.json`.

**Band-null voter experiment (Dec 2026): not adopted.** A third voter that names the offset whose heart muscle is
furthest, in Hz, from the offsets at which its pixels go dark (ties: higher homogeneity). The rule was fixed before
any evaluation (`selector_v0_2_nullmap.yaml`); the app keeps two voting tools.

| | Top-1 | Within ±1 image | MAE | ≥2 images off | Sent to LLM |
|---|---|---|---|---|---|
| Homogeneity alone | 12/25 | 20/25 | 26 Hz | 5 | – |
| Banding detector alone | 10/25 | 19/25 | 25 Hz | 6 | – |
| Band-null alone | 10/25 | 21/25 | 22 Hz | 4 | – |
| v0.2, 2 tools + LLM (current) | 12/25 | 21/25 | 20 Hz | 4 | 7 |
| v0.2, 3 tools (+ band-null) + LLM | 12/25 | 19/25 | 24 Hz | 6 | 8 |

- Alone it has the lowest average error of the three tools, though not by more than the noise at n = 25.
- As a voter it changed 2 final picks, both for the worse (P17, P21). It names the same image as homogeneity in 15 of
  25 cases, and in P21 that second vote backed a pick three images off.
- Disclosure: in run 1 (`selector_v0_2_nullmap_arbitrated_run1.json`) 5 of 8 LLM calls hit the provider's rate limit
  and fell back to Stage A (12/25, 19/25, 28 Hz). The table is the rerun with rate-limit waiting and the same rules.
  One call still failed (P07); it had a single candidate, so the pick could not have differed.
- File: `evals/results/selector_v0_2_nullmap_arbitrated.json`.

**Verification (Dec 2026).** Run on the 25 development cases with `evals/verify_pipeline.py` and on a live server with
`evals/system_test.py`. These check that the software does what it should; they do not measure accuracy.

| Check | Result |
|---|---|
| Identifying DICOM attributes after de-identification | 0 left of 12,960 |
| Homogeneity and banded fraction against a recomputation | no difference |
| Template report sentences that pass the verifier (earlier four-part report) | 274/274 |
| Same result when repeated, shuffled and renamed, or twice as bright | 5/5 cases each |
| Live system checks | 15/15 |
| Live analysis time, ten series | median 15.9 s, max 18.7 s (laptop in normal use) |

False versions of the true sentences were also given to the verifier:

| Change | Caught |
|---|---|
| Citation removed, unknown fact, or diagnosis added | 274/274 each |
| Image that does not exist | 151/151 |
| Right value, wrong image | 145/151 (0/151 before the Dec 2026 fix) |
| Wrong number | 122/124 |

- The verifier is therefore strong but not complete: 8 of these false sentences still passed.
- Files: `evals/results/verification_pipeline.json`, `verification_system.json`.

**How to talk about it:** v0.1 is an honest, untuned baseline with a trustworthy explanation and abstain
behaviour. It is *not* yet better than the population prior within ±1. Improving selection accuracy is the open
research question (below).

## 8. Key decisions (from the engineering review of the MVP plan)

| ID | Decision | Why |
|---|---|---|
| D3 | Small core: 8 modules, `analyse()` is the only public entry | Keep the product simple and testable |
| D4 | Async jobs + polling (`POST` → id, `GET` → stage/result) | U-Net takes several seconds to tens of seconds on CPU |
| D6 | Host as one Docker image. Planned on a Hugging Face Space; Docker Spaces now need a paid plan (Dec 2026), so: laptop + tunnel for demos, SEECS VM or student cloud credit for longer | Cheap, one Docker image |
| D7 | The server owns all user-facing text; TS types are generated from OpenAPI | One contract, no drift |
| D8 | Skip junk files; decode compressed DICOM; block unsupported compression with a clear message. Also block blank, incomplete, multi-frame and inverted images, numbering that does not start near 1, and damaged, locked or oversized .zip files | Real-world folders are messy. A blank image has no uneven signal, so it used to score as perfect |
| D9 | Evaluate explanations on all 25 cases (verifier pass rate) | Measure report quality, not assume it |
| D10 | Queue ≤ 3 waiting, ≤ 50 results kept, 30-min expiry | Bounded memory on a small host |
| D11 | v0.1 selector is parameter-free | No in-sample tuning, so the numbers are honest |
| D12 | Window/abstain constants fixed a priori; report accuracy vs coverage | Same reason |
| D13 | CI uses synthetic phantom DICOM only; the patient eval runs locally. One exception: the landing page shows the 13 anonymised images of case P01 (`web/public/demo/`, pixels only, no DICOM) | No DICOM or patient details on GitHub. These images were already public in the team's FreqScout repository |
| D14 | PS3.15 de-identification; ethics/supervisor sign-off before hosting real uploads; upload only pre-anonymised series | Data governance |
| D15 | Image number first while the sign is unconfirmed; the verifier blocks Hz instructions | A wrong-sign Hz could mislead the radiographer |
| D16 | One owner per sub-system; cut list; feature freeze end of week 3 | Schedule risk |
| D17 | Feedback goes to a private HF dataset (local buffer otherwise) | Space disks are wiped on restart |
| D18 | Batch the U-Net only if ≥ 30 % faster — measured *slower*, so per-image | Profile before optimising |
| D19 | The research repo pins a tagged core version for paper numbers | Reproducible results |
| D20 | The LLM writes the reasoning, checked sentence by sentence; the template covers whatever fails (replaces "template is primary") | The choice is explained, and the demo still works without the LLM |
| D21 | Warn on a protocol mismatch, abstain on more than one | Out-of-distribution guard |
| D22 | The same picture under two image numbers is a warning, not a refusal | The other images are still valid, but one offset was probably not acquired; no false alarm on 26 real scouts |

Full reasoning: `CINESCOUT_MVP_PLAN.md` (research repo), section "Decision ledger".

## 9. Open questions and next steps

- **C1 sign**: resolved from the expert sheet (`inverted`). Worth a one-line confirmation with the doctor at the next meeting.
- **Unseen test series** (doctor): 1–3 new anonymised patients for an honest held-out check and the demo.
- **Expert explanation ground truth** (doctor): the template in the research repo's `ground_truth_templates/` asks
  for per-image acceptability, reasons and confidence. It is needed to evaluate explanations against an expert.
- **Better selector** (research): fuse the null map, homogeneity and banded fraction, with all tuning inside nested
  LOOCV, plus conformal windows. Ship it only if it beats v0.1 out-of-sample. The audit showed the methods are
  complementary (an oracle over them gets 22/25).
- **Multi-agent selection** (research repo, Exp 19, `metrics_lab6/multiagent_board/`): a board of LLM agents with a critic
  and a moderator reached 20/25 within one image, below this product (21/25), so it was not adopted.
- **Ranking over six measurements** (same experiment, version 2): no LLM, adds a fitted band frequency, the largest dark
  region and neighbour stability. It reached 23/25, but 21/25 when the measurements are chosen on the other patients, and
  it was designed after these patients were known. It stays frozen until it is tested on new patients.
- **Scanner advice, beta** (doctor's request, `core/cinescout_core/advice.py`): when no offset is good enough, the result
  suggests what to try on the scanner: re-shim on the heart, repeat the scout, then a shorter TR, then a spoiled
  gradient-echo cine. Rules only, no LLM, and it runs after the pick so it cannot change it.
  - It speaks when every image is above the 8 % banding limit or the best homogeneity is below 0.50 (the selector's own
    limits). Between 6 % and 8 % it only says "consider a new shim". It also covers a best image at the end of the scout
    and a series without heart muscle.
  - On the 25 development cases it stays silent on 23 and says "consider" on 2 (P07, P18). None of these scouts is bad
    enough for the full advice, so it is **not shown yet that it recognises a truly bad scout**.
  - Open: the doctor has to confirm the limits and the order of the steps (sheet 5 of the ground-truth template). The shim
    position, the breath-hold, implants and gas cannot be seen in the images, so they are shown as questions.
  - Sources and wording: `config/scanner_advice_v0_1.yaml`. Set `enabled: false` there to switch it off.
- **Deployment:** see HANDOFF.md (hosting choices, secrets, ethics sign-off).

## 10. Related work to cite

- Yoon et al., 2022: heart segmentation + weighting maps on frequency scouts (vendor work, ~92 % agreement with experts).
- Goldfarb & Cao, ISMRM 2018: 3D CNN for frequency selection at 3 T.
- Tang et al., JCMR 2013: automatic frequency calibration from the sweep.
- Rothstein et al., 2013: heart-targeted shimming ≈ manual frequency selection.
- Siemens patent EP 4273568 A1.

## 11. Glossary

| Term | Meaning |
|---|---|
| Offset / image number | Image *n* of the sweep ↔ −150 + (n−1)·25 Hz (image-number convention) |
| Top-1 | The pick equals the expert's image |
| Within ±1 | The pick is the expert's image or a neighbour (±25 Hz); the research docs call this "Top-3" |
| Homogeneity | 1 − std/mean of signal in the myocardium; higher = more even |
| Banded fraction (BFM) | Share of myocardial pixels darker than 60 % of the mean; lower = less banding |
| Band-null map | For every pixel, the offset at which it is darkest |
| Consensus mask | Majority vote of the per-image U-Net segmentations |
| Abstain | CineScout declines to recommend and asks for manual review |
| FactSheet / verifier | Numbered measured facts; deterministic checker that every report sentence is supported by them |
