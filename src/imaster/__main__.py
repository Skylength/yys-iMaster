"""无参数启动桌面，import 适合长录像批处理。"""

import argparse
import json
import os
import sys
import time
from pathlib import Path

from . import coach, history, usage
from .importer import import_video, videos
from .stats import recommend


def main():
    parser = argparse.ArgumentParser(prog="imaster")
    parser.add_argument("--db", type=Path, default=history.DEFAULT_DB, help="本地 SQLite 路径")
    sub = parser.add_subparsers(dest="action")
    load = sub.add_parser("import", help="批量导入 MP4")
    load.add_argument("paths", nargs="+", type=Path)
    for fld in ["player", "team", "patch", "played"]:
        load.add_argument("--" + fld, default="")
    sub.add_parser("recheck", help="用最新误读表与头像补读缺失位置")
    study = sub.add_parser("learn", help="本机提取已导入录像的解说、行动条和开局关键帧")
    study.add_argument("--recording", type=int, help="仅处理指定录像 ID")
    study.add_argument("--ids", nargs="+", type=int, help="仅处理指定对局 ID")
    study.add_argument("--single", action="store_true", help="每局单独请求模型，不合并相似局")
    study.add_argument(
        "--upgrade",
        action="store_true",
        help="配合 --ai 更新旧版复盘，会重新计费，当前机制版本跳过",
    )
    study.add_argument(
        "--ai",
        action="store_true",
        help="使用 IMASTER_API_KEY 向 api.siyan.cc.cd 发送阵容、部分转写和裁剪的开局画面",
    )
    compare_cmd = sub.add_parser("compare", help="对比同样前两手下的第三手变阵和反例")
    compare_cmd.add_argument("--ours", nargs=2, help="我方前两手，默认取最常见的开局")
    compare_cmd.add_argument("--choices", nargs=2, help="对比的两个候选，默认取出现最多的两个")
    compare_cmd.add_argument(
        "--ai", action="store_true", help="使用 IMASTER_API_KEY 提炼跨局机制假设"
    )
    show = sub.add_parser("review", help="读取指定对局的本地行动条、解说和打法卡")
    show.add_argument("match_id", type=int)
    bill = sub.add_parser("usage", help="按录像查看网关返回的 Token 用量和参考费用")
    bill.add_argument("--recording", type=int, help="录像 ID，0 表示多录像对比")
    bill.add_argument("--last", action="store_true", help="仅看范围内最近一次有请求的批次")
    bill.add_argument("--json", action="store_true", help="输出汇总和逐请求明细")
    rate_args = bill.add_mutually_exclusive_group()
    rate_args.add_argument(
        "--rates",
        type=float,
        nargs=3,
        metavar=("INPUT", "CACHED", "OUTPUT"),
        help="设置每百万 Token 的普通输入、缓存输入和输出单价",
    )
    rate_args.add_argument("--clear-rates", action="store_true", help="清除单价，保留历史用量")
    bill.add_argument("--currency", default="CNY", help="计价单位，默认 CNY")
    export = sub.add_parser("export", help="导出 JSON")
    export.add_argument("output", type=Path)
    query = sub.add_parser("query", help="按双方已选的式神全名查询，默认无禁选")
    query.add_argument("--ban", nargs=2)
    query.add_argument("--ours", nargs="*", default=[])
    query.add_argument("--theirs", nargs="*", default=[])
    query.add_argument("--guide", action="store_true", help="分开展示录像统计与导图参考")
    for command in (query, compare_cmd):
        for field in ("player", "team", "patch"):
            command.add_argument("--" + field, default="")
    args = parser.parse_args()
    if args.action is None:
        from .desktop import run

        return run(args.db)
    if sys.stdout:
        sys.stdout.reconfigure(encoding="utf-8")
    with history.library(args.db) as db:
        if args.action == "usage":
            if args.rates or args.clear_rates:
                try:
                    usage.set_rates(db, coach.MODEL, args.currency, args.rates)
                except ValueError as exc:
                    parser.error(str(exc))
            rate = usage.rates(db, coach.MODEL)
            items = usage.calls(db, recording=args.recording, last=args.last)
            if args.json:
                print(
                    json.dumps(
                        {"summary": usage.summarize(items, rate), "rates": rate, "calls": items},
                        ensure_ascii=False,
                        indent=2,
                    )
                )
            else:
                print(usage.describe(items, rate))
            return 0
        if args.action == "review":
            saved = history.study(db, args.match_id)
            if not saved:
                parser.error("这局尚未提取")
            saved.pop("storyboard")
            print(json.dumps(saved, ensure_ascii=False, indent=2))
            return 0
        if args.action == "learn":
            from . import learn

            if args.upgrade and not args.ai:
                parser.error("更新旧版复盘需显式指定 --ai --upgrade")
            rows = learn.sessions(db, ids=args.ids, recording=args.recording)
            if not rows:
                parser.error("没有可学习的完整对局，请确认数据库、录像及局次")
            try:
                learn.extract(db, rows)
                print(f"本地已处理 {len(rows)} 场")
                if args.ai:
                    made = learn.distill(
                        db,
                        rows,
                        os.environ.get("IMASTER_API_KEY", "").strip(),
                        upgrade=args.upgrade,
                        paired=not args.single,
                    )
                    print(f"新增 {made} 场模型提炼结果")
                return 0
            except (ValueError, OSError) as exc:
                print(str(exc), file=sys.stderr)
                return 1
        if args.action == "recheck":
            print(f"补全 {history.recheck(db)} 个位置")
            return 0
        if args.action == "export":
            if args.output.suffix.lower() != ".json":
                parser.error("请选择 .json 文件")
            args.output.write_text(
                json.dumps(history.games(db), ensure_ascii=False, indent=2), encoding="utf-8"
            )
            return 0
        if args.action in ("query", "compare"):
            rows = history.games(
                db, player=args.player, team=args.team, patch=args.patch, completed_only=True
            )
            if args.action == "compare":
                from . import compare

                run = usage.new_run()
                report = compare.build(rows, args.ours, args.choices)
                if not report:
                    parser.error("所选范围内需要有相同前两手，且对比的两个候选都确实出现过")
                try:
                    notes = (
                        compare.explain(
                            db, report, os.getenv("IMASTER_API_KEY", "").strip(), run=run
                        )
                        if args.ai
                        else compare.cached(db, report)
                    )
                except (ValueError, OSError) as exc:
                    print(str(exc), file=sys.stderr)
                    return 1
                finally:
                    if args.ai:
                        print(usage.brief(db, coach.MODEL, run), file=sys.stderr)
                print(compare.describe(report, notes))
                return 0
            state = ("BAN" if args.ban else "NO_BAN", args.ban, args.ours, args.theirs)
            result = recommend(rows, *state)
            if args.guide:
                from .guide import hints

                result = {"history": result, "guide": hints(*state)}
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        files = videos(args.paths)
        if not files:
            parser.error("未找到 MP4")
        failed = False
        for path in files:
            t = time.perf_counter()
            print("读取", path, flush=True)

            def progress(ms, duration, n, start=t):
                print(
                    f"{ms / 1000:.1f}/{duration / 1000:.1f} 秒 · {n} 场 · 耗时 {time.perf_counter() - start:.1f} 秒",
                    flush=True,
                )

            try:
                metadata = {k: getattr(args, k) for k in ["player", "team", "patch", "played"]}
                rid, status = import_video(db, path, metadata=metadata, on_progress=progress)
                rows = history.games(db, rid)
                print(
                    path.name,
                    status,
                    f"{len(rows)} 场，阵容完整 {sum(map(history.ready, rows))} 场",
                    flush=True,
                )
            except Exception as ex:  # noqa: BLE001 每个文件独立报告错误
                failed = True
                print(f"{path.name} 失败 · {ex}", file=sys.stderr, flush=True)
        return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
