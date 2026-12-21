from imaster.stats import recommend


def row(
    match_id,
    ours,
    theirs,
    result=None,
    mode="NO_BAN",
    bans=None,
):
    return {
        "id": match_id,
        "mode": mode,
        "bans": [None, None] if bans is None else bans,
        "ours": ours,
        "theirs": theirs,
        "result": result,
    }


def test_rejects_invalid_queries():
    rows = [row(1, ["A", "B", "C", "D", "E"], ["F", "G", "H", "I", "J"])]
    assert recommend(rows, "UNKNOWN", [None, None], [], []) == []
    assert recommend(rows, "BAN", [None, "F"], [], []) == []
    assert recommend(rows, "BAN", ["A"], [], []) == []
    assert recommend(rows, "NO_BAN", [None, None], ["A"], []) == []
    assert recommend(rows, "NO_BAN", [None, None], ["A", None], ["F", "G"]) == []
    assert (
        recommend(
            rows, "NO_BAN", [None, None], ["A", "B", "C", "D", "E"], ["F", "G", "H", "I", "J"]
        )
        == []
    )


def test_exact_candidates_and_dictionary_fields():
    rows = [
        row(10, ["A", "B", "X", "C", "D"], ["F", "G", "Y", "H", "I"], "win"),
        row(11, ["A", "B", "X", "C", "D"], ["F", "G", "Z", "H", "I"], "loss"),
        row(12, ["A", "B", "W", "C", "D"], ["F", "G", "Z", "H", "I"], None),
        row(13, ["A", "B", "X", "C", "D"], ["F", "G", None, "H", "I"], "loss"),
    ]
    result = recommend(rows, "NO_BAN", [None, None], ["A", "B"], ["F", "G"])
    assert [g["kind"] for g in result] == ["exact"]
    group = result[0]
    assert group["ours"] == [
        {
            "name": "X",
            "count": 3,
            "total": 4,
            "wins": 1,
            "known": 3,
            "ids": [10, 11, 13],
        },
        {
            "name": "W",
            "count": 1,
            "total": 4,
            "wins": 0,
            "known": 0,
            "ids": [12],
        },
    ]
    assert group["theirs"] == [
        {
            "name": "Z",
            "count": 2,
            "total": 3,
            "wins": 1,
            "known": 1,
            "ids": [11, 12],
        },
        {
            "name": "Y",
            "count": 1,
            "total": 3,
            "wins": 0,
            "known": 1,
            "ids": [10],
        },
    ]


def test_unordered_group_only_when_exact_under_two_and_not_mixed():
    exact = row(1, ["A", "B", "X", "C", "D"], ["F", "G", "Y", "H", "I"], "win")
    reordered = row(2, ["B", "A", "Z", "C", "D"], ["G", "F", "Y", "H", "I"], "loss")
    wrong_side = row(3, ["A", "B", "Z", "C", "D"], ["G", "H", "Y", "H", "I"], "win")
    result = recommend(
        [exact, reordered, wrong_side], "NO_BAN", [None, None], ["A", "B"], ["F", "G"]
    )
    assert [g["kind"] for g in result] == ["exact", "unordered"]
    assert result[0]["ours"][0]["name"] == "X"
    assert result[1]["ours"][0]["name"] == "Z"
    assert result[1]["ours"][0]["ids"] == [2]
    assert result[1]["ours"][0]["total"] == 1


def test_no_unordered_group_when_two_exact_matches():
    rows = [
        row(1, ["A", "B", "X", "C", "D"], ["F", "G", "Y", "H", "I"]),
        row(2, ["A", "B", "Z", "C", "D"], ["F", "G", "Y", "H", "I"]),
        row(3, ["B", "A", "W", "C", "D"], ["G", "F", "Y", "H", "I"]),
    ]
    result = recommend(rows, "NO_BAN", [None, None], ["A", "B"], ["F", "G"])
    assert [g["kind"] for g in result] == ["exact"]
    assert [c["name"] for c in result[0]["ours"]] == ["X", "Z"]


def test_ban_matching_filtering_and_selected_names_allowed():
    rows = [
        row(
            1,
            ["A", "A", "B", "C", "D"],
            ["F", "F", "A", "H", "I"],
            "win",
            mode="BAN",
            bans=["B", "E"],
        ),
        row(
            2,
            ["A", "A", "A", "C", "D"],
            ["F", "F", "A", "H", "I"],
            "loss",
            mode="BAN",
            bans=["B", "E"],
        ),
        row(
            3,
            ["A", "A", "B", "C", "D"],
            ["F", "F", "A", "H", "I"],
            "win",
            mode="NO_BAN",
        ),
        row(
            4,
            ["A", "A", "B", "C", "D"],
            ["F", "F", "A", "H", "I"],
            "win",
            mode="UNKNOWN",
        ),
        row(
            5,
            ["A", "A", "B", "C", "D"],
            ["F", "F", "A", "H", "I"],
            "win",
            mode="BAN",
            bans=["E", "B"],
        ),
    ]
    result = recommend(rows, "BAN", ["B", "E"], ["A", "A"], ["F", "F"])
    assert [g["kind"] for g in result] == ["exact"]
    group = result[0]
    assert [c["name"] for c in group["ours"]] == ["A"]
    assert [c["name"] for c in group["theirs"]] == ["A"]
    # 不可能上阵的 B 不应占用一条有效样本，另一侧两手都有效。
    assert group["ours"][0]["total"] == 1
    assert group["theirs"][0]["total"] == 2
    assert group["theirs"][0]["wins"] == 1


def test_unknown_mode_row_not_matched_and_no_ban_ignores_bans():
    rows = [
        row(1, ["A", "X"], ["F", "Y"], "win", mode="NO_BAN", bans=["B", "E"]),
        row(2, ["A", "Z"], ["F", "W"], "loss", mode="UNKNOWN"),
    ]
    result = recommend(rows, "NO_BAN", [None, None], ["A"], ["F"])
    group = result[0]
    assert group["ours"][0]["name"] == "X"
    assert [c["name"] for c in group["theirs"]] == ["Y"]


def test_missing_prefix_and_future_picks_do_not_create_samples():
    rows = [
        row(1, ["A", None, "X", "C", "D"], ["F", "G", "Y", "H", "I"]),
        row(2, ["A", "B", None, None, None], ["F", "G", None, None, None]),
        row(3, ["A", "B", "A", "C", "D"], ["F", "G", "A", "H", "I"]),
    ]
    result = recommend(rows, "NO_BAN", [None, None], ["A", "B"], ["F", "G"])
    assert [g["kind"] for g in result] == ["exact"]
    group = result[0]
    assert group["ours"][0]["name"] == "A"
    assert group["ours"][0]["total"] == 1
    assert group["theirs"][0]["name"] == "A"


def test_groups_without_any_next_pick_are_omitted():
    rows = [
        row(1, ["A", None, None, None, None], ["F", None, None, None, None]),
    ]
    assert recommend(rows, "NO_BAN", [None, None], ["A"], ["F"]) == []
