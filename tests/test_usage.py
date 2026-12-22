import json
from io import BytesIO
from urllib.error import HTTPError
from urllib.request import OpenerDirector

import pytest

from imaster import coach, compare, history, learn, mechanics, usage
from imaster.draft import Match

TEAM = ["阎魔", "鬼金羊", "禅心云外镜", "葛叶", "石长姬"]
COUNTS = {
    "prompt_tokens": 1000,
    "prompt_tokens_details": {"cached_tokens": 600, "image_tokens": 330},
    "completion_tokens": 250,
    "completion_tokens_details": {"reasoning_tokens": 85},
    "total_tokens": 1250,
}


@pytest.fixture
def db(tmp_path, monkeypatch):
    book = {
        n: [
            {
                "unit": n,
                "skill": n + "技能",
                "text": "画面与技能",
                "cost": 2,
                "source": "local-only.json",
            }
        ]
        for n in TEAM
    }
    monkeypatch.setattr(mechanics, "library", lambda: (book, {}))
    with history.library(tmp_path / "test.sqlite3") as conn:
        for rid in (1, 2):
            history.start(conn, f"private-{rid}.mp4", str(rid), 120000)
            for i in (0, 1):
                game = Match(i * 60000, i * 60000 + 55000, mode="NO_BAN", result="loss")
                for n, pair in enumerate(game.slots[1:]):
                    pair[0].manual = TEAM[n] if n != 2 or i == 0 else TEAM[3]
                    pair[1].manual = TEAM[n]
                history.store(conn, rid, i + 1, game)
                mid = (rid - 1) * 2 + i + 1
                history.save_transcript(conn, mid, [{"ms": i * 60000, "text": "我想出阎魔"}])
                history.save_opening(
                    conn,
                    mid,
                    {"start_ms": i * 60000 + 1000, "actors": [], "frames": [i * 60000 + 1100]},
                    b"image",
                )
            history.finish(conn, rid, "done", 600)
        yield conn


def answer(suffix=""):
    return {
        "events": [],
        "draft": None,
        "goal": {"text": "参考选择", "refs": ["F1" + suffix, "K1.1"]},
        "first": None,
        "second": None,
        "risk": None,
    }


def response(data, counts=COUNTS):
    body = {"choices": [{"message": {"content": json.dumps(data)}}], "usage": counts}
    return BytesIO(json.dumps(body).encode())


def intercept(monkeypatch, func):
    monkeypatch.setattr(
        OpenerDirector, "open", lambda self, req, timeout: func(json.loads(req.data))
    )


def test_pair_is_billed_once_and_local_hits_never_change_ledger(db, monkeypatch):
    sent = []

    def serve(req):
        sent.append(req)
        parts = req["messages"][1]["content"]
        assert [p["type"] for p in parts] == ["text", "text", "image_url", "text", "image_url"]
        assert parts[1]["text"] != parts[3]["text"]
        assert "private-" not in parts[0]["text"] and "local-only.json" not in parts[0]["text"]
        data = json.loads(parts[0]["text"])
        assert next(iter(data)) == "rules"
        assert len([k for k in data["rules"] if k.startswith("K")]) == 5
        assert "F1a" in data["games"]["a"]["refs"] and "F1b" in data["games"]["b"]["refs"]
        return response({"a": answer("a"), "b": answer("b")})

    intercept(monkeypatch, serve)
    rows = learn.sessions(db)
    assert learn.distill(db, rows, "secret", run="one") == 4
    assert learn.distill(db, rows, "", run="cached") == 0
    assert len(sent) == 2
    assert not usage.calls(db, run="cached")
    billed = usage.calls(db, recording=1)
    assert len(billed) == 1 and billed[0]["match_ids"] == [1, 2]
    assert "secret" not in str(billed) and "阎魔" not in str(billed)
    assert usage.summarize(usage.calls(db))["total_tokens"] == 2500
    assert history.study(db, 1)["lesson"]["refs"]["F1"]["ms"] == 1100
    assert history.study(db, 2)["lesson"]["refs"]["F1"]["ms"] == 61100
    assert set(history.lessons(db)) == {1, 2, 3, 4}


def test_cross_match_reference_rejected_and_only_failed_game_retried(db, monkeypatch):
    rows = learn.sessions(db, recording=1)
    intercept(monkeypatch, lambda _: response({"a": answer("a"), "b": answer("a")}))
    with pytest.raises(ValueError, match="#2"):
        learn.distill(db, rows, "key", run="pair")
    assert set(history.lessons(db)) == {1}
    assert usage.calls(db)[0]["status"] == "partial"
    intercept(monkeypatch, lambda _: response(answer()))
    assert learn.distill(db, rows, "key", run="retry") == 1
    assert usage.calls(db, last=True)[0]["match_ids"] == [2]
    assert len(usage.calls(db, last=True)) == 1
    assert usage.summarize(usage.calls(db))["total_tokens"] == 2500


