"""将已存证据和模型推断分开展示。"""

from . import mechanics
from .coach import FIELDS


def timestamp(ms):
    seconds = ms // 1000
    return f"{seconds // 3600:02}:{seconds // 60 % 60:02}:{seconds % 60:02}.{ms % 1000 // 100}"


def note(row, study):
    opening = study["opening"]
    lesson = study["lesson"]
    parts = []
    if lesson:
        parts.append("开局建议 · 模型推断")
        for key, title in FIELDS.items():
            if key != "draft" and lesson[key]:
                parts.append(f"{title}　{lesson[key]['text']}　[{', '.join(lesson[key]['refs'])}]")
        if not lesson["goal"]:
            parts.append("依据不足，未生成可用建议。")
        if lesson["draft"]:
            item = lesson["draft"]
            parts.extend(
                [
                    "",
                    "对转写的解读 · 请对照原文",
                    item["text"] + "　[" + ", ".join(item["refs"]) + "]",
                ]
            )
        if lesson["events"]:
            parts.extend(["", "模型从画面读到的事件 · 待核实"])
            for event in lesson["events"]:
                parts.append(event["text"] + "　[" + ", ".join(event["refs"]) + "]")
    elif opening and not opening["frames"]:
        parts.append("未检测到开战画面，未发送模型。")
    else:
        parts.append("尚无模型提炼结果。")
    if opening:
        parts.extend(["", "行动条头像 · 首次稳定出现时间，不等同于实际出手顺序"])
        for i, actor in enumerate(opening["actors"], 1):
            side = actor["side"]
            name = row[("ours", "theirs")[side]][actor["slot"] - 1]
            parts.append(
                f"A{i}　{timestamp(actor['ms'])}　{('我方', '对手')[side]} · {name or '未知'}"
            )
    if lesson:
        parts.extend(["", "引用 · 原片时间点"])
        for key, ref in sorted(lesson["refs"].items(), key=lambda pair: pair[1]["ms"]):
            if not key.startswith("A"):
                label = "画面" if key.startswith("F") else "语音"
                parts.append(f"{key}　{timestamp(ref['ms'])}　{ref.get('text', label)}")
        if lesson.get("rules"):
            parts.extend(
                ["", "机制参考 · 社区快照 " + lesson["rules_version"] + "，等级和配置以实战为准"]
            )
            for key, rule in lesson["rules"].items():
                parts.append(f"{key}　{mechanics.detail(rule)}")
        elif "rules_version" not in lesson:
            parts.append("此为早期复盘，未使用机制资料。")
    return "\n".join(parts)


def transcript(study):
    return (
        "\n\n".join(
            f"S{i}　{timestamp(s['ms'])}　{s['text']}"
            for i, s in enumerate(study["transcript"] or [], 1)
        )
        or "没有可用转写。"
    )
