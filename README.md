---
title: CineScout
emoji: 🫀
colorFrom: gray
colorTo: blue
sdk: docker
app_port: 7860
pinned: false
---

# CineScout

Upload a bSSFP **frequency-scout** series (SAX, 3 T, one image per frequency offset) and CineScout recommends the image with the
least banding over the heart, shows the acceptable window, and explains why — every sentence of the explanation
is checked against the measurements before it is shown.

**Research prototype. Not for clinical decisions.** Final-year project (NUST SEECS). Research code and experiments
live in a separate repository; this repo is the product only.

New here? Start with **[docs/PROJECT_CONTEXT.md](docs/PROJECT_CONTEXT.md)**: the problem, data, research history,
decisions, results and open questions.

## How it works

```
browser ──POST /api/analyses──► queue (≤3 waiting) ──► worker (one at a time, CPU)
   ▲                                                 read + de-identify (DICOM PS3.15 basic profile)
   │ poll GET /api/analyses/{id} every 1 s           validate (series, order by InstanceNumber, protocol)
   │ {stage, issues, result}                         LVSA U-Net consensus mask (all images, majority vote)
   └──────────────────────────────────────────────── measure: homogeneity, banded fraction, band-null map
                                                     select Stage A → pick, window, abstain
                                                     tools vote → agree: keep it · disagree: LLM picks, audited
                                                     FactSheet → LLM writes the reasoning → every sentence checked
                                                     render PNGs → done (kept ≤30 min, ≤50 results)
```

![Layers: browser, FastAPI service and analysis core](docs/figures/architecture.png)

| Path | What |
|---|---|
| `core/cinescout_core/` | the pipeline package — `analyse(files)` in `pipeline.py` is the only public entry |
| `core/cinescout_core/config/selector_v0_2.yaml` | current selector: constants, protocol, sign convention, voting tools (`selector_v0_1.yaml` = Stage A alone) |
| `api/cinescout_api/` | FastAPI: async jobs, feedback, health, access code, serves the web app |
| `web/` | React + Vite + TypeScript UI (types generated from `api/openapi.json`) |
| `evals/run_eval.py` | local 25-patient evaluation (never in CI); results in `evals/results/` |
| `HANDOFF.md` | what still needs a person (accounts, doctor questions, deploy) |

### Selector v0.2 (current)

Stage A (below) proposes an image. Two measurement tools then vote: homogeneity and a banding detector. If they name
the same or neighbouring images, Stage A stands and no LLM is called. If they disagree, or the pick has borderline
banding, an LLM sees the numbers only (no images, no patient data) and picks among images with ≤ 8 % banding. Its
choice and reasons are audited; on any failure, or without an API key, Stage A stands.

![Decision flow of selector v0.2](docs/figures/decision.png)

**Development-set result (25 patients, `evals/results/selector_v0_2_arbitrated.json`):** exact 12/25 (48 %), within
±1 image 21/25 (84 %), MAE 20 Hz; 7 cases went to the LLM. Always choosing image 8 gives 7/25, 21/25 and 25 Hz, so
v0.2 equals that guess within ±1 and is better on exact picks and average error. Two more voters were tried and are
not used by default, a ViT + BiLSTM ranker and a band-null map: see
[docs/PROJECT_CONTEXT.md](docs/PROJECT_CONTEXT.md), section 7.

### Stage A = selector v0.1 (frozen, parameter-free)

Pick = the image with the highest myocardial homogeneity (1 − coefficient of variation inside the consensus
myocardium). Window = contiguous neighbours within 5 % of the best. Abstain if no myocardium, if two separate
regions score within 2 %, if every image is poor, or if the protocol differs in more than one way. All constants
were fixed before evaluation and are not tuned on the development set.

**Development-set result (25 patients, local run, `evals/results/selector_v0_1.json`):**

