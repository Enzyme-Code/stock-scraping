"""可擴充的 PostgreSQL 初始化建表腳本。

自動依檔名順序掃描 `sql/*.sql` 並執行（各 SQL 檔皆採 `IF NOT EXISTS` 冪等寫法）：
- 正式站全新資料庫：執行一次即可建立所有資料表與索引。
- 日後新增資料表：只要在 `sql/` 新增編號 `.sql` 檔後重跑本腳本，無須修改 Python 程式。

使用方式：
    python -m scripts.init_db
    python -m scripts.init_db --dry-run
    python -m scripts.init_db --only 003_create_stock_prices.sql
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Sequence

from src.storage import DatabaseConnector, DatabaseFactory, PostgreConfig
from src.utils.logging import LogClient

DEFAULT_SQL_DIR: Path = Path(__file__).resolve().parent.parent / "sql"


def discover_sql_files(
    sql_dir: Path = DEFAULT_SQL_DIR,
    *,
    only: Sequence[str] | None = None,
) -> list[Path]:
    """依檔名排序掃描目標目錄下所有 .sql 檔案；若指定 only 則僅回傳指定檔案。"""
    if not sql_dir.exists() or not sql_dir.is_dir():
        raise FileNotFoundError(f"SQL directory not found: {sql_dir}")

    all_files = sorted(sql_dir.glob("*.sql"), key=lambda p: p.name)
    if not only:
        return all_files

    file_map = {path.name: path for path in all_files}
    missing = [name for name in only if name not in file_map]
    if missing:
        raise FileNotFoundError(
            f"Requested SQL file(s) not found in {sql_dir}: {', '.join(missing)}"
        )

    selected_set = set(only)
    return [path for path in all_files if path.name in selected_set]


def run_init_db(
    db: DatabaseConnector,
    sql_dir: Path = DEFAULT_SQL_DIR,
    *,
    only: Sequence[str] | None = None,
    dry_run: bool = False,
    log: LogClient | None = None,
) -> list[str]:
    """依序執行 sql_dir 內的建表 SQL 檔，回傳本次執行（或預覽）的檔名清單。"""
    files = discover_sql_files(sql_dir, only=only)
    if not files:
        if log:
            log.warning("目標目錄下找不到任何 .sql 檔案", stage="INIT_DB", sql_dir=str(sql_dir))
        return []

    if dry_run:
        names = [path.name for path in files]
        if log:
            log.info(
                "Dry-run 模式：預計執行的 SQL 檔",
                stage="DRY_RUN",
                count=len(names),
                files=",".join(names),
            )
        return names

    executed: list[str] = []
    for path in files:
        sql_text = path.read_text(encoding="utf-8").strip()
        if not sql_text:
            if log:
                log.warning("略過空白 SQL 檔", stage="INIT_DB", file=path.name)
            continue

        if log:
            log.info("開始執行建表 SQL", stage="INIT_DB", file=path.name)

        try:
            with db.transaction():
                db.execute(sql_text)
        except Exception:
            if log:
                log.exception("執行建表 SQL 失敗並已 rollback", stage="INIT_DB", file=path.name)
            raise

        executed.append(path.name)
        if log:
            log.info("建表 SQL 執行完成", stage="INIT_DB", file=path.name)

    return executed


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Initialize PostgreSQL tables by executing ordered SQL files in sql/."
    )
    parser.add_argument(
        "--sql-dir",
        type=Path,
        default=DEFAULT_SQL_DIR,
        help="Directory containing ordered .sql files (default: sql/).",
    )
    parser.add_argument(
        "--env-file",
        type=Path,
        default=None,
        help="Optional path to .env file for PostgreConfig.from_env().",
    )
    parser.add_argument(
        "--only",
        nargs="+",
        default=None,
        help="Execute only the specified .sql filename(s), e.g. --only 003_create_stock_prices.sql",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="List SQL files that would be executed without modifying the database.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    config = PostgreConfig.from_env(env_file=args.env_file)

    with LogClient("init_db") as log:
        with DatabaseFactory.get_connector(config) as db:
            files = run_init_db(
                db,
                args.sql_dir,
                only=args.only,
                dry_run=args.dry_run,
                log=log,
            )
            if args.dry_run:
                for name in files:
                    print(f"[DRY-RUN] {name}")
            return 0


if __name__ == "__main__":
    raise SystemExit(main())
