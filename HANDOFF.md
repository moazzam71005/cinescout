# What you need to do (simple version)

The app is built and works on this laptop. These steps need **you**, because they need your accounts,
your doctor or your supervisor. Do them in this order. Tick them off as you go.

---

## Step 1 — Get a free LLM key · ✅ done (key is in `.env`, verified)

1. Go to **https://console.groq.com**, sign up (free) and click **API Keys → Create API Key**.
2. Copy the key (it starts with `gsk_`).
3. In the folder `E:\cinescout`, create a text file named **`.env`** (no other name) containing one line:
   ```
   LLM_API_KEY=gsk_paste_your_key_here
   ```
   This file is private: git ignores it, so it never goes to GitHub.
4. Start the app as usual (`powershell -ExecutionPolicy Bypass -File scripts\run-local.ps1`).
   It should print **"LLM arbitration: ON"**.
5. Tell me "key is in" — I will run the 25-patient evaluation with the LLM and give you the numbers for the defense.

**Before step 1, ask your supervisor one question:** *"Can we send numbers only (no images, no patient data)
to an external LLM API (Groq)?"* If the answer is no, tell me — the same code can use a local model instead.

## Step 2 — Ask the doctor for new test cases

Ask Dr. Usman for **1–3 anonymised frequency-scout series that are not among the 25**.
They are your only honest proof that the tool works on unseen patients, and your live demo at the defense.

## Step 3 — Get permission before putting it online

Ask your supervisor: *"May we host the tool online and upload anonymised series to it?"*
Until they say yes, only use the app on this laptop.

## Step 4 — Put the code on GitHub · ✅ done

The repository is https://github.com/moazzam71005/cinescout. To send new commits, run `git push origin main` in
`E:\cinescout`.

## Step 5 — Put the app online (after step 3 says yes)

The app needs a server that can run Docker. Hugging Face Docker Spaces now need a paid plan (checked Dec 2026), so
the choices are:

- **For a demo:** run the app on this laptop and share it through a temporary tunnel (for example Cloudflare Tunnel).
  Free, but the laptop must stay on.
- **For a longer trial:** a small cloud server paid with student credit, or a SEECS machine.
- **Paid Hugging Face Space:** the repository is already set up for it; see "Reference" below.

Set `DEMO_ACCESS_CODE` to something other than `demo` before sharing a link.

## Step 6 — Small things

- Before a live demo, switch off "Neural ranker" in the workspace. It adds about 20–35 s per analysis.
- Write the team members' names in `README.md` under "Owners".
- Show the doctor the sign rule we took from the sheet (image 1 = +150 Hz on the scanner) and get a quick "yes".

---

## Already done (no action needed)

- [x] Sign convention: taken from the doctor's sheet — the scanner value is −1 × the image-number Hz.
- [x] Agentic selector v0.2 (the research Exp 13/18 design): tools vote → consistency check →
      LLM arbitration only when they disagree → audit → fallback. Works without a key (falls back to Stage A).
- [x] The ViT + BiLSTM ranker (Exp 17) was tested as a third voter on held-out patients: 12/25 exact, 22/25 within
      one image, 19 Hz. That is one case more than without it, and it is much slower, so it is off by default.
- [x] The band-null map was tested as a third voter: 12/25, 19/25, 24 Hz. Worse, so it is not used for voting.
- [x] Verification on the 25 cases and on a live server: all checks pass. Results are in `docs/PROJECT_CONTEXT.md`, section 7.

## What to say at the defense (honest limits)

- Stage A alone (highest homogeneity): **12/25 exact (48 %), 20/25 within one image (80 %)**. Always picking
  image 8 would give 28 % / 84 %, so "within one image" alone is not better than that guess — say so.
- The tools disagree in **7 of 25** cases; only those go to the LLM (Qwen 3.8 27B on Groq, the Exp 13 model).
  With it: **12/25 exact (48 %), 21/25 within one image (84 %), average error 20 Hz (was 26), severe misses 1 (was 3),
  no "review manually" left (was 2)**. The LLM changed 3 decisions: 2 better, 1 worse. Within one image now *equals*
  the always-image-8 guess (84 %); exact match and average error beat it (28 %, 25 Hz).
- In research, Exp 18 (ViT + BiLSTM + LLM arbitration) reached 92 % within one image; the LLM changed 5 decisions
  (4 better, 0 worse). Its rules were set on the same patients, and the result did not repeat on held-out ones in
  this app (see above). Quote the held-out numbers.
- All 25 cases were used during development; there is no unseen test set until Step 2.

---

## Reference (technical details for a paid Hugging Face Space)

- **Weights**: upload `core/weights/Unet_LVSA_best.pkl` (107 MB) to a *private* Hugging Face model repo
  (e.g. `<you>/cinescout-unet`).
- **Space**: Docker SDK, CPU basic. Settings → secrets: `HF_TOKEN` (read the weights repo; write the feedback
  dataset), `DEMO_ACCESS_CODE` (the code you give the doctor), `LLM_API_KEY`. Variables: `WEIGHTS_REPO`,
  optional `FEEDBACK_REPO` (a private dataset), optional `LLM_MODEL`.
- **Deploy**: push the repo to the Space, or run the `deploy-space` GitHub workflow (secret `HF_TOKEN`,
  variable `HF_SPACE`). Then open `/api/health` and time one analysis.
- Docker wasn't installed on the build laptop, so the first real image build is the Space/CI build — check its log.
- The LLM also writes the report's reasoning (on when `LLM_API_KEY` is set; `LLM_REPORT_ENABLED=false` turns it off).
  Groq's free tier allows 100 requests a day. An analysis normally uses 1 or 2, and reasoning stops when 10 are left so
  that arbitration still works. It also allows 1,000 output tokens a minute, which is why `LLM_MAX_TOKENS` is 480. `run_eval.py --llm` on all 25 cases uses a large part of a day's quota.
- Results live in memory for 30 minutes; feedback is kept only if `FEEDBACK_REPO` is set.