| | Top-1 | within ±1 image | MAE |
|---|---|---|---|
| CineScout v0.1 | 12/25 = 48 % (95 % CI 30–67 %) | 20/25 = 80 % (61–91 %) | 26 Hz |
| Constant "image 8" baseline | 7/25 = 28 % (14–48 %) | 21/25 = 84 % (65–94 %) | 25 Hz |

Abstained on 2/25 cases (both would have been misses); the acceptable window contains the expert's image in 15/25.
Within ±1 does **not** beat the constant guess; Top-1 is better but the confidence intervals overlap. Answering only
the cases with the largest score margin does not raise accuracy (accuracy-vs-coverage curve in the results file), so
the margin is not yet a useful confidence signal. These are development cases, not an unseen test set.

Other local measurements (12-thread laptop CPU): median analysis 7–11 s end to end; batched U-Net inference was
*slower* than per-image (12.5 s vs 10.6 s), so per-image inference is kept (D18); consensus masks match the
research implementation exactly (myocardium Dice 1.0 on all 25).

### Scanner advice (beta)

When no offset is good enough, the result also says what to try on the scanner, in order, with the source of each step.
It uses fixed rules on the measurements, runs after the image is chosen and never changes it. The limits and the order
are not clinically confirmed yet. Details: [docs/PROJECT_CONTEXT.md](docs/PROJECT_CONTEXT.md), section 9.

### Safety properties
- A scout can have any number of offsets (5 images or more). The DICOM files do not record the offsets, so if the count
  differs from the configured sweep (`protocol` and `fingerprint.n_images` in the selector config, 13 images by
  default) the Hz values are marked unconfirmed and the result goes by image number. Accuracy has only been measured
  on 13-image scouts.
- Images are ordered by `InstanceNumber`, never filename (a missing image leaves a gap instead of shifting all labels).
- PHI is removed in memory, nested sequences included, before any stage reads the data; uploads live in a per-job temp dir deleted after the job.
- Offsets are shown as scanner values, following the expert's sheet (image 1 = +150 Hz, then 25 Hz steps down); the image
  number is always shown too. If `sign_convention` is set back to `UNCONFIRMED`, the UI says so and the verifier
  rejects any sentence telling the user to enter a Hz value.
- The LLM writes the reasoning only after the image is chosen, so its text cannot change the pick. Each sentence is checked
  against the measurements; sentences that fail are dropped, and the template fills any part left empty.

### Upload checks
Every message names the problem and what to do about it.

| Upload | Result |
|---|---|
| No DICOM images, fewer than 5 images, more than one series, not MR | refused |
| A .zip that is damaged, has a password or unpacks to more than 200 MB | refused |
| Image numbers that are absent, unreadable, repeated or do not start near 1 | refused, because the offset is read from them |
| Images that are blank, damaged, multi-frame, inverted, of different sizes, or with unreadable brightness scaling | refused |
| The same picture under two image numbers | analysed, with a warning: an offset may not have been acquired |
| Missing images, extra files, another field strength or protocol, another number of images | analysed, with a warning |
| Heart muscle not found, or a protocol that differs in two or more ways | analysed, but no image is recommended |

## Run locally

**Windows, one command** (first run creates the environment and builds the web app):

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run-local.ps1      # then open http://127.0.0.1:8000, code: demo
```

Manual steps (any OS). Requirements: Python 3.11+, Node 20+, the U-Net weights file `Unet_LVSA_best.pkl` (not in git).

```bash
python -m venv .venv && .venv/Scripts/activate        # Windows; use bin/activate elsewhere
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -e core -e api pytest
cp /path/to/Unet_LVSA_best.pkl core/weights/          # or set CINESCOUT_WEIGHTS=/path/to/file

