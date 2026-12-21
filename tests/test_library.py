from pathlib import Path

import numpy as np
import pytest

from imaster import capture, history, importer, vision
from imaster.draft import Match


@pytest.fixture
def db(tmp_path):
    with history.library(tmp_path / "测试.sqlite3") as connection:
        yield connection
        assert not connection.execute("PRAGMA foreign_key_check").fetchall()


def test_retry_duplicate_and_edit(db):
    rid, run = history.start(db, "a", "fingerprint", 30000)
    assert run
    m = Match(100, 2000, mode="BAN", result="loss")
    m.slots[1][0].icon = b"icon"
    history.store(db, rid, 1, m)
    history.finish(db, rid, "failed", 78)
    assert not history.games(db, completed_only=True)
    mid = history.games(db)[0]["id"]
    assert history.evidence(db, mid)[1, 0]["crop"] == b"icon"
    history.correct(db, mid, "NO_BAN", ["千姬", "阎魔"], ["雨女"] * 5, ["阎魔"] * 5, "win")
    assert history.start(db, "a", "fingerprint", 30000) == (rid, True)
    history.store(db, rid, 1, m)
    history.finish(db, rid, "done", 150)
    assert history.start(db, "改名.mp4", "fingerprint", 30000) == (rid, False)
    history.tag(db, rid, "A", "体系", "12", "")
    assert not history.games(db, player="B")
    (row,) = history.games(db, player="A", team="体系", patch="12", completed_only=True)
    assert row["manual"] and history.ready(row) and row["result"] == "win"
    assert row["bans"] == [None, None] and row["path"] == "改名.mp4"
    assert not history.evidence(db, mid)


def test_mapping_recheck_retains_original_and_manual(db):
    rid, _ = history.start(db, "a", "digest", 55000)
    m = Match(500, 30000, "NO_BAN")
    for slot in [1, 2]:
        m.slots[slot][1].readings = [
            vision.Reading("阁魔", 0.91, None, "unknown", b"plate", t) for t in (3000, 3400)
        ]
    history.store(db, rid, 1, m)
    history.finish(db, rid, "done", 275)
    (row,) = history.games(db)
    history.correct(
        db, row["id"], row["mode"], row["bans"], row["ours"], [None, "雨女", None, None, None], None
    )
    assert history.recheck(db) == 1
    assert history.recheck(db) == 0
    assert history.games(db)[0]["theirs"][:2] == ["阎魔", "雨女"]
    assert history.evidence(db, row["id"])[1, 1]["raw"] == "阁魔"


def test_short_without_picks_and_partial_are_separate(db):
    rid, _ = history.start(db, "a", "digest", 50000)
    history.store(db, rid, 1, Match(0, 2200, "BAN", "win"))
    history.store(db, rid, 2, Match(9000, 45000, "NO_BAN", None))
    short, partial = history.games(db)
    assert history.early(short) and not history.ready(short)
    assert not history.early(partial) and not history.ready(partial)
    with pytest.raises(ValueError, match="冲突"):
        history.correct(db, short["id"], "BAN", ["千姬", None], ["千姬"] * 5, [None] * 5, None)


def test_import_pause_fail_retry(db, tmp_path, monkeypatch):
    path = tmp_path / "录像.MP4"
    path.write_bytes(b"demo")
    assert importer.videos([tmp_path, path]) == [path]
    monkeypatch.setattr(capture, "duration_ms", lambda p: 10000)
    monkeypatch.setattr(vision, "Reader", lambda: None)
    frame = np.zeros((720, 1280, 3), np.uint8)
    monkeypatch.setattr(capture, "video_frames", lambda p: ((i * 200, frame) for i in range(5)))
    rid, status = importer.import_video(db, path, checkpoint=lambda: False)
    assert status == "paused"
    with pytest.raises(ValueError, match="提前结束"):
        importer.import_video(db, path)
    assert history.sources(db)[0]["status"] == "failed"
    monkeypatch.setattr(capture, "video_frames", lambda p: ((i * 200, frame) for i in range(50)))
    assert importer.import_video(db, path) == (rid, "done")
    assert importer.import_video(db, path) == (rid, "duplicate")
    assert len(history.sources(db)) == 1
    assert Path(history.sources(db)[0]["path"]) == path
