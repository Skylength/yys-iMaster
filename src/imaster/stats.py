"""Pure Python statistics for draft recommendations."""


def _candidates(rows, index, banned, side):
    total = 0
    by_name = {}
    for row in rows:
        name = row[side][index]
        if name is None or name in banned:
            continue
        total += 1
        item = by_name.get(name)
        if item is None:
            item = {
                "name": name,
                "count": 0,
                "total": 0,
                "wins": 0,
                "known": 0,
                "ids": [],
            }
            by_name[name] = item
        item["count"] += 1
        item["ids"].append(row["id"])
        result = row["result"]
        if result is not None:
            item["known"] += 1
            if (result == "win") == (side == "ours"):
                item["wins"] += 1

    candidates = []
    for item in by_name.values():
        item["total"] = total
        item["ids"].sort()
        candidates.append(item)
    candidates.sort(key=lambda item: (-item["count"], item["name"]))
    return candidates


def _group(kind, rows, index, banned):
    ours = _candidates(rows, index, banned, "ours")
    theirs = _candidates(rows, index, banned, "theirs")
    if not ours and not theirs:
        return None
    return {"kind": kind, "ours": ours, "theirs": theirs}


def recommend(rows, mode, bans, ours, theirs):
    if mode not in ("BAN", "NO_BAN"):
        return []
    depth = len(ours)
    if depth != len(theirs) or depth >= 5:
        return []
    if any(name is None for name in ours) or any(name is None for name in theirs):
        return []

    if mode == "BAN":
        if bans is None or len(bans) != 2 or bans[0] is None or bans[1] is None:
            return []
        query_bans = (bans[0], bans[1])
        banned = {bans[0], bans[1]}
        if banned.intersection(ours) or banned.intersection(theirs):
            return []
    else:
        query_bans = None
        banned = set()

    query_ours = tuple(ours)
    query_theirs = tuple(theirs)
    sorted_ours = sorted(query_ours)
    sorted_theirs = sorted(query_theirs)

    exact_rows = []
    unordered_rows = []
    other_bans = []
    for row in rows:
        if row["mode"] != mode:
            continue
        if mode == "BAN" and (len(row["bans"]) != 2 or not all(row["bans"])):
            continue
        same_bans = mode != "BAN" or tuple(row["bans"]) == query_bans
        if not same_bans and depth < 3:
            continue
        row_ours = tuple(row["ours"][:depth])
        row_theirs = tuple(row["theirs"][:depth])
        if not any(
            len(row[side]) > depth and row[side][depth] and row[side][depth] not in banned
            for side in ("ours", "theirs")
        ):
            continue
        if len(row_ours) != depth or len(row_theirs) != depth:
            continue
        if any(name is None for name in row_ours) or any(name is None for name in row_theirs):
            continue
        if depth >= 3:
            # 三手亮齐按双方已亮组合匹配，保留重复式神。第四手亮齐也要匹配它。
            if sorted(row_ours) == sorted_ours and sorted(row_theirs) == sorted_theirs:
                (unordered_rows if same_bans else other_bans).append(row)
        elif row_ours == query_ours and row_theirs == query_theirs:
            exact_rows.append(row)
        elif sorted(row_ours) == sorted_ours and sorted(row_theirs) == sorted_theirs:
            unordered_rows.append(row)

    if depth >= 3:
        group = _group("lineup", unordered_rows, depth, banned) or _group(
            "other_bans", other_bans, depth, banned
        )
        return [group] if group else []

    groups = []
    exact_group = _group("exact", exact_rows, depth, banned)
    if exact_group is not None:
        groups.append(exact_group)
    if len(exact_rows) < 2:
        unordered_group = _group("unordered", unordered_rows, depth, banned)
        if unordered_group is not None:
            groups.append(unordered_group)
    return groups
