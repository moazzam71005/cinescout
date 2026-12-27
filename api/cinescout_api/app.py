"""FastAPI app: async analysis jobs, feedback, health, and the built web app."""
from __future__ import annotations

import hmac
from contextlib import asynccontextmanager
import logging
import os
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from cinescout_core import __version__
from cinescout_core.explain import llm_enabled
from cinescout_core.pipeline import STAGE_LABELS, AnalysisResult, Issue, Protocol, analyse, neural_available, neural_default
from cinescout_core.select import load_config

from .feedback import FeedbackStore
from .jobs import JobStore, QueueFull

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
log = logging.getLogger("cinescout")

MAX_BYTES = int(os.environ.get("MAX_UPLOAD_MB", "60")) * 1024 * 1024
MAX_FILES = int(os.environ.get("MAX_UPLOAD_FILES", "40"))
RUN_STAGES = ["reading", "checking", "segmenting", "measuring", "selecting", "explaining"]


# ----------------------------------------------------------------------------- models
class StageInfo(BaseModel):
    key: str
    label: str


class JobCreated(BaseModel):
    id: str


class JobStatus(BaseModel):
    id: str
    stage: str
    stage_label: str
    stages: list[StageInfo]
    queue_position: int
    issues: list[Issue]
    result: Optional[AnalysisResult] = None


class FeedbackIn(BaseModel):
    analysis_id: str
    agree: bool
    chosen_image_no: Optional[int] = None
    comment: Optional[str] = Field(default=None, max_length=500)


class Health(BaseModel):
    ok: bool
    version: str
    selector: str
    model_loaded: bool
    llm_report_enabled: bool
    access_code_required: bool
    jobs_in_progress: int
    protocol: Protocol
    neural_available: bool  # the ViT+BiLSTM ranker is installed and can be switched on per analysis
    neural_default: bool
    max_files: int          # upload limits, so the web app states the ones this server enforces
    max_upload_mb: int


class ErrorBody(BaseModel):
    detail: str


