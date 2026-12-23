"""随仓库发布的经验库只含可分享的分析结果。"""

import shutil
from pathlib import Path

import pytest

from imaster import coach, compare, history, learn, review


@pytest.fixture
def sample(tmp_path):
    source = Path(__file__).parents[1] / "samples" / "experience.sqlite3"
    with history.library(shutil.copyfile(source, tmp_path / "work.sqlite3")) as db:
        yield db


def test_sample_excludes_private_data(sample):
    assert not sample.execute("PRAGMA foreign_key_check").fetchall()
    for table in ("observations", "templates", "model_calls", "model_rates"):
        assert not sample.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone()
    for row in history.sources(sample):
        assert row["path"] == f"录像 {chr(64 + row['id'])}"
        assert row["digest"] == f"sample:{row['id']}"
        assert not any(row[k] for k in ("player", "team", "patch", "played"))
    assert not sample.execute(
        "SELECT 1 FROM studies WHERE storyboard IS NOT NULL OR transcript IS NOT '[]'"
    ).fetchone()
    for card in history.lessons(sample).values():
        assert all(set(ref) == {"ms"} for ref in card["refs"].values())
        assert all(not rule["text"] for rule in card["rules"].values())


def test_sample_works_offline(sample):
    rows = history.games(sample, completed_only=True)
    lessons = history.lessons(sample)
    assert len(history.sources(sample)) == 8
    assert len(rows) == 268
    assert len(lessons) == 155
    assert sum(bool(card["goal"]) for card in lessons.values()) == 154
    for row in rows:
        mid = row["id"]
        if mid in lessons:
            assert review.note(row, history.study(sample, mid))
            if lessons[mid]["goal"]:
                assert coach.lookup(rows, lessons, row)
    for count, expected in [(3, 11), (4, 12), (5, 13)]:
        report = compare.build([r for r in rows if r["recording_id"] <= count])
        notes = compare.cached(sample, report)
        assert len(notes["findings"]) == expected
        assert compare.describe(report, notes)
    full = compare.build(rows)
    assert compare.cached(sample, full) is None
    assert compare.describe(full)
    sessions = learn.sessions(sample)
    assert len(sessions) == 258
    learn.extract(sample, sessions)
    assert learn.distill(sample, sessions, "") == 0
