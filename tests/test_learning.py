import json
from collections import deque
from io import BytesIO
from urllib.error import HTTPError

import numpy as np
import pytest

from imaster import coach, history, learn, mechanics, opening, review, vision
from imaster.draft import Match, Tracker

TEAM = ["阎魔", "鬼金羊", "禅心云外镜", "葛叶", "石长姬"]


@pytest.fixture(autouse=True)
def offline_catalog(monkeypatch):
    units = {"阎魔": [{"unit": "阎魔", "skill": "怨魂重压", "cost": 3, "text": "控制目标"}]}
    monkeypatch.setattr(mechanics, "library", lambda: (units, {}))


@pytest.fixture
def db(tmp_path):
    with history.library(tmp_path / "library.sqlite3") as conn:
        rid, _ = history.start(conn, "does-not-exist.mp4", "file-digest", 240000)
        for i, (start, end, result) in enumerate(
            [(1000, 50000, None), (101000, 102000, "win"), (125000, 235000, "loss")], 1
        ):
            match = Match(start, end, mode="NO_BAN", result=result)
            if i != 2:
                for slot, pair in enumerate(match.slots[1:]):
                    pair[0].manual = TEAM[slot]
                    pair[1].manual = TEAM[-slot - 1]
            history.store(conn, rid, i, match)
        history.finish(conn, rid, "done", 1200)
        yield conn


def save_inputs(db, mid):
    history.save_transcript(
        db,
        mid,
        [
            {"ms": 2000, "until": 2300, "text": "谢谢礼物，我方阎魔~"},
            {"ms": 3000, "until": 3200, "text": "我想出阎魔。"},
            {"ms": 90000, "until": 92900, "text": "阎魔怎么打"},
        ],
    )
    history.save_opening(
        db,
        mid,
        {"start_ms": 11000, "frames": [12300], "actors": [{"ms": 12000, "side": 0, "slot": 1}]},
        b"image",
    )


def output():
    return {
        "events": [{"text": "出现技能字样", "refs": ["F1"]}],
        "draft": {"text": "考虑阎魔", "refs": ["S2"]},
        "goal": {"text": "观察对手血条变化", "refs": ["A1", "F1", "K1.1"]},
        "first": None,
        "second": None,
        "risk": None,
    }


def test_next_match_boundary_includes_unselected_short_match(db):
    rows = learn.sessions(db)
    assert [g["id"] for g in rows] == [1, 3]
    assert rows[0]["stop_ms"] == 101000 and rows[1]["stop_ms"] == 235000
    assert learn.sessions(db, ids=[1])[0]["stop_ms"] == 101000
    assert learn.sessions(db, recording=2) == []


def test_only_grounded_evidence_can_be_shown(db):
    save_inputs(db, 1)
    refs = coach.facts(learn.sessions(db)[0], history.study(db, 1))["refs"]
    assert set(refs) == {"F1", "S2", "A1"}
    resp = output()
    resp["draft"]["refs"] = ["F1"]
    resp["events"].append({"text": "伪造引用", "refs": ["F999"]})
    resp["goal"]["refs"] = ["S2"]
    resp["first"] = {"text": "臆测", "refs": ["A1"]}
    lesson = coach.validate(resp, refs, {})
    assert len(lesson["events"]) == 1
    assert lesson["draft"] is None and lesson["goal"] is None and lesson["first"] is None
    with pytest.raises(ValueError):
        coach.validate({}, refs, {})


def test_request_limits_and_trace(db):
    save_inputs(db, 1)
    row = learn.sessions(db)[0]

    def request(req, timeout):
        body = json.loads(req.data)
        assert req.full_url == coach.URL and body["model"] == coach.MODEL
        data = json.loads(body["messages"][1]["content"][0]["text"])
        assert set(data) == {"mode", "ours", "theirs", "bans", "refs", "rules"}
        assert "阎魔·怨魂重压" in data["rules"]["K1.1"]
        assert set(data["refs"]) == {"A1", "F1", "S2"}
        assert "file-digest" not in str(data) and "does-not-exist" not in str(data)
        assert req.get_header("Authorization") == "Bearer session"
        return BytesIO(
            json.dumps({"choices": [{"message": {"content": json.dumps(output())}}]}).encode()
        )

    result = coach.analyze(row, history.study(db, 1), "session", request=request)
    assert result["refs"]["A1"]["text"] == "我方 · 阎魔"
    assert set(result["rules"]) == {"K1.1"} and result["rules_version"] == mechanics.VERSION
    history.save_lesson(db, 1, result, coach.MODEL)
    assert "00:00:12.3" in review.note(row, history.study(db, 1))
    assert "怨魂重压" in review.note(row, history.study(db, 1))
    assert "session" not in str(history.study(db, 1))


def test_upgrading_is_explicit_and_retains_previous_on_failure(db, monkeypatch):
    save_inputs(db, 1)
    old = output()
    history.save_lesson(db, 1, old, "previous")
    rows = learn.sessions(db, [1])
    assert learn.distill(db, rows, "") == 0

    def failure(*args, **kwargs):
        raise ValueError("网络错误")

    monkeypatch.setattr(coach, "analyze", failure)
    with pytest.raises(ValueError, match="网络错误"):
        learn.distill(db, rows, "api", upgrade=True)
    assert history.study(db, 1)["lesson"] == old
    monkeypatch.setattr(
        coach, "analyze", lambda *args, **kwargs: dict(old, rules_version=mechanics.VERSION)
    )
    assert learn.distill(db, rows, "api", upgrade=True) == 1
    assert learn.distill(db, rows, "", upgrade=True) == 0


