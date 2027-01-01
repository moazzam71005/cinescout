import json
import time

import pytest
from fastapi.testclient import TestClient

from cinescout_api.app import create_app
from cinescout_api.feedback import FeedbackStore
from cinescout_core.pipeline import analyse
from synth import series_files, FakeSegmenter


def fake_runner(files, progress):
    return analyse(files, progress=progress, segmenter=FakeSegmenter(), use_llm=False)


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DEMO_ACCESS_CODE", "cine")
    app = create_app(runner=fake_runner, feedback=FeedbackStore(str(tmp_path), repo="", token=""))
    with TestClient(app) as c:
        c.headers["x-access-code"] = "cine"
        yield c


def upload(c, files):
    return c.post("/api/analyses", files=[("files", (n, b, "application/dicom")) for n, b in files])


def wait(c, jid, timeout=30):
    t0 = time.time()
    while time.time() - t0 < timeout:
        r = c.get(f"/api/analyses/{jid}")
        if r.json()["stage"] in ("done", "failed"):
            return r.json()
        time.sleep(0.05)
    raise AssertionError("job did not finish")


def test_health_open_without_code(client):
    r = client.get("/api/health", headers={"x-access-code": ""})
    assert r.status_code == 200 and r.json()["access_code_required"] is True


def test_access_code_required(client):
    r = client.post("/api/analyses", headers={"x-access-code": "wrong"}, files=[("files", ("a", b"x"))])
    assert r.status_code == 401 and "access code" in r.json()["detail"]


def test_upload_poll_done(client):
    r = upload(client, series_files())
    assert r.status_code == 202
    body = wait(client, r.json()["id"])
    assert body["stage"] == "done"
    assert body["result"]["selection"]["image_no"] == 8
    assert [s["key"] for s in body["stages"]][0] == "reading"


def test_block_issue_fails_job_with_message_and_fix(client):
    body = wait(client, upload(client, series_files(n=6) + series_files(n=6)).json()["id"])
    assert body["stage"] == "failed"
    assert body["issues"][0]["code"] == "MIXED_SERIES" and body["issues"][0]["fix"]


def test_worker_exception_becomes_failed(tmp_path, monkeypatch):
    monkeypatch.setenv("DEMO_ACCESS_CODE", "")

    def crash(files, progress):
        progress("segmenting")
        raise RuntimeError("boom")
    with TestClient(create_app(runner=crash, feedback=FeedbackStore(str(tmp_path), "", ""))) as c:
        body = wait(c, upload(c, series_files(n=6)).json()["id"])
    assert body["stage"] == "failed" and body["issues"][0]["code"] == "INTERNAL"


def test_unknown_job_404(client):
    r = client.get("/api/analyses/doesnotexist")
    assert r.status_code == 404 and "upload again" in r.json()["detail"]


def test_queue_full_503(tmp_path, monkeypatch):
    monkeypatch.setenv("DEMO_ACCESS_CODE", "")
    import threading
    gate = threading.Event()

    def slow(files, progress):
        gate.wait(10)
        return fake_runner(files, progress)
    with TestClient(create_app(runner=slow, feedback=FeedbackStore(str(tmp_path), "", ""))) as c:
        files = series_files(n=6)
        first = upload(c, files).json()["id"]
        while c.get(f"/api/analyses/{first}").json()["stage"] == "queued":
            time.sleep(0.02)
        answers = [upload(c, files) for _ in range(4)]
        codes = [202] + [r.status_code for r in answers]
        gate.set()
    # 1 running + 3 waiting accepted, the 5th refused
    assert codes.count(202) == 4 and codes[-1] == 503
    assert answers[-1].headers["retry-after"] == "60"


def test_temp_dir_deleted_after_job(client):
    jid = upload(client, series_files()).json()["id"]
    wait(client, jid)
    job = client.app.state.store.get(jid)
    assert job.tmp is None


def test_feedback_saved_without_phi(client, tmp_path):
    jid = upload(client, series_files()).json()["id"]
    wait(client, jid)
    r = client.post("/api/feedback", json={"analysis_id": jid, "agree": False, "chosen_image_no": 9,
                                           "comment": "neighbour looks cleaner"})
    assert r.status_code == 204
    rec = json.loads((tmp_path / "feedback.jsonl").read_text().strip().splitlines()[-1])
    assert rec["chosen_image_no"] == 9 and rec["recommended_image_no"] == 8
    assert jid not in json.dumps(rec)  # only a hash of the id is stored


def test_too_many_files_413(client):
    r = upload(client, [(f"f{i}", b"x") for i in range(41)])
    assert r.status_code == 413


def test_openapi_has_contract(client):
    spec = client.get("/openapi.json").json()
    assert "AnalysisResult" in spec["components"]["schemas"]


def test_session_checks_access_code(client):
    assert client.get("/api/session", headers={"x-access-code": "nope"}).status_code == 401
    assert client.get("/api/session", headers={"x-access-code": "cine"}).status_code == 204


def test_api_answers_are_never_cached(client):
    jid = upload(client, series_files()).json()["id"]
    wait(client, jid)
    done = client.get(f"/api/analyses/{jid}")
    refused = client.get("/api/session", headers={"x-access-code": "wrong"})
    assert done.status_code == 200 and refused.status_code == 401
    assert done.headers["cache-control"] == refused.headers["cache-control"] == "no-store"


def test_job_timing_is_logged_without_file_names(client, caplog):
    files = [(f"Patient-Secret-{n}", b) for n, b in series_files()]
    with caplog.at_level("INFO", logger="cinescout_api.jobs"):
        wait(client, upload(client, files).json()["id"])
    line = next(r.getMessage() for r in caplog.records if r.name == "cinescout_api.jobs")
    assert line.startswith("analysis done: waited") and f"{len(files)} files" in line
    assert "Secret" not in caplog.text


