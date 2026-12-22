"""按需缓存社区资料。每次只向模型提供本局式神和被提到的御魂。"""

import hashlib
import json
import re
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen

from . import history, vision

GUIDE = "Free-swallow1/dsh-onmyoji-guide/9ec39e80358495aeb126e8bd2d19c65e43ae1e7b"
ROSTER = "Siterow/onmyoji-roster/ca26da15d7bd4c3e15db01acee65ed786a320c70"
TIMELINE = "sdsdsssssdsd/onmyoji-guessing-sim/1b7cd5603960ffb31b2140c5efb252b1778a70e4"
FILES = {
    "characters.json": (GUIDE, "e63ed004ec426ad3ee4f1194264e669790b914f9dc4f4a9c40f6d231ec7cf0e9"),
    "souls.json": (GUIDE, "7a81370bfb47ce7a82943f8ccec0d7d2b01d694a5602344fb3f4fa7d63104c3f"),
    "scraped.json": (ROSTER, "b98f4c00ea777957a8c60c6c87a70a1678499d1f4c7913d0681d1a6655f34e5e"),
}
# 对照资料中的行动条、命中抵抗、控制条目。没有面板时仅说明条件。
GENERAL = {
    "G1": (
        "行动条",
        "无额外行动和推拉等干预时，剩余时间与剩余路程除以当前速度成正比。锁条限制推拉，不等于停止自然推进。先机、额外回合、改速和同速均需单独核实。",
    ),
    "G2": (
        "效果命中",
        "仅对于适用常规命中判定的基础概率，可参考 min(1,基础概率×(1+效果命中)/(1+效果抵抗))。没有实际面板不推算数值，免疫、必定生效和特殊判定另看技能。",
    ),
    "G3": (
        "控制与印记",
        "施加、抵抗、免疫、驱散与解除分开判断。印记和控制以技能、词条的具体说明为准，选中标志不能证明命中。",
    ),
    "G4": (
        "鬼火",
        "标注消耗是技能资料值。减耗、被动和鬼火增减会改变现场数值，单凭消耗差不能认定施法。",
    ),
}
VERSION = hashlib.sha256(json.dumps([FILES, TIMELINE, GENERAL, 1]).encode()).hexdigest()[:12]
CACHE = history.DEFAULT_DB.parent / "knowledge" / VERSION


def read_source(name):
    repo, digest = FILES[name]
    path = CACHE / name
    if path.exists():
        raw = path.read_bytes()
    else:
        url = f"https://raw.githubusercontent.com/{repo}/data/{name}"
        with urlopen(url, timeout=30) as response:
            raw = response.read()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError(f"机制资料校验失败，请检查 {path}")
    if not path.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=CACHE) as folder:
            tmp = Path(folder) / name
            tmp.write_bytes(raw)
            tmp.replace(path)
    return json.loads(raw)


def clean(s):
    return " ".join(re.sub(r"<[^>]*>|\[extra_|\]", "", s or "").split())


def skill(rule):
    parts = [clean(rule.get("desc") or rule.get("description"))]
    for item in rule.get("upgrades") or []:
        upgrade = f"Lv{item['level']} {item['effect']}" if isinstance(item, dict) else item
        parts.append(clean(upgrade))
    for item in rule.get("buffs") or []:
        if item.get("buffDesc"):
            parts.append(f"{item['name']}：{clean(item['buffDesc'])}")
    for item in rule.get("mechanics") or []:
        if item.get("definition"):
            parts.append(f"{item['term']}：{clean(item['definition'])}")
    return {"skill": rule["name"], "cost": rule.get("cost"), "text": " ".join(parts)}


@lru_cache(maxsize=1)
def library():
    units = {}
    for filename in ("characters.json", "scraped.json"):
        data = read_source(filename)
        for entry in data if isinstance(data, list) else data["included"]:
            name = entry["name"]
            if name not in vision.ROSTER or name in units:
                continue
            if filename == "characters.json" and str(entry["id"]) != history.unit(name):
                raise ValueError(f"式神身份冲突：{name}")
            units[name] = [
                dict(skill(s), unit=name, source=filename)
                for s in entry["skills"]
                if s.get("desc") or s.get("description")
            ]
    souls = {s["name"]: clean(s["desc"]) for s in read_source("souls.json") if s["type"] == "御魂"}
    return units, souls


def context(names, speech=()):
    units, souls = library()
    out = {
        k: {"name": title, "text": note, "source": "timeline.ts" if k == "G1" else "mechanics.md"}
        for k, (title, note) in GENERAL.items()
    }
    for i, name in enumerate(dict.fromkeys(names), 1):
        for n, sk in enumerate(units.get(name, ()), 1):
            out[f"K{i}.{n}"] = sk
    for title, desc in souls.items():
        if any(title in line for line in speech):
            out[f"Y{len(out)}"] = {"name": title, "source": "souls.json", "text": desc}
    return out


def citation(rule):
    if "unit" in rule:
        return f"{rule['unit']} · {rule['skill']}（基础消耗 {rule['cost']}）"
    return rule["name"]


def detail(rule):
    """共享经验库只保留机制出处，本地提炼的复盘还可展示原文。"""
    return citation(rule) + "　" + (rule["text"] or rule["source"])


# 连续升级只有增伤倍率变化时合并数值。凡是附带条件、控制效果或触发概率的升级保留原文。
DAMAGE_STEPS = re.compile(r"(?:Lv\d+ 伤害增加至\d+% ){1,}Lv\d+ 伤害增加至\d+%(?= Lv|$)")


def _merge_damage(match):
    steps = re.findall(r"Lv(\d+) 伤害增加至(\d+)%", match[0])
    return (
        "Lv" + "/".join(k for k, _ in steps) + " 伤害增加至" + "/".join(v for _, v in steps) + "%"
    )


def compact(rules):
    """只压缩线上请求。本地复盘仍使用原始编号、出处和完整说明。"""
    wire = {}
    for token, rule in rules.items():
        if "unit" in rule:
            label = f"{rule['unit']}·{rule['skill']}({rule['cost']}火)"
        else:
            label = rule["name"]
        wire[token] = label + " " + DAMAGE_STEPS.sub(_merge_damage, rule["text"])
    return wire