@pytest.mark.parametrize("ref", [["A1"], ["K1.1"], ["F1", "K9.1"], ["F1", "G1"]])
def test_card_requires_scene_and_real_skill(db, ref):
    data = output()
    data["goal"]["refs"] = ref
    lesson = coach.validate(data, {"F1": {}, "A1": {}}, mechanics.context(TEAM))
    assert lesson["goal"] is None


def test_no_second_call_or_source_access_for_completed_work(db, monkeypatch):
    seen = []

    def analyze(row, study, key, *, call):
        seen.append(row["id"])
        return output()

    monkeypatch.setattr(coach, "analyze", analyze)
    save_inputs(db, 1)
    history.save_transcript(db, 3, [])
    history.save_opening(db, 3, {"start_ms": None, "actors": [], "frames": []}, None)
    rows = learn.sessions(db)
    learn.extract(db, rows)
    assert learn.distill(db, rows, "key", paired=False) == 1
    assert learn.distill(db, rows, "") == 0
    assert seen == [1]
    # 只改结算无需再请求。改牌会清除关联的策略，保留原片提取物。
    r = rows[0]
    history.correct(db, 1, r["mode"], r["bans"], r["ours"], r["theirs"], "win")
    assert learn.distill(db, rows, "") == 0
    history.correct(db, 1, r["mode"], r["bans"], TEAM[::-1], r["theirs"], "win")
    saved = history.study(db, 1)
    assert not saved["lesson"] and saved["transcript"] and saved["storyboard"] == b"image"


def test_failure_retry_only_missing_and_null_card_is_cached(db, monkeypatch):
    for mid in (1, 3):
        save_inputs(db, mid)
    rows = learn.sessions(db)
    calls = []

    def analyze(row, study, key, *, call):
        mid = row["id"]
        calls.append(mid)
        if mid == 1 and calls.count(1) == 1:
            raise ValueError("请求失败")
        return dict(output(), goal=None)

    monkeypatch.setattr(coach, "analyze", analyze)
    with pytest.raises(ValueError, match="部分局次"):
        learn.distill(db, rows, "key", paired=False)
    assert learn.distill(db, rows, "key", paired=False) == 1
    assert calls.count(3) == 1 and calls.count(1) == 2
    assert coach.lookup(rows, history.lessons(db), rows[0]) is None


def test_gateway_cooldown_does_not_propagate_remote_payload():
    def unavailable(req, timeout):
        raise HTTPError(
            req.full_url, 503, "private details", {"Retry-After": "229"}, BytesIO(b"untrusted")
        )

    with pytest.raises(coach.GatewayPaused, match="229 秒") as err:
        coach.complete("test", {}, "session-token", request=unavailable)
    assert "private details" not in str(err.value) and "session-token" not in str(err.value)


def test_gateway_pauses_before_new_batch_and_preserves_inflight_results(db, monkeypatch):
    history.store(db, 1, 4, Match(300000, 310000, mode="NO_BAN"))
    for mid in range(1, 5):
        save_inputs(db, mid)

    def analyze(row, study, key, *, call):
        if row["id"] == 1:
            raise coach.GatewayPaused("稍后继续")
        return output()

    monkeypatch.setattr(coach, "analyze", analyze)
    with pytest.raises(coach.GatewayPaused):
        learn.distill(db, history.games(db), "key", paired=False)
    assert set(history.lessons(db)) == {2, 3}


def test_card_only_for_complete_matching_lineups_and_bans(db):
    row = learn.sessions(db)[0]
    row.update(mode="BAN", bans=["千姬", "雨女"])
    cards = {1: output()}
    assert coach.lookup([row], cards, row)[:2] == (True, 1)
    assert coach.lookup([row], cards, dict(row, ours=TEAM[::-1]))[:2] == (False, 1)
    assert coach.lookup([], cards, row) is None
    for change in (
        {"mode": "NO_BAN"},
        {"bans": row["bans"][::-1]},
        {"ours": TEAM[:4]},
        {"theirs": TEAM[:4] + [None]},
        {"theirs": TEAM[:4] + ["阎魔"]},
    ):
        assert coach.lookup([row], cards, dict(row, **change)) is None


def test_stable_actor_and_mask():
    events = []
    w = deque(maxlen=3)
    a = (0, 2, 0.84)
    b = (1, 3, 0.78)
    for i, ob in enumerate([a, a, None, b, a, a, a, a, a, b, b, b]):
        opening.confirm(w, events, i * 200, ob)
    assert [(x["ms"], x["side"], x["slot"]) for x in events] == [(800, 0, 2), (1800, 1, 3)]
    pic = np.zeros((720, 1280, 3), np.uint8)
    pic[:70] = 255
    pic[360:, 0:480] = 255
    assert not np.any(opening.panel(pic))


def test_door_only_finishes_complete_fifth_pair(monkeypatch):
    monkeypatch.setattr(vision, "phase", lambda _: "doors")
    monkeypatch.setattr(vision, "settlement", lambda _: None)
    t = Tracker(None)
    t.game = Match(0, mode="NO_BAN", shown=4)
    t.push(500, None)
    assert t.game.shown == 4
    for pair in t.game.slots[1:]:
        for slot in pair:
            slot.manual = "阎魔"
    t.push(900, None)
    assert t.game.shown == 5
