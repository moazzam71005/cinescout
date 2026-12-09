"""Feedback store (D17): local JSONL write-through buffer + push to a private HF dataset repo.

Records hold no PHI: a hash of the analysis id, the selection, the reader's choice,
an optional comment (length-capped), versions and a timestamp.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import time
import uuid
from pathlib import Path

log = logging.getLogger(__name__)


class FeedbackStore:
    def __init__(self, directory: str | None = None, repo: str | None = None, token: str | None = None):
        self.dir = Path(directory or os.environ.get("FEEDBACK_DIR", Path.cwd() / "feedback_buffer"))
        self.dir.mkdir(parents=True, exist_ok=True)
        self.repo = repo if repo is not None else os.environ.get("FEEDBACK_REPO")
        self.token = token if token is not None else os.environ.get("HF_TOKEN")
        self.lock = threading.Lock()

    @staticmethod
    def make_record(analysis_id: str, agree: bool, chosen_image_no: int | None, comment: str | None,
                    recommended: int | None, abstain: bool, selector: str) -> dict:
        return {
            "id": uuid.uuid4().hex,
            "analysis": hashlib.sha256(analysis_id.encode()).hexdigest()[:16],
            "agree": agree,
            "chosen_image_no": chosen_image_no,
            "recommended_image_no": recommended,
            "abstain": abstain,
            "comment": (comment or "")[:500],
            "selector": selector,
            "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }

    def save(self, record: dict) -> None:
        line = json.dumps(record)
        with self.lock:
            with open(self.dir / "feedback.jsonl", "a", encoding="utf-8") as f:
                f.write(line + "\n")
        if self.repo and self.token:
            threading.Thread(target=self._push, args=(record,), daemon=True).start()

    def _push(self, record: dict) -> None:
        try:
            from huggingface_hub import HfApi
            HfApi(token=self.token).upload_file(
                path_or_fileobj=json.dumps(record).encode(),
                path_in_repo=f"feedback/{record['ts'][:10]}/{record['id']}.json",
                repo_id=self.repo, repo_type="dataset",
                commit_message="feedback record")
        except Exception as e:  # buffered locally; logged, never surfaced to the user
            log.warning("feedback push failed (kept in local buffer): %s", type(e).__name__)
