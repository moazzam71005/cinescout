# CineScout MVP — what's left for you

Built on 2026-12-09 from `CINESCOUT_MVP_PLAN.md` (research repo `E:\CINE-Test1`). Everything below needs
a person, an account, or a decision; nothing here blocks running the app locally.

## 1. Accounts, repo and secrets (you)
- [ ] **Create the GitHub repo** (e.g. `cinescout`, private) and push:
      `git remote add origin <url> && git push -u origin main`. The local repo is committed on `main`.
- [ ] **Upload the U-Net weights to a private Hugging Face model repo** (e.g. `<you>/cinescout-unet`):
      file `Unet_LVSA_best.pkl` (107 MB, copy in `core/weights/`, git-ignored). Then the Space build pulls it.
- [ ] **Create the HF Space** (Docker SDK, CPU basic) — this is the D6 hosting spike. Space settings:
  - secret `HF_TOKEN` (read access to the weights repo; write access to the feedback dataset)
  - variable `WEIGHTS_REPO` = `<you>/cinescout-unet`
  - secret `DEMO_ACCESS_CODE` = a code you share with the doctor
  - optional: variable `FEEDBACK_REPO` = a **private** HF dataset repo for feedback (D17)
  - optional, only after the eval gate below: `LLM_REPORT_ENABLED=true`, secret `LLM_API_KEY`, variables `LLM_BASE_URL`, `LLM_MODEL`
- [ ] **Deploy**: push the repo to the Space (or run the `deploy-space` GitHub workflow with secret `HF_TOKEN` and
      variable `HF_SPACE`). Then open `/api/health` and time one analysis. If it's too slow or refused,
      use the fallback in the plan (SEECS VM or paid HF CPU) — same Docker image.
- [ ] **Docker was not available on the build laptop**, so the image has only been written, not built.
      The CI `docker` job and the Space build are the first real builds; check their logs.

## 2. People (you, with doctor / supervisor)
- [ ] **C1 sign convention (week-1 must-do, D15).** Ask the doctor: on the scanner, is image 8 entered as +25 Hz or −25 Hz?
      Then set `protocol.sign_convention` in `core/cinescout_core/config/selector_v0_1.yaml` to `scanner`
      (image-number Hz is what you type) or `inverted` (type −1 × that; the GT sheet's "Manual frequency" column
      suggests this). Both are implemented and tested. Until then the app shows image numbers first and the "sign unconfirmed" badge.
- [ ] **Ethics / supervisor sign-off for the host (D14)** before any real patient series is uploaded to a hosted copy.
- [ ] **Unseen test series**: ask the doctor for 1–3 anonymised series not in the 25 (for the defense demo, and an honest held-out check).
- [ ] **Expert GT sheet** (`ground_truth_templates/`) still with the doctor — needed for explanation evaluation and the TODO "other scanner adjustments".

## 3. Decisions waiting on data (not blocking the MVP)
- [ ] **LLM report flag (D20).** Off by default. To measure the gate: set `LLM_API_KEY` (+ optional `LLM_BASE_URL`,
      `LLM_MODEL`; default Groq `llama-3.3-70b-versatile`) and run `python evals/run_eval.py --data ... --gt ... --llm
      --out evals/results/llm_gate.json`. Enable `LLM_REPORT_ENABLED=true` for the demo only if ≥ 80 % of cases come back
      with `source: "llm"` (= passed the verifier). Otherwise the verified template report stays.
- [ ] **Better selector** (TODOS.md, research): replace `argmax_homogeneity` only if a nested-LOOCV method beats it
      out-of-sample; release it as a new `core-v0.2` tag (D19) and re-run the eval.
- [ ] **Team owners (D16)**: core · API/ops · web — write names into README "Owners".
- [ ] **License**: none added (it's your FYP; pick one or keep private).

## 4. Known limitations (say these at the defense)
- Selector v0.1 = highest myocardial homogeneity, no learned parameters: **12/25 Top-1 (48 %), 20/25 within ±1 (80 %)**
  on the development set; constant "image 8" gets 28 % / 84 %. Within-±1 is not better than the constant guess — say so.
- Abstained on 2/25 (both would have been wrong). The acceptable window contains the GT in 15/25 cases.
- The band-null map is evidence only; the selector doesn't use it.
- All 25 cases are development cases; there is no unseen test set yet.
- Results are lost if the Space restarts (in-memory jobs by design); feedback persists only if `FEEDBACK_REPO` is set.
