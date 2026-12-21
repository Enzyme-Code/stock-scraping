from datetime import datetime, timedelta, timezone
import logging
import re
from unittest.mock import patch
from zoneinfo import ZoneInfoNotFoundError

import pytest

from src.utils.logging import (
    DEFAULT_ERROR_LOG_FILENAME,
    NOISY_LOGGERS,
    LogClient,
)
from src.utils.logging.base import (
    PipelineTextFormatter,
    configure_logger,
    get_timezone,
)


def test_log_client_text_format_with_stage_and_context(tmp_path):
    with LogClient(
        "tw_stock_price",
        log_dir=tmp_path,
        enable_console=False,
    ) as log:
        log.info(
            "開始抓取收盤行情",
            stage="EXTRACT",
            context={"target_date": "2026-12-20", "note": "hello world"},
            rows=120,
        )
        log.warning("缺少部分欄位", context={"symbol": "2330"})
        log_path = log.log_path
        error_path = log.error_log_path

    assert error_path is not None
    # 沒有 ERROR 等級紀錄時，因 delay=True 不得產生空白 errors.log
    assert not error_path.exists()
    assert log_path.exists()

    lines = log_path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2

    pattern_with_stage = re.compile(
        r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{3} \| INFO  \| tw_stock_price "
        r'\| stage=EXTRACT \| 開始抓取收盤行情 target_date=2026-12-20 note="hello world" rows=120$'
    )
    assert pattern_with_stage.match(lines[0]), lines[0]

    # 未提供 stage 時省略 stage=... 欄位
    pattern_without_stage = re.compile(
        r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{3} \| WARNING \| tw_stock_price "
        r"\| 缺少部分欄位 symbol=2330$"
    )
    assert pattern_without_stage.match(lines[1]), lines[1]


def test_log_client_errors_log_and_full_traceback(tmp_path):
    with LogClient(
        "tw_stock_price",
        log_dir=tmp_path,
        enable_console=False,
    ) as log:
        log.info("正常訊息", stage="LOAD")
        try:
            1 / 0
        except ZeroDivisionError:
            log.exception("資料庫寫入失敗", stage="LOAD", table="stock_prices")
        log_path = log.log_path
        error_path = log.error_log_path

    assert error_path is not None
    assert error_path.name == DEFAULT_ERROR_LOG_FILENAME
    assert error_path.exists()

    pipeline_text = log_path.read_text(encoding="utf-8")
    error_text = error_path.read_text(encoding="utf-8")

    # Pipeline log 包含 INFO 與 ERROR + 完整 Traceback
    assert "正常訊息" in pipeline_text
    assert "資料庫寫入失敗 table=stock_prices" in pipeline_text
    assert "Traceback (most recent call last):" in pipeline_text
    assert "ZeroDivisionError: division by zero" in pipeline_text

    # 集中錯誤檔只含 ERROR 以上，不含 INFO
    assert "正常訊息" not in error_text
    assert "| ERROR | tw_stock_price | stage=LOAD | 資料庫寫入失敗 table=stock_prices" in error_text
    assert "Traceback (most recent call last):" in error_text
    assert "ZeroDivisionError: division by zero" in error_text


def test_log_client_append_mode_preserves_previous_runs(tmp_path):
    with LogClient("daily_sync", log_dir=tmp_path, enable_console=False) as log1:
        log1.info("第一次執行")
        log_path = log1.log_path

    with LogClient("daily_sync", log_dir=tmp_path, enable_console=False) as log2:
        log2.info("第二次執行")

    lines = log_path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    assert "第一次執行" in lines[0]
    assert "第二次執行" in lines[1]


def test_multiple_instances_isolated_and_no_duplicates(tmp_path):
    log_a = LogClient("shared_pipe", log_dir=tmp_path, enable_console=False)
    log_b = LogClient("shared_pipe", log_dir=tmp_path, enable_console=False)

    try:
        log_a.info("訊息 A")
        log_b.info("訊息 B")
        log_a.close()
        # 關閉 A 不應影響 B 繼續寫入
        log_b.info("訊息 B2")
        log_path = log_b.log_path
    finally:
        log_a.close()
        log_b.close()

    lines = log_path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 3
    assert "訊息 A" in lines[0]
    assert "訊息 B" in lines[1]
    assert "訊息 B2" in lines[2]


