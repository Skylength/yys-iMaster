"""无参数启动桌面，import 适合长录像批处理。"""

import argparse
import json
import sys
import time
from pathlib import Path

from . import history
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
    export = sub.add_parser("export", help="导出 JSON")
    export.add_argument("output", type=Path)
    query = sub.add_parser("query", help="按双方已选的式神全名查询，默认无禁选")
    query.add_argument("--ban", nargs=2)
    query.add_argument("--ours", nargs="*", default=[])
    query.add_argument("--theirs", nargs="*", default=[])
    query.add_argument("--player", default="")
    query.add_argument("--team", default="")
    query.add_argument("--patch", default="")
    args = parser.parse_args()
    if args.action is None:
        from .desktop import run

        return run(args.db)
    if sys.stdout:
        sys.stdout.reconfigure(encoding="utf-8")
    with history.library(args.db) as db:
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
        if args.action == "query":
            rows = history.games(
                db, player=args.player, team=args.team, patch=args.patch, completed_only=True
            )
            print(
                json.dumps(
                    recommend(
                        rows, "BAN" if args.ban else "NO_BAN", args.ban, args.ours, args.theirs
                    ),
                    ensure_ascii=False,
                    indent=2,
                )
            )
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
