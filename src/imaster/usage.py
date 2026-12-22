"""只存请求归属和网关用量。缓存输入和推理是分项，不另加到总量。"""

import json
import math
from collections import defaultdict
from dataclasses import dataclass
from uuid import uuid4


def new_run():
    return uuid4().hex


@dataclass
class Call:
    run: str
    stage: str
    model: str
    recording_id: int | None
    match_ids: tuple = ()
    http_status: int | None = None
    counts: dict | None = None

    def receive(self, body):
        if isinstance(body, dict):
            self.counts = normalize(body.get("usage"))

    def save(self, db, status):
        if self.http_status is None:
            return  # 在本机准备输入时终止，尚未发起请求
        counts = self.counts or {}
        with db:
            db.execute(
                """INSERT INTO model_calls
                (run,stage,model,recording_id,match_ids,status,http_status,
                input_tokens,output_tokens,total_tokens,cached_tokens,reasoning_tokens,image_tokens)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    self.run,
                    self.stage,
                    self.model,
                    self.recording_id,
                    json.dumps(self.match_ids),
                    status,
                    self.http_status or None,
                    *(counts.get(k) for k in METRICS),
                ),
            )


METRICS = (
    "input_tokens",
    "output_tokens",
    "total_tokens",
    "cached_tokens",
    "reasoning_tokens",
    "image_tokens",
)


def normalize(raw):
    if not isinstance(raw, dict):
        return {}

    def number(obj, *names):
        if isinstance(obj, dict):
            for k in names:
                val = obj.get(k)
                if type(val) is int and val >= 0:
                    return val
        return None

    inp = number(raw, "prompt_tokens", "input_tokens")
    out = number(raw, "completion_tokens", "output_tokens")
    total = number(raw, "total_tokens")
    if total is None and inp is not None and out is not None:
        total = inp + out
    prompt = raw.get("prompt_tokens_details") or raw.get("input_tokens_details")
    completion = raw.get("completion_tokens_details") or raw.get("output_tokens_details")
    return dict(
        zip(
            METRICS,
            (
                inp,
                out,
                total,
                number(prompt, "cached_tokens"),
                number(completion, "reasoning_tokens"),
                number(prompt, "image_tokens"),
            ),
        )
    )


def set_rates(db, model, currency, prices):
    if not prices:
        with db:
            db.execute("DELETE FROM model_rates WHERE model=?", (model,))
        return
    currency = currency.strip().upper()
    if (
        not currency
        or len(currency) > 8
        or len(prices) != 3
        or any(not math.isfinite(p) or p < 0 for p in prices)
    ):
        raise ValueError("请填写币种和三个非负单价")
    with db:
        db.execute(
            "INSERT OR REPLACE INTO model_rates VALUES (?,?,?,?,?)", (model, currency, *prices)
        )


def rates(db, model):
    row = db.execute("SELECT * FROM model_rates WHERE model=?", (model,)).fetchone()
    return dict(row) if row else None


def cost(call, rate):
    if not rate or call.get("model", rate["model"]) != rate["model"]:
        return None
    inp, out, cached = call["input_tokens"], call["output_tokens"], call["cached_tokens"]
    if inp is None or out is None:
        return None
    if rate["input_rate"] == rate["cached_rate"]:
        cached = 0
    if cached is None or cached > inp:
        return None
    return (
        (inp - cached) * rate["input_rate"]
        + cached * rate["cached_rate"]
        + out * rate["output_rate"]
    ) / 1_000_000


def calls(db, *, recording=None, run=None, last=False):
    where = []
    args = []
    if recording is not None:
        where.append("recording_id IS ?")
        args.append(recording or None)
    if last:
        sql = "SELECT run FROM model_calls"
        if where:
            sql += " WHERE " + " AND ".join(where)
        latest = db.execute(sql + " ORDER BY id DESC LIMIT 1", args).fetchone()
        if not latest:
            return []
        run = latest[0]
    if run is not None:
        where.append("run=?")
        args.append(run)
    sql = "SELECT * FROM model_calls"
    if where:
        sql += " WHERE " + " AND ".join(where)
    result = []
    for row in db.execute(sql + " ORDER BY id DESC", args):
        item = dict(row)
        item["match_ids"] = json.loads(item["match_ids"])
        result.append(item)
    return result


def summarize(items, rate=None):
    totals = {
        k: sum(v) if (v := [c[k] for c in items if c[k] is not None]) else None for k in METRICS
    }
    amounts = [v for c in items if (v := cost(c, rate)) is not None]
    return {
        "requests": len(items),
        "failed": sum(c["status"] != "ok" for c in items),
        "unknown": sum(c["total_tokens"] is None for c in items),
        "reported": {k: sum(c[k] is not None for c in items) for k in METRICS},
        **totals,
        "estimated_cost": sum(amounts) if amounts else None,
        "priced": len(amounts),
        "currency": rate["currency"] if rate else None,
    }


def fmt(value):
    return f"{value:,}" if value is not None else "—"


def line(s):
    if not s["requests"]:
        return "未发起模型请求"
    text = f"{s['requests']} 次请求"
    if s["total_tokens"] is not None:
        text += f" · 已知 {fmt(s['total_tokens'])} Token"
    if s["unknown"]:
        text += f" · {s['unknown']} 次用量未知"
    if s["failed"]:
        text += f" · {s['failed']} 次失败或部分成功"
    if s["estimated_cost"] is not None:
        text += f" · 预估 {s['estimated_cost']:.6f} {s['currency']}"
        if s["priced"] < s["requests"]:
            text += f"（仅 {s['priced']} 次可计价）"
    return text


def brief(db, model, run):
    return "本次 " + line(summarize(calls(db, run=run), rates(db, model)))


def describe(items, rate=None):
    if not items:
        return "尚无请求记录。统计从此版本开始，之前的复盘没有用量数据。"
    s = summarize(items, rate)
    result = [line(s)]
    labels = ["输入", "输出", "总计", "缓存输入", "推理", "图片输入"]
    for k, label in zip(METRICS, labels):
        result.append(f"{label}　{fmt(s[k])}　（{s['reported'][k]}/{len(items)} 次有数据）")
    result.append("缓存和图片属于输入，推理属于输出。缺报项以 — 表示。")
    if not rate:
        result.append("未设置价格，仅统计 Token。")
    elif s["priced"] < len(items):
        result.append("缺少输入、输出或分档计价所需的缓存数，未计入预估金额。")
    groups = defaultdict(list)
    for c in items:
        groups[c["recording_id"], c["stage"]].append(c)
    result.extend(["", "按录像和用途"])
    for (rid, stage), group in groups.items():
        source = f"录像 #{rid}" if rid else "多份录像"
        result.append(f"{source} · {stage}　" + line(summarize(group, rate)))
    result.extend(["", "最近请求（UTC） · 局次 · 状态 · 输入 / 输出 / 总计 · 缓存 / 推理"])
    for c in items[:100]:
        ids = "、".join(f"#{mid}" for mid in c["match_ids"]) or "跨局"
        status = {"ok": "完成", "partial": "部分成功", "failed": "失败"}[c["status"]]
        metrics = " / ".join(fmt(c[k]) for k in METRICS[:3])
        result.append(
            f"{c['created_at']}　{ids}　{status} {c['http_status'] or ''}　{metrics}　·　{fmt(c['cached_tokens'])} / {fmt(c['reasoning_tokens'])}"
        )
    return "\n".join(result)
