"""financial_metrics Pipeline 專屬轉換與累計 EPS 計算工具。"""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Mapping, Sequence

from src.providers.mops_fin.model import VALID_COMPARE_ITEMS

DEFAULT_METRICS: tuple[str, ...] = tuple(sorted(VALID_COMPARE_ITEMS))
DEFAULT_FINANCIAL_TYPES: tuple[str, ...] = ("stock", "innovation_board")
DEFAULT_CHUNK_SIZE: int = 1000
CUMULATIVE_EPS_METRIC: str = "CUMULATIVE_EPS"


def resolve_metrics(metrics: Sequence[str] | None) -> list[str]:
    """解析並驗證財務指標清單；若為 None 或含 'all' 則回傳全部 34 項指標。"""
    if not metrics:
        return list(DEFAULT_METRICS)

    cleaned: list[str] = []
    valid_map = {item.lower(): item for item in VALID_COMPARE_ITEMS}
    for raw in metrics:
        token = raw.strip()
        if not token:
            continue
        if token.lower() == "all":
            return list(DEFAULT_METRICS)
        canonical = valid_map.get(token.lower())
        if canonical is None:
            raise ValueError(
                f"Invalid metric '{token}'. Expected 'all' or one of VALID_COMPARE_ITEMS."
            )
        if canonical not in cleaned:
            cleaned.append(canonical)

    return cleaned or list(DEFAULT_METRICS)


def chunk_symbols(symbols: Sequence[str], chunk_size: int) -> list[list[str]]:
    """將股票代號清單切分為固定大小的批次。"""
    if chunk_size <= 0:
        raise ValueError(f"chunk_size must be > 0, got {chunk_size}.")
    return [list(symbols[i : i + chunk_size]) for i in range(0, len(symbols), chunk_size)]


def transform_metric_rows(
    rows: Sequence[Mapping[str, Any]],
    *,
    metric: str,
) -> list[dict[str, Any]]:
    """將已附加 symbol_id 的單一指標歷季資料轉換為 fundamental.financial_metrics 長表格式。"""
    records: list[dict[str, Any]] = []
    for row in rows:
        date_val = row.get("date")
        value = row.get("value")
        if date_val is None or value is None:
            continue
        records.append(
            {
                "symbol_id": int(row["symbol_id"]),
                "date": str(date_val),
                "metric": metric,
                "value": value,
            }
        )
    return records


def compute_cumulative_eps(
    eps_records: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """依 (symbol_id, year) 將單季 EPS 逐季累加為 CUMULATIVE_EPS。"""
    grouped: dict[tuple[int, str], list[tuple[str, float]]] = defaultdict(list)

    for row in eps_records:
        if row.get("metric") != "EPS":
            continue
        date_str = str(row["date"])
        year = date_str[:4]
        grouped[(int(row["symbol_id"]), year)].append((date_str, float(row["value"])))

    cumulative_rows: list[dict[str, Any]] = []
    for (symbol_id, _year), points in sorted(grouped.items()):
        # 同季若有重複以最後一筆為準，並依日期遞增累計
        dedup = dict(points)
        running_total = 0.0
        for date_str in sorted(dedup):
            running_total += dedup[date_str]
            cumulative_rows.append(
                {
                    "symbol_id": symbol_id,
                    "date": date_str,
                    "metric": CUMULATIVE_EPS_METRIC,
                    "value": round(running_total, 4),
                }
            )

    return cumulative_rows
