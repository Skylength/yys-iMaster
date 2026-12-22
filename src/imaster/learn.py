"""离线复用已解析的翻牌记录。每个阶段单独入库，可从断点继续。"""

from concurrent.futures import ThreadPoolExecutor, as_completed
from itertools import pairwise
from pathlib import Path

from . import capture, coach, history, mechanics, speech, usage


def sessions(db, ids=None, recording=None):
    """选局前先定边界。未见结算时 end_ms 常是翻牌末帧，取下一局开头封口。"""
    games = []
    for source in history.sources(db):
        if source["status"] != "done" or (recording is not None and source["id"] != recording):
            continue
        rows = sorted(history.games(db, source["id"]), key=lambda g: g["seq"])
        for row, next_row in pairwise([*rows, {"start_ms": source["duration_ms"]}]):
            if ids is not None and row["id"] not in ids:
                continue
            if not history.ready(row):
                continue
            stop = next_row["start_ms"]
            if row["result"] is not None:
                stop = min(stop, row["end_ms"])
            row.update(stop_ms=stop, digest=source["digest"])
            games.append(row)
    return games


def extract(db, rows, *, audio=True, video=True, progress=print, cancelled=lambda: False):
    asr = None
    checked = set()
    for i, row in enumerate(rows, 1):
        if cancelled():
            return
        mid = row["id"]
        saved = history.study(db, mid)
        need_audio = audio and saved.get("transcript") is None
        need_visual = video and saved.get("opening") is None
        if not (need_audio or need_visual):
            continue
        path = Path(row["path"])
        if path not in checked:
            progress(f"校验原片 · {path.name}")
            if capture.fingerprint(path) != row["digest"]:
                raise ValueError(f"{path.name} 与导入的录像不一致，请先重新导入原片")
            checked.add(path)
        prefix = f"{i}/{len(rows)} · #{mid}"
        if need_audio:
            if asr is None:
                progress("准备本地语音模型…")
                speech.install()
                asr = speech.Transcriber()
            progress(prefix + " · 转写本局音轨")
            lines = asr.transcribe(path, row["start_ms"], row["stop_ms"])
            history.save_transcript(db, mid, lines)
        if need_visual and not cancelled():
            from . import opening

            progress(prefix + " · 识别开局行动条")
            anchor = db.execute(
                "SELECT MAX(ms) FROM observations WHERE match_id=? AND slot=5", (mid,)
            ).fetchone()[0]
            data, sheet = opening.observe(path, anchor or row["start_ms"], row["stop_ms"])
            history.save_opening(db, mid, data, sheet)


def batches(rows, paired):
    """只在同录像、同模式和相同我方前两手里配对，优先共享更多式神。"""
    grouped = {}
    for row in rows:
        group = (row["recording_id"], row["mode"], *row["ours"][:2])
        grouped.setdefault(group, []).append(row)
    for pending in grouped.values():
        while pending:
            row = pending.pop(0)
            if paired and pending:
                names = set(row["ours"] + row["theirs"])

                def overlap(other, known=names):
                    return len(known.intersection(other["ours"] + other["theirs"]))

                closest = max(pending, key=overlap)
                if overlap(closest) >= 4:
                    pending.remove(closest)
                    yield [row, closest]
                    continue
            yield [row]


def _run(cases, key, call):
    if len(cases) == 2:
        return coach.analyze_pair(cases, key, call=call)
    row, study = cases[0]
    return {row["id"]: coach.analyze(row, study, key, call=call)}


def distill(
    db, rows, key, *, upgrade=False, paired=True, run=None, progress=print, cancelled=lambda: False
):
    """逐局排除本地缓存与缺画面对局，同一请求只记一次用量。"""
    run = run or usage.new_run()
    saved = history.lessons(db)
    available = {
        mid
        for (mid,) in db.execute(
            "SELECT match_id FROM studies WHERE storyboard IS NOT NULL AND transcript IS NOT NULL"
        )
    }
    queue = []
    hits = 0
    for row in rows:
        mid = row["id"]
        if mid in saved and (not upgrade or saved[mid].get("rules_version") == mechanics.VERSION):
            hits += 1
        elif mid not in available:
            progress(f"#{mid} · 未找到开战画面或音轨尚未处理，跳过")
        else:
            queue.append(row)
    if not queue:
        progress(f"本地缓存 {hits} 场 · 未发起模型请求")
        return 0
    if not key:
        raise ValueError("请提供模型密钥 IMASTER_API_KEY，本地提取结果已保存")
    mechanics.library()
    jobs = list(batches(queue, paired))
    progress(f"需要提炼 {len(queue)} 场 · 计划请求 {len(jobs)} 次 · 本地缓存 {hits} 场")
    errors = []
    made = 0
    with ThreadPoolExecutor(max_workers=3) as pool:
        for i in range(0, len(jobs), 3):
            if cancelled():
                break
            pending = {}
            for group in jobs[i : i + 3]:
                cases = [(row, history.study(db, row["id"])) for row in group]
                call = usage.Call(
                    run,
                    "合并复盘" if len(group) == 2 else "单局复盘",
                    coach.MODEL,
                    group[0]["recording_id"],
                    tuple(row["id"] for row in group),
                )
                pending[pool.submit(_run, cases, key, call)] = call
            stop = None
            for future in as_completed(pending):
                call = pending[future]
                try:
                    results = future.result()
                except (ValueError, OSError) as exc:
                    results = {mid: exc for mid in call.match_ids}
                    if isinstance(exc, coach.GatewayPaused):
                        stop = exc
                failed = sum(isinstance(l, Exception) for l in results.values())
                call.save(db, "failed" if failed == len(results) else "partial" if failed else "ok")
                for mid, lesson in results.items():
                    if isinstance(lesson, Exception):
                        errors.append(f"#{mid} · {lesson}")
                        progress(errors[-1])
                    else:
                        history.save_lesson(db, mid, lesson, coach.MODEL)
                        made += 1
                progress(f"已提炼 {made}/{len(queue)} 场 · " + usage.brief(db, coach.MODEL, run))
            if stop:
                raise stop
    if errors:
        raise ValueError("部分局次未能提炼，重新运行会跳过已缓存局次。" + "；".join(errors[:4]))
    return made