def test_unknown_api_path_is_a_json_404_but_app_routes_get_the_web_page(tmp_path, monkeypatch):
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<title>CineScout</title>")
    monkeypatch.setenv("WEB_DIST", str(tmp_path))
    monkeypatch.setenv("DEMO_ACCESS_CODE", "")
    with TestClient(create_app(runner=fake_runner, feedback=FeedbackStore(str(tmp_path), "", ""))) as c:
        r = c.get("/api/analysis/typo")
        assert r.status_code == 404 and "no such API endpoint" in r.json()["detail"]
        assert "CineScout" in c.get("/anything").text


def test_neural_switch_reaches_the_runner(tmp_path, monkeypatch):
    monkeypatch.delenv("DEMO_ACCESS_CODE", raising=False)
    seen = []

    def runner(files, progress, **options):
        seen.append(options)
        return fake_runner(files, progress)
    with TestClient(create_app(runner=runner, feedback=FeedbackStore(tmp_path))) as c:
        assert isinstance(c.get("/api/health").json()["neural_available"], bool)
        for data in ({"neural": "false"}, {"neural": "true"}, {}):
            files = [("files", (n, b, "application/dicom")) for n, b in series_files()]
            wait(c, c.post("/api/analyses", files=files, data=data).json()["id"])
    assert seen == [{"neural": False}, {"neural": True}, {}]


def test_unusable_zip_ends_with_a_reason_the_user_can_act_on(client):
    """Not the generic "something went wrong"."""
    body = wait(client, upload(client, [("scout.zip", b"PK\x03\x04 not really a zip")]).json()["id"])
    assert body["stage"] == "failed" and body["result"] is None
    assert body["issues"][0]["code"] == "ZIP_DAMAGED" and "upload the folder" in body["issues"][0]["fix"]


def test_a_failed_upload_does_not_block_the_next_one(client):
    bad = upload(client, [("scout.zip", b"PK\x03\x04 broken")]).json()["id"]
    good = upload(client, series_files()).json()["id"]
    assert wait(client, bad)["stage"] == "failed"
    assert wait(client, good)["result"]["selection"]["image_no"] == 8


@pytest.mark.parametrize("answer,ok", [
    ({"agree": True, "chosen_image_no": 8}, True),
    ({"agree": False, "chosen_image_no": 7}, True),
    ({"agree": False, "chosen_image_no": 99}, False),   # not in the series
    ({"agree": False, "chosen_image_no": None}, False),  # says no without saying which
    ({"agree": True, "chosen_image_no": 3}, False),      # contradicts itself
])
def test_feedback_must_name_an_image_of_the_series(client, tmp_path, answer, ok):
    jid = upload(client, series_files()).json()["id"]
    wait(client, jid)
    r = client.post("/api/feedback", json={"analysis_id": jid, **answer})
    assert r.status_code == (204 if ok else 400)
    assert (tmp_path / "feedback.jsonl").exists() is ok
    if not ok:
        assert isinstance(r.json()["detail"], str)  # a sentence the web app can show


def test_a_new_build_is_picked_up_without_clearing_the_browser(tmp_path, monkeypatch):
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "index-abc.js").write_text("1")
    (tmp_path / "index.html").write_text("<title>CineScout</title>")
    monkeypatch.setenv("WEB_DIST", str(tmp_path))
    monkeypatch.setenv("DEMO_ACCESS_CODE", "")
    with TestClient(create_app(runner=fake_runner, feedback=FeedbackStore(str(tmp_path), "", ""))) as c:
        page, asset, gone = c.get("/"), c.get("/assets/index-abc.js"), c.get("/assets/index-old.js")
        assert page.headers["cache-control"] == "no-cache"
        assert "immutable" in asset.headers["cache-control"]
        assert gone.status_code == 404 and gone.headers["cache-control"] == "no-cache"
        for r in (page, asset, gone, c.get("/api/health")):
            assert r.headers["x-content-type-options"] == "nosniff"
            assert r.headers["referrer-policy"] == "no-referrer"


def test_health_states_the_limits_the_server_enforces(tmp_path, monkeypatch):
    monkeypatch.setattr("cinescout_api.app.MAX_FILES", 6)
    monkeypatch.setattr("cinescout_api.app.MAX_BYTES", 1024 * 1024)
    monkeypatch.setenv("DEMO_ACCESS_CODE", "")
    with TestClient(create_app(runner=fake_runner, feedback=FeedbackStore(str(tmp_path), "", ""))) as c:
        h = c.get("/api/health").json()
        assert (h["max_files"], h["max_upload_mb"]) == (6, 1)
        assert upload(c, [(f"f{i}", b"x") for i in range(7)]).status_code == 413
        big = upload(c, [("a", b"x" * (600 * 1024)), ("b", b"x" * (600 * 1024))])
        assert big.status_code == 413 and "larger than 1 MB" in big.json()["detail"]


def test_an_upload_that_is_too_large_is_refused_before_it_is_read(client, monkeypatch):
    from starlette.datastructures import UploadFile
    read, original = [], UploadFile.read

    async def counted(self, size=-1):
        read.append(self.filename)
        return await original(self, size)
    monkeypatch.setattr(UploadFile, "read", counted)
    monkeypatch.setattr("cinescout_api.app.MAX_BYTES", 1000)
    assert upload(client, [("a", b"x" * 600), ("b", b"x" * 401)]).status_code == 413 and read == []
    assert upload(client, [("a", b"x" * 600), ("b", b"x" * 400)]).status_code == 202 and read == ["a", "b"]
