"""排程專用 Pipeline 啟動器（防重疊執行檔案鎖 + 過期日誌清理）。

專為 Linux crontab / 系統排程設計：
1. 每個 Pipeline 執行前會先取得非阻塞檔案鎖（`logs/.locks/<name>.lock`），
   若上一輪排程尚未結束，本次觸發會記錄提示並直接安全結束（exit 0），避免重複抓取或打爆官方 API。
2. 支援 `--cleanup-logs --retain-days 30` 定期清理 `logs/YYYY-MM-DD/` 過期日誌資料夾。

使用方式：
    python -m scripts.run_pipeline stock_prices
    python -m scripts.run_pipeline stock_prices --market twse --date 2026-12-30
    python -m scripts.run_pipeline financial_metrics --chunk-size 100
    python -m scripts.run_pipeline --cleanup-logs --retain-days 30
    python -m scripts.run_pipeline --list
"""

from __future__ import annotations

import argparse
import importlib
import os
import re
import shutil
import sys
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Iterator, Sequence

from src.pipelines.utils.dates import get_taipei_tz, today_taipei
from src.utils.logging import DEFAULT_LOG_DIR, LogClient
from src.utils.logging.base import sanitize_pipeline_name

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows
    fcntl = None  # type: ignore[assignment]

try:
    import msvcrt
except ImportError:  # pragma: no cover - POSIX
    msvcrt = None  # type: ignore[assignment]

VALID_PIPELINES: tuple[str, ...] = (
    "trading_calendar",
    "stock_list",
    "company_profiles",
    "stock_prices",
    "institutional_investors",
    "margin_trading",
    "broker_trading",
    "market_indices",
    "financial_metrics",
    "exright_dividends",
)

DATE_DIR_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")
DEFAULT_LOCK_SUBDIR: str = ".locks"
DEFAULT_RETAIN_DAYS: int = 30


