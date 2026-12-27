"""题库导入命令行。

用法（在 server 目录下）：
    python -m app.import_bank --bank ../../unzipped/junior/bank.json --notes ../../unzipped/junior/notes.json
或直接指定开发包解压目录：
    python -m app.import_bank --dir D:/path/to/junior

规则：按 id + 内容哈希导入；新题一律 pending 且未上架；已发布题内容变化会自动退回待审并下架。
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from . import core
from .db import init_db


def main() -> None:
    ap = argparse.ArgumentParser(description="导入小橘练习题库")
    ap.add_argument("--bank", help="bank.json 路径")
    ap.add_argument("--notes", help="notes.json 路径")
    ap.add_argument("--dir", help="包含 bank.json / notes.json 的目录")
    args = ap.parse_args()
    bank_path = Path(args.bank) if args.bank else (Path(args.dir) / "bank.json" if args.dir else None)
    notes_path = Path(args.notes) if args.notes else (Path(args.dir) / "notes.json" if args.dir else None)
    if not bank_path or not bank_path.exists():
        raise SystemExit("找不到 bank.json，请用 --bank 或 --dir 指定")
    bank = json.loads(bank_path.read_text(encoding="utf-8-sig"))
    notes = json.loads(notes_path.read_text(encoding="utf-8-sig")) if notes_path and notes_path.exists() else []
    init_db()
    stats = core.import_bank(bank, notes)
    print("导入完成：", json.dumps(stats, ensure_ascii=False))


if __name__ == "__main__":
    main()
