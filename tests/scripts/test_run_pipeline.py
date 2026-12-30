from pathlib import Path
from unittest.mock import MagicMock

import pytest

from scripts.run_pipeline import (
    VALID_PIPELINES,
    acquire_pipeline_lock,
    cleanup_old_logs,
    main,
    run_pipeline,
)


def test_valid_pipelines_match_all_pipeline_packages():
    pipelines_dir = Path(__file__).resolve().parents[2] / "src" / "pipelines"
    discovered = sorted(
        p.parent.name
        for p in pipelines_dir.glob("*/update.py")
        if p.parent.name != "utils"
    )
    assert sorted(VALID_PIPELINES) == discovered


def test_acquire_pipeline_lock_blocks_concurrent_acquisition_and_releases(tmp_path: Path):
    with acquire_pipeline_lock("stock_prices", lock_dir=tmp_path) as first:
        assert first is True
        with acquire_pipeline_lock("stock_prices", lock_dir=tmp_path) as second:
            assert second is False
        # 不同名稱的鎖互不干擾
        with acquire_pipeline_lock("market_indices", lock_dir=tmp_path) as other:
            assert other is True

    # 釋放後可再次取得
    with acquire_pipeline_lock("stock_prices", lock_dir=tmp_path) as third:
        assert third is True


def test_run_pipeline_skips_when_lock_held_and_logs_warning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    lock_dir = tmp_path / "locks"
    log_dir = tmp_path / "logs"
    fake_module = MagicMock()
    monkeypatch.setattr("scripts.run_pipeline.importlib.import_module", lambda name: fake_module)

    with acquire_pipeline_lock("stock_prices", lock_dir=lock_dir) as acquired:
        assert acquired is True
        code = run_pipeline(
            "stock_prices",
            ["--date", "2026-12-30"],
            lock_dir=lock_dir,
            log_dir=log_dir,
        )

    assert code == 0
    fake_module.main.assert_not_called()
    scheduler_logs = list(log_dir.glob("*/scheduler.log"))
    assert len(scheduler_logs) == 1
    assert "已有相同排程正在執行" in scheduler_logs[0].read_text(encoding="utf-8")


def test_run_pipeline_forwards_arguments_and_returns_exit_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    fake_module = MagicMock()
    fake_module.main.return_value = 0
    imported: list[str] = []

    def _fake_import(name: str):
        imported.append(name)
        return fake_module

    monkeypatch.setattr("scripts.run_pipeline.importlib.import_module", _fake_import)

    code = run_pipeline(
        "financial_metrics",
        ["--", "--market", "twse", "--dry-run"],
        lock_dir=tmp_path / "locks",
        log_dir=tmp_path / "logs",
    )
    assert code == 0
    assert imported == ["src.pipelines.financial_metrics.update"]
    fake_module.main.assert_called_once_with(["--market", "twse", "--dry-run"])


def test_run_pipeline_rejects_unknown_pipeline():
    with pytest.raises(ValueError, match="Unknown pipeline"):
        run_pipeline("non_existent_pipeline")


def test_cleanup_old_logs_removes_only_expired_date_dirs(tmp_path: Path):
    for dirname in ("2026-11-01", "2026-11-29", "2026-11-30", "2026-12-25", ".locks", "custom"):
        (tmp_path / dirname).mkdir()
        (tmp_path / dirname / "sample.log").write_text("ok", encoding="utf-8")
    (tmp_path / "README.txt").write_text("keep", encoding="utf-8")

    # Dry-run 不會刪除檔案
    preview = cleanup_old_logs(tmp_path, retain_days=30, dry_run=True, today="2026-12-30")
    assert preview == ["2026-11-01", "2026-11-29"]
    assert (tmp_path / "2026-11-01").exists()

    removed = cleanup_old_logs(tmp_path, retain_days=30, dry_run=False, today="2026-12-30")
    assert removed == ["2026-11-01", "2026-11-29"]
    assert not (tmp_path / "2026-11-01").exists()
    assert not (tmp_path / "2026-11-29").exists()
    # cutoff 當日 (2026-11-30)、近期日誌與非日期資料夾皆保留
    assert (tmp_path / "2026-11-30").exists()
    assert (tmp_path / "2026-12-25").exists()
    assert (tmp_path / ".locks").exists()
    assert (tmp_path / "custom").exists()
    assert (tmp_path / "README.txt").exists()

    with pytest.raises(ValueError, match="retain_days"):
        cleanup_old_logs(tmp_path, retain_days=0)


def test_main_list_and_cleanup_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    assert main(["--list"]) == 0
    listed = capsys.readouterr().out.strip().splitlines()
    assert listed == list(VALID_PIPELINES)

    (tmp_path / "2020-01-01").mkdir()
    assert main(["--cleanup-logs", "--log-dir", str(tmp_path), "--retain-days", "30", "--dry-run"]) == 0
    assert "[DRY-RUN] 2020-01-01" in capsys.readouterr().out
    assert (tmp_path / "2020-01-01").exists()


def test_crontab_example_schedules_all_valid_pipelines():
    crontab_path = Path(__file__).resolve().parents[2] / "scripts" / "crontab.example"
    content = crontab_path.read_text(encoding="utf-8")

    scheduled: set[str] = set()
    for line in content.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if "scripts.run_pipeline " not in stripped:
            continue
        after = stripped.split("scripts.run_pipeline ", 1)[1].split()[0]
        if after.startswith("--"):
            continue
        assert after in VALID_PIPELINES, f"Unknown pipeline in crontab.example: {after}"
        scheduled.add(after)

    assert scheduled == set(VALID_PIPELINES)
    assert "--cleanup-logs" in content
