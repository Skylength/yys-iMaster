import shutil
from itertools import permutations
from pathlib import Path

from imaster import guide, history, stats
from imaster.vision import ROSTER

ZEN = ["禅心云外镜", "鬼王酒吞童子"]
PHOENIX = [*ZEN, "百羽凤凰火"]
TRIO = ["葛叶", "思金神", "笼梦祸津神"]


def test_all_six_orders_pool_the_same_games(tmp_path):
    source = Path(__file__).parents[1] / "samples" / "experience.sqlite3"
    with history.library(shutil.copyfile(source, tmp_path / "test.sqlite3")) as db:
        rows = history.games(db)
    for ours in permutations(PHOENIX):
        for theirs in permutations(TRIO):
            groups = stats.recommend(rows, "BAN", ["神无月", "神酿星熊童子"], ours, theirs)
            assert len(groups) == 1 and groups[0]["kind"] == "lineup"
            assert {x["name"]: x["ids"] for x in groups[0]["ours"]} == {
                "鬼金羊": [25, 72, 85, 88],
                "阎魔": [99, 113, 138, 146, 180, 222],
                "大夜摩天阎魔": [77],
            }


def test_other_bans_exclude_unavailable_picks_and_no_ban():
    row = {
        "id": 1,
        "mode": "BAN",
        "bans": ["X", "Y"],
        "result": None,
        "ours": PHOENIX + ["阎魔"],
        "theirs": TRIO + ["鬼金羊"],
    }
    rows = [row, dict(row, id=2, mode="NO_BAN", bans=[None, None])]
    (group,) = stats.recommend(rows, "BAN", ["阎魔", "Y"], PHOENIX, TRIO)
    assert group["kind"] == "other_bans"
    assert not group["ours"] and group["theirs"][0]["ids"] == [1]
    assert not stats.recommend(rows, "BAN", ["阎魔", "鬼金羊"], PHOENIX, TRIO)


def test_map_uses_only_visible_conditions():
    ours = ["不知火", "封阳君", "百羽凤凰火"]
    for trio in permutations(TRIO):
        assert guide.hints("BAN", ["鬼王酒吞童子", "神无月"], ours, list(trio)) == ["蝉冰雪女"]
    assert not guide.hints("NO_BAN", None, ours, TRIO)
    assert not guide.hints("BAN", ["鬼王酒吞童子", "蝉冰雪女"], ours, TRIO)
    assert not guide.hints("BAN", ["鬼王酒吞童子", None], ours, TRIO)
    assert not guide.hints("BAN", ["鬼王酒吞童子", "神无月"], PHOENIX, TRIO)
    mirror = guide.hints("NO_BAN", None, ZEN + ["鬼金羊"], ZEN + ["葛叶"])
    assert len(mirror) == 2 and all("葛叶" in option for option in mirror)
    stone = TRIO[1:] + ["石长姬"]
    assert guide.hints("NO_BAN", None, PHOENIX, stone) == ["蝉冰雪女"]
    assert not guide.hints("NO_BAN", None, PHOENIX, stone[::-1])
    assert guide.hints("NO_BAN", None, PHOENIX + ["蝉冰雪女"], stone + ["龙珏"]) == ["泷"]
    assert not guide.hints("NO_BAN", None, PHOENIX + ["阎魔"], stone + ["龙珏"])


def test_map_names_resolve():
    for rule in guide.RULES:
        assert set(rule["ours"] + rule["theirs"]) <= ROSTER.keys()
        for route in rule["routes"]:
            for key in ("fourth", "against", "fifth"):
                assert set(route.get(key, [])) <= ROSTER.keys()