def test_no_key_leak_on_bad_generation_or_http_error(db, monkeypatch):
    rows = learn.sessions(db, ids=[1])
    intercept(monkeypatch, lambda _: response({"bad": "sensitive response"}))
    with pytest.raises(ValueError):
        learn.distill(db, rows, "secret")

    def gateway(_):
        raise HTTPError("test", 503, "failed", {}, BytesIO(b"no usage, sensitive text"))

    intercept(monkeypatch, gateway)
    with pytest.raises(coach.GatewayPaused):
        learn.distill(db, rows, "secret")
    records = usage.calls(db)
    assert [r["http_status"] for r in records] == [503, 200]
    assert "sensitive" not in str(records)
    assert usage.summarize(records)["total_tokens"] == 1250
    assert usage.summarize(records)["unknown"] == 1
    assert usage.summarize(records)["failed"] == 2
    assert not history.lessons(db)


def test_comparison_is_separate_and_counts_cache_miss_only(db, monkeypatch):
    intercept(monkeypatch, lambda _: response({"findings": []}))
    allrows = learn.sessions(db)
    group = compare.build(allrows)
    assert compare.explain(db, group, "key")["findings"] == {}
    assert compare.explain(db, group, "")["findings"] == {}
    assert len(usage.calls(db, recording=0)) == 1
    assert not usage.calls(db, recording=1)
    compare.explain(db, compare.build(allrows[:2]), "key")
    assert len(usage.calls(db, recording=1)) == 1
    assert usage.summarize(usage.calls(db))["total_tokens"] == 2500


def test_prices_do_not_double_count_cache_reasoning_or_images(db):
    usage.set_rates(db, coach.MODEL, "CNY", [6, 1, 20])
    rate = usage.rates(db, coach.MODEL)
    cost = usage.summarize([dict(usage.normalize(COUNTS), status="ok")], rate)
    assert cost["total_tokens"] == 1250 and cost["cached_tokens"] == 600
    assert cost["image_tokens"] == 330 and cost["reasoning_tokens"] == 85
    assert cost["estimated_cost"] == pytest.approx((400 * 6 + 600 + 250 * 20) / 1e6)
    missing = usage.normalize({"input_tokens": 100, "output_tokens": 30})
    assert missing["total_tokens"] == 130
    assert usage.cost(missing, rate) is None
    usage.set_rates(db, coach.MODEL, "CNY", [6, 6, 20])
    assert usage.cost(missing, usage.rates(db, coach.MODEL)) == pytest.approx(0.0012)
    usage.set_rates(db, coach.MODEL, "CNY", None)
    assert usage.rates(db, coach.MODEL) is None
    with pytest.raises(ValueError):
        usage.set_rates(db, coach.MODEL, "CNY", [-1, 0, 2])


def test_missing_usage_and_reported_zero_are_distinct(db, monkeypatch):
    intercept(monkeypatch, lambda _: response(answer(), None))
    learn.distill(db, learn.sessions(db, ids=[1]), "key")
    s = usage.summarize(usage.calls(db))
    assert s["unknown"] == 1 and s["total_tokens"] is None
    assert usage.normalize({"prompt_tokens": 0, "completion_tokens": 0})["total_tokens"] == 0
    assert (
        usage.normalize(
            {
                "input_tokens": 2,
                "output_tokens": 8,
                "output_tokens_details": {"reasoning_tokens": 6},
            }
        )["reasoning_tokens"]
        == 6
    )


def test_batches_preserve_source_mode_and_prefix(db):
    rows = learn.sessions(db)
    assert [[r["id"] for r in group] for group in learn.batches(rows, True)] == [[1, 2], [3, 4]]
    assert len(list(learn.batches(rows, False))) == 4
    rows[1]["mode"] = "BAN"
    rows[3]["ours"] = TEAM[::-1]
    assert len(list(learn.batches(rows, True))) == 4


def test_compaction_keeps_triggers_and_levels():
    desc = (
        "普攻 Lv2 伤害增加至105% Lv3 伤害增加至110% Lv4 伤害增加至115%，并有概率沉默 Lv5 攻击后推条"
    )
    rules = {"K1.1": {"unit": "阎魔", "skill": "测试", "text": desc, "cost": 2}}
    stripped = mechanics.compact(rules)["K1.1"]
    assert "105/110%" in stripped and "115%，并有概率沉默" in stripped
    assert "Lv5 攻击后推条" in stripped and rules["K1.1"]["text"] == desc