cd web && npm install && npm run build && cd ..
DEMO_ACCESS_CODE=demo uvicorn cinescout_api.app:app --app-dir api --port 8000
# open http://127.0.0.1:8000  (or: cd web && npm run dev → http://localhost:5173, proxies /api)
```

## Test

```bash
cd core && pytest -q        # synthetic phantom DICOM; no patient data
cd api && pytest -q
cd web && npm run lint && npm test && npm run e2e     # lint, unit tests + Playwright flows against a recorded synthetic fixture
python evals/run_eval.py --data <1st_cohort_SAX dir> --gt <GT xlsx> [--seg-golden <research repo>] [--profile] [--llm]
python evals/run_eval.py --data <dir> --gt <xlsx> --limit 2 --out <file>    # smoke test on the first 2 patients
python evals/verify_pipeline.py --data <1st_cohort_SAX dir>   # de-identification, metrics, report checks
python evals/make_demo_scan.py --series <one series dir>      # landing-page demo data; rerun if the selector changes
python evals/system_test.py --data <1st_cohort_SAX dir>       # real server, real requests; build the web app first
                                                              # add --record to replace the recorded result
```

After changing API models: `python api/export_openapi.py && cd web && npm run gen:api`.

## Configuration (environment)

| Variable | Default | Purpose |
|---|---|---|
| `DEMO_ACCESS_CODE` | unset = open | shared code required on every `/api/*` call except health |
| `CINESCOUT_WEIGHTS` | `core/weights/Unet_LVSA_best.pkl` | U-Net checkpoint |
| `WEIGHTS_REPO` (build arg / Space variable) | — | private HF model repo the Docker build downloads the weights from |
| `HF_TOKEN` | — | HF token (weights download, feedback upload) |
| `FEEDBACK_REPO` | — | private HF **dataset** repo for feedback records; local JSONL buffer otherwise |
| `LLM_REPORT_ENABLED` | `true` | let the LLM write the reasoning (needs `LLM_API_KEY`; the template is used on any failure) |
| `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL` | Groq defaults | OpenAI-compatible endpoint |
| `LLM_ARBITRATION_ENABLED` | `true` | let the LLM decide when the tools disagree (needs `LLM_API_KEY`) |
| `LLM_MAX_RETRY_WAIT_S` | 10 | longest wait on a rate limit before Stage A stands |
| `LLM_MAX_TOKENS` | 480 | longest LLM answer; keeps each request under the provider's output-tokens-per-minute limit |
| `SELECTOR_CONFIG` | `selector_v0_2.yaml` | selector file in `core/cinescout_core/config/` |
| `NEURAL_VOTER`, `NEURAL_WEIGHTS` | off, `core/weights/vit_bilstm.pt` | whether the "Neural ranker" switch in the workspace starts on. The ViT + BiLSTM third voter needs `pip install transformers` and adds ~20–35 s per analysis |
| `QUEUE_MAX_WAITING`, `MAX_RESULTS`, `RESULT_TTL_S` | 3, 50, 1800 | job queue bounds |
| `MAX_UPLOAD_MB`, `MAX_UPLOAD_FILES` | 60, 40 | upload limits |

## Running it for more users

- **LLM use.** The server logs the tokens of every LLM request, and `run_eval.py` writes the total to `llm_usage`. In a
  2-patient check an analysis used 1.5 requests, about 2,200 input and 400 output tokens. Multiply by your provider's
  current prices for the cost. Without an LLM, Stage A and the template report still work.
- **Another provider or an on-site model.** Set `LLM_BASE_URL`, `LLM_MODEL` and `LLM_API_KEY` to any OpenAI-compatible
  server that supports JSON replies. Run `run_eval.py --arbitrate --llm` again first: accuracy was measured with the default model.
- **More analyses at once.** Jobs and results live in the memory of one process, so keep `--workers 1`. The log line
  `analysis done: waited … s, ran … s` shows when the queue becomes the bottleneck. Beyond that, run one instance per
  site, or move the job store to a shared queue (not built yet).

## Owners
core: _tbd_ · API/ops: _tbd_ · web: _tbd_
