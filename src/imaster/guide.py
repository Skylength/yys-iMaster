"""从导图整理的分支只提示下一手，不参与样本统计。"""

from .vision import resource

RULES = resource("guide.json")


def hints(mode, bans, ours, theirs):
    depth = len(ours)
    if depth not in (3, 4) or len(theirs) != depth or not all(ours) or not all(theirs):
        return []
    if mode == "BAN":
        if not bans or len(bans) != 2 or not all(bans):
            return []
        banned = set(bans)
    elif mode == "NO_BAN":
        banned = set()
    else:
        return []
    if banned.intersection(ours) or banned.intersection(theirs):
        return []

    lines = []
    for rule in RULES:
        if "ban" in rule and rule["ban"] not in banned:
            continue
        if sorted(ours[:3]) != sorted(rule["ours"]) or sorted(theirs[:3]) != sorted(rule["theirs"]):
            continue
        if rule.get("third") and rule["third"] != theirs[2]:
            continue
        for route in rule["routes"]:
            if depth == 3:
                choices = route["fourth"]
            else:
                if ours[3] not in route["fourth"]:
                    continue
                if "against" in route and theirs[3] not in route["against"]:
                    continue
                choices = route.get("fifth", [])
            legal = [name for name in choices if name not in banned]
            if legal:
                lines.append(route.get("when", "") + " / ".join(legal))
    return list(dict.fromkeys(lines))
