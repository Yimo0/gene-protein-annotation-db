import argparse
import os
import sys
from pathlib import Path

from . import __version__
from .fetch import fetch

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
SNAPSHOT_ID = "2026-12-08"


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="python -m etl", description="BIO3514 数据快照"
    )
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name, help_text in [
        ("fetch", "下载并校验原始文件"),
        ("subset", "离线生成子集快照"),
    ]:
        sub = commands.add_parser(name, help=help_text)
        sub.add_argument(
            "--data-dir",
            type=Path,
            default=DATA_DIR,
            help="含 raw/ 和 snapshot/ 的目录",
        )
        if name == "subset":
            sub.add_argument(
                "--snapshot-id", default=SNAPSHOT_ID, help="快照日期 YYYY-MM-DD"
            )
    loader = commands.add_parser("load", help="校验并加载快照")
    loader.add_argument("--snapshot", required=True, type=Path)
    loader.add_argument("--force", action="store_true")
    loader.add_argument("--migrate", action="store_true")
    commands.add_parser("rollback", help="逻辑回滚一个批次").add_argument(
        "--batch", type=int, required=True
    )
    reporter = commands.add_parser("report", help="批次计数及问题清单")
    reporter.add_argument("--batch", type=int, required=True)
    reporter.add_argument("--issues", choices=("unmapped", "duplicate", "rejected"))
    reporter.add_argument("--format", choices=("table", "tsv"), default="table")
    args = parser.parse_args(argv)
    try:
        if args.command == "fetch":
            fetch(args.data_dir / "raw")
        elif args.command == "subset":
            from .subset import subset

            subset(args.data_dir, args.snapshot_id)
        else:
            import psycopg

            from .load import load, report, rollback

            url = os.environ.get("DATABASE_URL")
            if not url:
                raise ValueError("DATABASE_URL is required")
            try:
                if args.command == "load":
                    load(url, args.snapshot, args.force, args.migrate)
                elif args.command == "rollback":
                    rollback(url, args.batch)
                else:
                    report(url, args.batch, args.issues, args.format)
            except psycopg.Error as exc:
                raise ValueError(str(exc)) from exc
    except (OSError, ValueError, KeyError, RuntimeError, EOFError) as exc:
        print(f"{args.command}: {exc}", file=sys.stderr)
        return 1
    return 0
