"""Copy the current SQLite data to an empty PostgreSQL database."""
import argparse
from contextlib import closing
from datetime import datetime
from getpass import getpass
import json
import os
from pathlib import Path
import sqlite3

from .app.storage import LOCAL_POSTGRES, TABLES, initialize, postgres_connect


def read_sqlite(connection):
    if connection.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
        raise RuntimeError("SQLite 完整性检查未通过")
    if connection.execute("PRAGMA foreign_key_check").fetchone() is not None:
        raise RuntimeError("SQLite 外键检查未通过")
    tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    if "guests" not in tables:
        raise RuntimeError("源文件没有饭有谱数据表")
    return {
        table: set(connection.execute(f"SELECT {', '.join(columns)} FROM {table}")) if table in tables else set()
        for table, columns in TABLES.items()
    }


def read_postgres(connection):
    return {
        table: {tuple(row[column] for column in columns) for row in connection.execute(
            f"SELECT {', '.join(columns)} FROM {table}"
        )}
        for table, columns in TABLES.items()
    }


def migrate(source, dsn, password=None):
    source_uri = source.resolve(strict=True).as_uri()
    with postgres_connect(dsn, **({"password": password} if password is not None else {})) as target:
        target.execute("SELECT pg_advisory_xact_lock(172451, 1)")
        initialize(target)
        target.execute("LOCK TABLE guests, wechat_accounts, wechat_sessions, generated_recipes, mimo_usage, recipe_shares IN SHARE ROW EXCLUSIVE MODE")

        # Block SQLite writes through cutover verification while reading from a separate connection.
        with closing(sqlite3.connect(source_uri + "?mode=rw", uri=True, timeout=5)) as guard:
            guard.execute("BEGIN IMMEDIATE")
            with closing(sqlite3.connect(source_uri + "?mode=ro", uri=True)) as original:
                rows = read_sqlite(original)
                totals = {"plans": 0, "pantry": 0, "favorites": 0}
                for _, _, raw_state, _ in rows["guests"]:
                    state = json.loads(raw_state)
                    for key in totals:
                        totals[key] += len(state[key])

                existing = read_postgres(target)
                if any(existing.values()) and existing != rows:
                    raise RuntimeError("目标库已有不同的数据，迁移已停止，未覆盖任何记录")
                if existing == rows:
                    return None, rows, totals

                backup_path = source.with_name(f"{source.stem}.pre-postgres-{datetime.now():%Y%m%d-%H%M%S-%f}.sqlite3")
                with closing(sqlite3.connect(backup_path)) as backup:
                    original.backup(backup)
                    if read_sqlite(backup) != rows:
                        raise RuntimeError("SQLite 备份核对失败，未写入目标库")

                with target.cursor() as cursor:
                    for table, columns in TABLES.items():
                        placeholders = ", ".join(["%s"] * len(columns))
                        cursor.executemany(f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({placeholders})", rows[table])
                if read_postgres(target) != rows:
                    raise RuntimeError("迁移数据核对失败，目标库事务已回滚")
                target.commit()
    return backup_path, rows, totals


def print_summary(backup, rows, totals):
    if backup:
        print(f"SQLite 备份：{backup}", flush=True)
    print("PostgreSQL 与 SQLite 数据逐条核对一致", flush=True)
    print(json.dumps({**{table: len(data) for table, data in rows.items()}, **totals}, ensure_ascii=False), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path(__file__).with_name("dev.sqlite3"))
    parser.add_argument("--prompt-password", action="store_true", help="在当前终端隐藏输入 PostgreSQL 密码")
    args = parser.parse_args()
    password = getpass("PostgreSQL password: ") if args.prompt_password else None
    print_summary(*migrate(args.source, os.getenv("FYP_POSTGRES_DSN") or LOCAL_POSTGRES, password))


if __name__ == "__main__":
    main()
