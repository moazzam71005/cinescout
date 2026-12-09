# CineScout — one image: FastAPI + built web app. Target: Hugging Face Spaces (Docker SDK, CPU).
# ---------- web build ----------
FROM node:24-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

# ---------- runtime ----------
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    WEB_DIST=/app/web/dist CINESCOUT_WEIGHTS=/app/weights/Unet_LVSA_best.pkl \
    FEEDBACK_DIR=/tmp/cinescout-feedback HOME=/home/user
RUN useradd -m -u 1000 user
WORKDIR /app
RUN pip install torch --index-url https://download.pytorch.org/whl/cpu
COPY core/ core/
COPY api/ api/
RUN pip install ./core ./api
# U-Net weights (107 MB) come from a private HF model repo at build time; never committed.
# HF Spaces: add HF_TOKEN as a Space secret; set WEIGHTS_REPO as a Space variable.
ARG WEIGHTS_REPO=""
RUN --mount=type=secret,id=HF_TOKEN,mode=0444,required=false \
    mkdir -p /app/weights && \
    if [ -n "$WEIGHTS_REPO" ]; then \
      HF_TOKEN=$(cat /run/secrets/HF_TOKEN 2>/dev/null || true) python -c "import os; from huggingface_hub import hf_hub_download; hf_hub_download(os.environ['WEIGHTS_REPO'], 'Unet_LVSA_best.pkl', local_dir='/app/weights', token=os.environ.get('HF_TOKEN') or None)"; \
    fi
COPY --from=web /web/dist /app/web/dist
RUN chown -R user /app
USER user
EXPOSE 7860
HEALTHCHECK CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:7860/api/health')" || exit 1
CMD ["uvicorn", "cinescout_api.app:app", "--host", "0.0.0.0", "--port", "7860", "--workers", "1"]