# ----------------------------------------------------------------------------- app
def create_app(runner=None, feedback: FeedbackStore | None = None, preload_model: bool = True) -> FastAPI:
    state = {"model_loaded": False}

    @asynccontextmanager
    async def lifespan(_app):
        if runner is None and preload_model:
            from cinescout_core.segment import Segmenter
            try:
                Segmenter.shared()
                state["model_loaded"] = True
            except FileNotFoundError as e:
                log.error("%s", e)
        else:
            state["model_loaded"] = True
        yield

    app = FastAPI(title="CineScout API", version=__version__, lifespan=lifespan,
                  description="bSSFP frequency-scout offset selection with verified explanations. "
                              "Research prototype; not for clinical decisions.")
    app.add_middleware(GZipMiddleware, minimum_size=1024)
    cfg = load_config()

    def default_runner(files, progress, neural=None):
        return analyse(files, progress=progress, neural=neural)

    store = JobStore(runner or default_runner,
                     max_waiting=int(os.environ.get("QUEUE_MAX_WAITING", "3")),
                     max_results=int(os.environ.get("MAX_RESULTS", "50")),
                     ttl_s=float(os.environ.get("RESULT_TTL_S", "1800")))
    fb = feedback or FeedbackStore()
    app.state.store = store

    code = os.environ.get("DEMO_ACCESS_CODE", "")
    if not code:
        log.warning("DEMO_ACCESS_CODE is not set: uploads are open. Set it before deploying.")

    @app.middleware("http")
    async def access(request: Request, call_next):
        p = request.url.path
        if code and p.startswith("/api/") and p not in ("/api/health",) and request.method != "OPTIONS":
            given = request.headers.get("x-access-code", "")
            if not hmac.compare_digest(given.encode(), code.encode()):
                return JSONResponse({"detail": "That access code didn't work."}, status_code=401)
        return await call_next(request)

    @app.middleware("http")
    async def headers(request: Request, call_next):
        """Added last: it also covers the 401s."""
        response = await call_next(request)
        path = request.url.path
        if path.startswith("/api/"):  # results hold scan images, so no browser or proxy may keep a copy
            cache = "no-store"
        elif path.startswith("/assets/") and response.status_code in (200, 304):  # the build puts a hash in these names
            cache = "public, max-age=31536000, immutable"
        else:  # the page names the current assets, so an old copy would load an old app
            cache = "no-cache"
        response.headers["Cache-Control"] = cache
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @app.get("/api/health", response_model=Health)
    def health():
        return Health(ok=True, version=__version__, selector=f"{cfg['method']}-v{cfg['version']}",
                      model_loaded=state["model_loaded"], llm_report_enabled=llm_enabled(),
                      access_code_required=bool(code), jobs_in_progress=store.busy(),
                      protocol=Protocol(min_hz=cfg["protocol"]["min_hz"], step_hz=cfg["protocol"]["step_hz"],
                                        sign_convention=cfg["protocol"]["sign_convention"],
                                        sign_confirmed=cfg["protocol"]["sign_convention"] != "UNCONFIRMED"),
                      neural_available=neural_available(cfg), neural_default=neural_default(cfg),
                      max_files=MAX_FILES, max_upload_mb=MAX_BYTES // (1024 * 1024))

    @app.get("/api/session", status_code=204, responses={401: {"model": ErrorBody}})
    def session():
        """Check an access code without uploading anything (used by the sign-in screen)."""
        return Response(status_code=204)

    @app.post("/api/analyses", response_model=JobCreated, status_code=202,
              responses={401: {"model": ErrorBody}, 413: {"model": ErrorBody}, 503: {"model": ErrorBody}})
    async def create(files: list[UploadFile] = File(...), neural: Optional[bool] = Form(default=None)):
        """neural: let the ViT+BiLSTM ranker vote too (slower). Left out = the server default."""
        if len(files) > MAX_FILES:
            raise HTTPException(413, f"Too many files ({len(files)}). The limit is {MAX_FILES}; "
                                     "upload only the frequency-scout folder.")
        data, total = [], 0
        for f in files:
            b = await f.read()
            total += len(b)
            if total > MAX_BYTES:
                raise HTTPException(413, f"The upload is larger than {MAX_BYTES // (1024 * 1024)} MB. "
                                         "Upload only the frequency-scout series.")
            data.append((f.filename or "file", b))
        try:
            job = store.submit(data, **({} if neural is None else {"neural": neural}))
        except QueueFull:
            raise HTTPException(503, "CineScout is analysing other series. Try again in a minute.",
                                headers={"Retry-After": "60"})
        return JobCreated(id=job.id)

    @app.get("/api/analyses/{job_id}", response_model=JobStatus, responses={404: {"model": ErrorBody}})
    def status(job_id: str):
        job = store.get(job_id)
        if job is None:
            raise HTTPException(404, "This analysis is no longer available. The server may have restarted; "
                                     "please upload again.")
        return JobStatus(id=job.id, stage=job.stage, stage_label=STAGE_LABELS.get(job.stage, job.stage),
                         stages=[StageInfo(key=s, label=STAGE_LABELS[s]) for s in RUN_STAGES],
                         queue_position=store.position(job.id), issues=job.issues,
                         result=job.result if job.stage == "done" else None)

    @app.post("/api/feedback", status_code=204,
              responses={400: {"model": ErrorBody}, 404: {"model": ErrorBody}})
    def post_feedback(body: FeedbackIn):
        job = store.get(body.analysis_id)
        if job is None or job.result is None:
            raise HTTPException(404, "This analysis is no longer available, so feedback can't be linked to it.")
        sel = job.result.selection
        if body.chosen_image_no is not None and body.chosen_image_no not in {r.image_no for r in job.result.images}:
            raise HTTPException(400, f"This series has no image {body.chosen_image_no}.")
        if body.agree and body.chosen_image_no != sel.image_no:
            raise HTTPException(400, "Agreeing means choosing the recommended image.")
        if not body.agree and body.chosen_image_no is None:
            raise HTTPException(400, "Choose the image you would use.")
        fb.save(fb.make_record(body.analysis_id, body.agree, body.chosen_image_no, body.comment,
                               sel.image_no, sel.abstain, job.result.versions.selector))
        return None

    dist = Path(os.environ.get("WEB_DIST", Path(__file__).resolve().parents[2] / "web" / "dist"))
    if dist.exists():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            if path == "api" or path.startswith("api/"):  # a mistyped endpoint must not answer 200 with a web page
                raise HTTPException(404, "There is no such API endpoint.")
            f = dist / path
            if path and f.is_file() and dist in f.resolve().parents:
                return FileResponse(f)
            return FileResponse(dist / "index.html")

    return app


app = create_app()