class _FileLock:
    """跨平台非阻塞檔案鎖（POSIX 使用 fcntl.flock，Windows 使用 msvcrt.locking）。"""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._fp: Any = None
        self._locked: bool = False

    def acquire(self) -> bool:
        """嘗試以非阻塞模式取得鎖；成功回傳 True，已被其他行程持有則回傳 False。"""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fp = open(self.path, "a+b")
        try:
            if fcntl is not None:
                fcntl.flock(fp.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            elif msvcrt is not None:
                fp.seek(0, os.SEEK_END)
                if fp.tell() == 0:
                    fp.write(b" ")
                    fp.flush()
                fp.seek(0)
                msvcrt.locking(fp.fileno(), msvcrt.LK_NBLCK, 1)
            else:  # pragma: no cover
                raise RuntimeError("No supported file locking mechanism on this platform.")
        except OSError:
            fp.close()
            return False

        self._fp = fp
        self._locked = True
        self._write_metadata()
        return True

    def _write_metadata(self) -> None:
        if self._fp is None:
            return
        try:
            now = datetime.now(get_taipei_tz()).isoformat(timespec="seconds")
            payload = f"pid={os.getpid()} started_at={now}\n".encode("utf-8")
            if fcntl is not None:
                self._fp.seek(0)
                self._fp.truncate()
                self._fp.write(payload)
                self._fp.flush()
            else:
                # Windows 鎖定第 0 位元組，將中繼資訊寫在第 1 位元組之後以避免干擾鎖定區間
                self._fp.seek(1)
                self._fp.truncate()
                self._fp.write(payload)
                self._fp.flush()
        except OSError:
            pass

    def release(self) -> None:
        """釋放檔案鎖並關閉檔案句柄。"""
        if self._fp is None:
            return
        try:
            if self._locked:
                if fcntl is not None:
                    fcntl.flock(self._fp.fileno(), fcntl.LOCK_UN)
                elif msvcrt is not None:
                    self._fp.seek(0)
                    msvcrt.locking(self._fp.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
        finally:
            try:
                self._fp.close()
            finally:
                self._fp = None
                self._locked = False


@contextmanager
def acquire_pipeline_lock(
    lock_name: str,
    *,
    lock_dir: Path | None = None,
) -> Iterator[bool]:
    """取得指定名稱的非阻塞排程鎖，離開區塊時自動釋放。"""
    safe_name = sanitize_pipeline_name(lock_name)
    base_dir = lock_dir if lock_dir is not None else (DEFAULT_LOG_DIR / DEFAULT_LOCK_SUBDIR)
    lock = _FileLock(base_dir / f"{safe_name}.lock")
    acquired = lock.acquire()
    try:
        yield acquired
    finally:
        if acquired:
            lock.release()


def cleanup_old_logs(
    log_dir: Path = DEFAULT_LOG_DIR,
    *,
    retain_days: int = DEFAULT_RETAIN_DAYS,
    dry_run: bool = False,
    today: str | None = None,
    log: LogClient | None = None,
) -> list[str]:
    """清理 log_dir 下超過 retain_days 天的 `YYYY-MM-DD` 日誌資料夾，回傳已清理（或待清理）清單。"""
    if retain_days < 1:
        raise ValueError(f"retain_days must be >= 1, got {retain_days}.")

    if not log_dir.exists() or not log_dir.is_dir():
        return []

    ref_date = date.fromisoformat(today or today_taipei())
    cutoff = ref_date - timedelta(days=retain_days)
    removed: list[str] = []

    for entry in sorted(log_dir.iterdir(), key=lambda p: p.name):
        if not entry.is_dir() or not DATE_DIR_PATTERN.match(entry.name):
            continue
        try:
            entry_date = date.fromisoformat(entry.name)
        except ValueError:
            continue
        if entry_date < cutoff:
            if not dry_run:
                shutil.rmtree(entry)
            removed.append(entry.name)

    if log:
        log.info(
            "過期日誌清理完成" if not dry_run else "Dry-run 模式：預覽過期日誌清理",
            stage="CLEANUP" if not dry_run else "DRY_RUN",
            log_dir=str(log_dir),
            retain_days=retain_days,
            cutoff=cutoff.isoformat(),
            count=len(removed),
            dirs=",".join(removed) if removed else "none",
        )

    return removed


def run_pipeline(
    pipeline: str,
    pipeline_args: Sequence[str] = (),
    *,
    lock_name: str | None = None,
    lock_dir: Path | None = None,
    log_dir: Path | None = None,
    no_lock: bool = False,
) -> int:
    """加上防重疊檔案鎖後執行指定 Pipeline 的 `main()`，回傳結束碼。"""
    if pipeline not in VALID_PIPELINES:
        raise ValueError(
            f"Unknown pipeline '{pipeline}'. Expected one of: {', '.join(VALID_PIPELINES)}."
        )

    forwarded = list(pipeline_args)
    if forwarded and forwarded[0] == "--":
        forwarded = forwarded[1:]

    if no_lock:
        module = importlib.import_module(f"src.pipelines.{pipeline}.update")
        return int(module.main(forwarded))

    effective_lock_name = lock_name or pipeline
    effective_lock_dir = (
        lock_dir
        if lock_dir is not None
        else ((log_dir or DEFAULT_LOG_DIR) / DEFAULT_LOCK_SUBDIR)
    )

    with acquire_pipeline_lock(effective_lock_name, lock_dir=effective_lock_dir) as acquired:
        if not acquired:
            with LogClient("scheduler", log_dir=log_dir) as log:
                log.warning(
                    "已有相同排程正在執行，略過本次觸發",
                    stage="LOCK",
                    pipeline=pipeline,
                    lock_name=effective_lock_name,
                )
            return 0

        module = importlib.import_module(f"src.pipelines.{pipeline}.update")
        return int(module.main(forwarded))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Cron-friendly pipeline runner with non-blocking file locking "
            "and daily log directory retention cleanup."
        )
    )
    parser.add_argument(
        "pipeline",
        nargs="?",
        choices=list(VALID_PIPELINES),
        help="Pipeline name to execute (extra flags are forwarded to the pipeline).",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="List all supported pipeline names and exit.",
    )
    parser.add_argument(
        "--lock-name",
        default=None,
        help="Optional custom lock name (default: pipeline name).",
    )
    parser.add_argument(
        "--lock-dir",
        type=Path,
        default=None,
        help="Directory for lock files (default: <log-dir>/.locks).",
    )
    parser.add_argument(
        "--log-dir",
        type=Path,
        default=None,
        help="Base log directory for scheduler logs and --cleanup-logs (default: logs).",
    )
    parser.add_argument(
        "--no-lock",
        action="store_true",
        help="Bypass the non-blocking lock and run the pipeline immediately.",
    )
    parser.add_argument(
        "--cleanup-logs",
        action="store_true",
        help="Remove daily log directories older than --retain-days and exit.",
    )
    parser.add_argument(
        "--retain-days",
        type=int,
        default=DEFAULT_RETAIN_DAYS,
        help=f"Number of days of daily logs to keep with --cleanup-logs (default: {DEFAULT_RETAIN_DAYS}).",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args, extra_args = parser.parse_known_args(argv)

    if args.list:
        for name in VALID_PIPELINES:
            print(name)
        return 0

    if args.cleanup_logs:
        dry_run = False
        remaining: list[str] = []
        for token in extra_args:
            if token == "--dry-run":
                dry_run = True
            else:
                remaining.append(token)
        if remaining:
            parser.error(f"Unrecognized arguments for --cleanup-logs: {' '.join(remaining)}")

        target_log_dir = args.log_dir if args.log_dir is not None else DEFAULT_LOG_DIR
        with LogClient("scheduler", log_dir=args.log_dir) as log:
            removed = cleanup_old_logs(
                target_log_dir,
                retain_days=args.retain_days,
                dry_run=dry_run,
                log=log,
            )
            if dry_run:
                for name in removed:
                    print(f"[DRY-RUN] {name}")
        return 0

    if not args.pipeline:
        parser.print_help(sys.stderr)
        return 2

    return run_pipeline(
        args.pipeline,
        extra_args,
        lock_name=args.lock_name,
        lock_dir=args.lock_dir,
        log_dir=args.log_dir,
        no_lock=args.no_lock,
    )


if __name__ == "__main__":
    raise SystemExit(main())