def test_log_client_does_not_propagate_to_root_logger(tmp_path, caplog):
    with caplog.at_level(logging.DEBUG):
        with LogClient("no_bubble", log_dir=tmp_path, enable_console=False) as log:
            log.error("不應該冒泡到 root logger")

    assert caplog.records == []


def test_log_client_console_output_and_disable_error_file(tmp_path, capsys):
    with LogClient(
        "console_pipe",
        log_dir=tmp_path,
        enable_console=True,
        enable_error_file=False,
    ) as log:
        log.error("終端機錯誤訊息", stage="TRANSFORM")
        assert log.error_log_path is None
        daily_dir = log.log_path.parent

    captured = capsys.readouterr()
    assert "| ERROR | console_pipe | stage=TRANSFORM | 終端機錯誤訊息" in captured.out
    assert not (daily_dir / DEFAULT_ERROR_LOG_FILENAME).exists()


def test_noisy_loggers_suppressed_to_warning(tmp_path):
    for name in NOISY_LOGGERS:
        logging.getLogger(name).setLevel(logging.DEBUG)

    with LogClient("noise_check", log_dir=tmp_path, enable_console=False):
        pass

    for name in NOISY_LOGGERS:
        assert logging.getLogger(name).level == logging.WARNING


def test_timezone_fallback_to_utc_plus_8_when_zoneinfo_missing():
    with patch(
        "src.utils.logging.base.ZoneInfo",
        side_effect=ZoneInfoNotFoundError("Asia/Taipei"),
    ):
        tz = get_timezone("Asia/Taipei")

    assert tz == timezone(timedelta(hours=8))

    # 驗證 UTC 06:30:05.123 轉台灣時間為 14:30:05.123
    with patch(
        "src.utils.logging.base.ZoneInfo",
        side_effect=ZoneInfoNotFoundError("Asia/Taipei"),
    ):
        formatter = PipelineTextFormatter()

    record = logging.LogRecord(
        name="test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="tz check",
        args=(),
        exc_info=None,
    )
    record.created = datetime(2026, 12, 20, 6, 30, 5, 123000, tzinfo=timezone.utc).timestamp()
    record.pipeline = "tw_stock_price"
    formatted = formatter.format(record)
    assert formatted.startswith("2026-12-20 14:30:05.123 | INFO  | tw_stock_price | tz check")


def test_close_releases_file_handles_and_unregisters_logger(tmp_path):
    log = LogClient("cleanup_pipe", log_dir=tmp_path, enable_console=False)
    logger_name = log._logger_name
    log_path = log.log_path

    log.info("測試關閉")
    assert logger_name in logging.Logger.manager.loggerDict

    log.close()
    assert log.closed is True
    assert logger_name not in logging.Logger.manager.loggerDict

    # 確認在 Windows 下可正常刪除檔案（代表無檔案鎖定）且重複 close 安全
    log_path.unlink()
    assert not log_path.exists()
    log.close()


def test_configure_logger_replaces_existing_handlers_without_duplicates(tmp_path):
    name = "pipeline.dedup_test_logger"
    try:
        logger1, _, _ = configure_logger(
            name, "dedup_pipe", level="INFO", log_dir=tmp_path, enable_console=False
        )
        logger2, _, _ = configure_logger(
            name, "dedup_pipe", level="INFO", log_dir=tmp_path, enable_console=False
        )
        assert logger1 is logger2
        assert len(logger2.handlers) == 2  # pipeline FileHandler + error FileHandler
    finally:
        for h in list(logging.getLogger(name).handlers):
            h.close()
            logging.getLogger(name).removeHandler(h)
        logging.Logger.manager.loggerDict.pop(name, None)


def test_log_client_validation_errors(tmp_path):
    with pytest.raises(ValueError, match="pipeline name"):
        LogClient("", log_dir=tmp_path, enable_console=False)

    with pytest.raises(ValueError, match="invalid path characters"):
        LogClient("../escape", log_dir=tmp_path, enable_console=False)

    with pytest.raises(ValueError, match="Invalid log level"):
        LogClient("valid_pipe", level="NOT_A_LEVEL", log_dir=tmp_path, enable_console=False)

    with pytest.raises(NotImplementedError):
        LogClient("valid_pipe", format_mode="json", log_dir=tmp_path, enable_console=False)

    with pytest.raises(ValueError, match="Unsupported log format mode"):
        LogClient("valid_pipe", format_mode="xml", log_dir=tmp_path, enable_console=False)
