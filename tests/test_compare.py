import copy
import json

import pytest

from imaster import coach, compare, history, mechanics

OURS = ["甲", "乙"]
OTHER = ["丙", "丁"]


def row(mid, third, source=1, bans=None, opponent=None, patch=""):
    return {
        "id": mid,
        "recording_id": source,
        "patch": patch,
        "ours": [*OURS, third, "后续我方", None],
        "theirs": [*(opponent or OTHER), "未亮对手", None, None],
        "result": "win",
        "mode": "BAN" if bans else "NO_BAN",
        "bans": bans or [None, None],
    }


def test_third_hand_includes_other_choices_and_ignores_future():
    rows = [row(1, "羊"), row(2, "凤"), row(3, "鲸"), row(4, None)]
    original = compare.build(rows, OURS, ["羊", "凤"])
    for sample in rows:
        sample["result"] = "loss"
        sample["theirs"][2:] = [None, None, None]
        sample["ours"][4] = "第四五手缺失也可用"
    changed = compare.build(rows[::-1], OURS, ["凤", "羊"])
    assert compare.fingerprint(original) == compare.fingerprint(changed)
    assert compare.counts(changed["groups"]["D1"]["samples"]) == {"羊": 1, "凤": 1, "鲸": 1}
    assert "后续我方" not in str(changed)
    assert len(compare.prompt_groups(original)) == 1


def test_eligibility_and_conditions_are_isolated():
    rows = [
        row(1, "羊"),
        row(2, "凤", opponent=OTHER[::-1]),
        row(3, "凤", bans=["雨", "云"]),
        row(4, "羊", bans=["云", "雨"]),
        row(5, "羊", patch="later"),
        row(6, "羊", bans=["雨", "凤"]),
        row(7, "凤", bans=["云", "凤"]),
        row(8, "羊", bans=["云", None]),
        dict(row(9, "凤"), mode="UNKNOWN"),
    ]
    r = compare.build(rows)
    assert sum(len(g["samples"]) for g in r["groups"].values()) == 6
    assert len(r["groups"]) == 3
    groups = compare.prompt_groups(r)
    ban = next(g for g in groups.values() if g["mode"] == "BAN")
    assert [c["bans"] for c in ban["conditions"]] == [["雨", "云"], ["云", "雨"]]
    assert "候选被禁" in compare.describe(r)
    assert (
        compare.hint(r, None, {"mode": "BAN", "bans": ["云", "雨"], "ours": OURS, "theirs": OTHER})
        == ""
    )
    assert (
        compare.hint(
            r, None, {"mode": "NO_BAN", "bans": [None, None], "ours": OURS, "theirs": OTHER}
        )
        == ""
    )


def test_conflicting_sources_block_directional_advice():
    rows = [row(1, "羊", 1), row(2, "羊", 1), row(3, "凤", 2)]
    r = compare.build(rows)
    a = {"findings": {"D1": {"why": "不应展示", "limit": "例外"}}}
    state = {"mode": "NO_BAN", "bans": [None, None], "ours": OURS, "theirs": OTHER}
    hint = compare.hint(r, a, state)
    assert "来源分歧" in hint and "不应展示" not in hint
    assert not compare.hint(r, a, dict(state, theirs=OURS))
    assert not compare.hint(r, a, dict(state, ours=OURS[::-1]))
    same_source = compare.build([dict(x, recording_id=1) for x in rows])
    assert "机制假设" in compare.hint(same_source, a, state)


def test_cross_study_only_sends_aggregates_and_checks_refs(monkeypatch, tmp_path):
    rows = [
        row(133, "羊"),
        row(144, "凤"),
        row(166, "羊", opponent=["海", "水"]),
        row(167, "凤", opponent=["海", "水"]),
    ]
    r = compare.build(rows)
    rules = {
        k: {"unit": n, "skill": "测试技能", "cost": 0, "text": "内容"}
        for k, n in [("K1", "羊"), ("K2", "丙"), ("K3", "海")]
    }
    monkeypatch.setattr(mechanics, "context", lambda names: rules)
    calls = []

    def model(system, payload, key, **kwargs):
        calls.append(1)
        content = json.dumps(payload, ensure_ascii=False)
        assert all(
            s not in content for s in ["133", "未亮对手", "后续我方", "result", "path", "voice"]
        )
        return {
            "findings": [
                {"group": k, "refs": refs, "why": "可考虑", "limit": "有反例"}
                for k, refs in [
                    ("D1", ["K1", "K2"]),
                    ("D2", ["K1", "K2"]),
                    ("D3", ["K3"]),
                    ("D1", ["K999"]),
                ]
            ]
        }

    monkeypatch.setattr(coach, "complete", model)
    with history.library(tmp_path / "cache.sqlite3") as d:
        saved = compare.explain(d, r, "key")
        assert list(saved["findings"]) == ["D1"]
        assert compare.explain(d, r, "") == saved
        assert len(calls) == 1
        modified = copy.deepcopy(rows)
        modified[0]["ours"][2] = "凤"
        assert compare.cached(d, compare.build(modified)) is None
        monkeypatch.setattr(mechanics, "VERSION", "next")
        assert compare.cached(d, r) is None


def test_local_rules_are_selected_and_level_effects_are_conditional(monkeypatch):
    skill = mechanics.skill(
        {
            "name": "变阵",
            "cost": 2,
            "desc": "测试",
            "upgrades": [{"level": 5, "effect": "概率增加"}],
            "buffs": [{"name": "印记", "buffDesc": "附加条件"}],
        }
    )
    assert "Lv5" in skill["text"] and "印记" in skill["text"]

    def book():
        return {"甲": [dict(skill, unit="甲")], "未选式神": [dict(skill, unit="未选式神")]}, {
            "蚌精": "护盾",
            "返魂香": "控制",
        }

    monkeypatch.setattr(mechanics, "library", book)
    refs = mechanics.context(["甲", "甲"], ["对面有蚌精吗"])
    assert [k for k in refs if k.startswith("K")] == ["K1.1"]
    assert [x["name"] for k, x in refs.items() if k.startswith("Y")] == ["蚌精"]
    assert "未选式神" not in str(refs)


def test_corrupt_catalog_is_not_loaded(tmp_path, monkeypatch):
    monkeypatch.setattr(mechanics, "CACHE", tmp_path)
    (tmp_path / "characters.json").write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError, match="校验失败"):
        mechanics.read_source("characters.json")
