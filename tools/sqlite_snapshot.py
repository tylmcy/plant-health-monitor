"""用 SQLite 在线备份接口创建经验证的独立副本，可用于备份或恢复到新库。"""

import argparse
import os
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path


def snapshot(source, destination):
    """先写临时库并校验，最后以不覆盖已有文件的方式发布。"""
    source = source.resolve(strict=True)
    if destination.exists():
        raise FileExistsError(f"目标已存在：{destination}")
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        copy = Path(temp) / "snapshot.sqlite3"
        with (
            closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as src,
            closing(sqlite3.connect(copy)) as dst,
        ):
            if not src.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='monitor_plant'"
            ).fetchone():
                raise ValueError("源文件不是已迁移的绿植数据库。")
            src.backup(dst)
            if (
                dst.execute("PRAGMA integrity_check").fetchall() != [("ok",)]
                or dst.execute("PRAGMA foreign_key_check").fetchone()
            ):
                raise ValueError("快照完整性检查失败。")
        copy.chmod(0o600)
        os.link(copy, destination)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    try:
        snapshot(args.source, args.destination)
    except (OSError, ValueError, sqlite3.Error) as exc:
        parser.exit(1, f"{exc}\n")
