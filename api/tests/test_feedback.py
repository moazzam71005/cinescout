"""Feedback records are few and valuable: none may be lost, and none may hold more than intended."""
import json
import sys
import threading
import types

from cinescout_api.feedback import FeedbackStore


def record(**kw):
    args = {"analysis_id": "abc", "agree": False, "chosen_image_no": 9, "comment": None,
            "recommended": 8, "abstain": False, "selector": "v", **kw}
    return FeedbackStore.make_record(**args)


def fake_hub(monkeypatch, upload):
    hub = types.ModuleType("huggingface_hub")
    hub.HfApi = lambda token: types.SimpleNamespace(upload_file=upload)
    monkeypatch.setitem(sys.modules, "huggingface_hub", hub)


def test_a_failed_push_keeps_the_local_copy(tmp_path, monkeypatch, caplog):
    def offline(**_):
        raise ConnectionError("https://host/?token=secret")
    fake_hub(monkeypatch, offline)
    store, rec = FeedbackStore(str(tmp_path), repo="team/feedback", token="secret"), record()
    store._push(rec)
    store.repo = ""  # save without starting a second push
    store.save(rec)
    assert json.loads((tmp_path / "feedback.jsonl").read_text()) == rec
    assert "kept in local buffer" in caplog.text and "secret" not in caplog.text


def test_a_push_writes_one_file_per_record(tmp_path, monkeypatch):
    sent = []
    fake_hub(monkeypatch, lambda **kw: sent.append(kw))
    rec = record()
    FeedbackStore(str(tmp_path), repo="team/feedback", token="t")._push(rec)
    assert sent[0]["path_in_repo"].endswith(f"{rec['id']}.json") and sent[0]["repo_type"] == "dataset"
    assert json.loads(sent[0]["path_or_fileobj"]) == rec


def test_records_saved_at_the_same_time_stay_whole(tmp_path):
    store = FeedbackStore(str(tmp_path), repo="", token="")
    threads = [threading.Thread(target=store.save, args=(record(comment="ü" * 400),)) for _ in range(20)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    lines = (tmp_path / "feedback.jsonl").read_text(encoding="utf-8").splitlines()
    assert len({json.loads(x)["id"] for x in lines}) == 20


def test_a_long_comment_is_cut():
    assert len(record(comment="x" * 900)["comment"]) == 500
