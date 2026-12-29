from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Dict, Generator, List, Mapping, Optional, Sequence, Union

from psycopg import sql
from psycopg.conninfo import make_conninfo
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from .base import DatabaseConnector, QueryParams
from .config import PostgreConfig


class PostgreSQLConnector(DatabaseConnector):
    """PostgreSQL 資料庫連線器（基於 psycopg 3 與 ConnectionPool）。"""

    def __init__(self, config: PostgreConfig) -> None:
        super().__init__(config)
        self.config: PostgreConfig = config
        self._pool: Optional[ConnectionPool] = None
        self._conninfo: str = make_conninfo(
            host=config.host,
            port=config.port,
            user=config.user,
            password=config.password,
            dbname=config.database,
        )
        self._tx_conn: ContextVar[Optional[Any]] = ContextVar(
            f"pg_tx_conn_{id(self)}",
            default=None,
        )

    def connect(self) -> None:
        """初始化連線池並等待初始連線就緒。"""
        if self._pool is None:
            pool = ConnectionPool(
                conninfo=self._conninfo,
                min_size=self.config.min_size,
                max_size=self.config.max_size,
                timeout=self.config.timeout,
                max_idle=self.config.max_idle,
                open=True,
            )
            try:
                pool.wait(timeout=self.config.timeout)
            except Exception:
                pool.close()
                raise
            self._pool = pool

    @contextmanager
    def _get_connection(self) -> Generator[Any, None, None]:
        """取得目前交易中的連線；若未在交易中則自連線池借用一條連線。"""
        tx_conn = self._tx_conn.get()
        if tx_conn is not None:
            yield tx_conn
            return

        if self._pool is None:
            self.connect()

        assert self._pool is not None
        with self._pool.connection() as conn:
            yield conn

    @contextmanager
    def transaction(self) -> Generator[Any, None, None]:
        """開啟資料庫交易；區塊內所有 execute / executemany / upsert_many 共用同一交易。

        支援巢狀呼叫（內層會自動建立 PostgreSQL SAVEPOINT）。
        """
        existing_conn = self._tx_conn.get()
        if existing_conn is not None:
            with existing_conn.transaction():
                yield existing_conn
            return

        if self._pool is None:
            self.connect()

        assert self._pool is not None
        with self._pool.connection() as conn:
            with conn.transaction():
                token = self._tx_conn.set(conn)
                try:
                    yield conn
                finally:
                    self._tx_conn.reset(token)

    def execute(
        self,
        query: Union[str, sql.Composable],
        params: Optional[QueryParams] = None,
    ) -> List[Dict[str, Any]]:
        """執行單筆 SQL 查詢；若有結果集則回傳 list[dict]，否則回傳空 list。"""
        with self._get_connection() as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(query, params)
                if cur.description:
                    return cur.fetchall()
                return []

    def executemany(
        self,
        query: Union[str, sql.Composable],
        params_seq: Sequence[QueryParams],
    ) -> int:
        """批次執行同一個 SQL 語句，回傳本次提交的參數筆數。"""
        if not params_seq:
            return 0

        with self._get_connection() as conn:
            with conn.cursor() as cur:
                cur.executemany(query, params_seq)
                return len(params_seq)

    def _validate_batch_records(
        self,
        table: str,
        records: Sequence[Mapping[str, Any]],
        key_columns: Sequence[str],
        key_param_name: str,
        update_columns: Optional[Sequence[str]],
        schema: Optional[str],
        batch_size: Optional[int],
        merge_jsonb_columns: Sequence[str],
    ) -> tuple[sql.Identifier, list[str], list[str], set[str]]:
        if not key_columns:
            raise ValueError(f"{key_param_name} must not be empty")

        if batch_size is not None and batch_size <= 0:
            raise ValueError(f"batch_size must be > 0, got {batch_size}")

        table_ident = self._build_table_identifier(table, schema)
        columns = list(records[0].keys())
        if not columns:
            raise ValueError("records must contain at least one column")

        column_set = set(columns)
        for idx, record in enumerate(records):
            if set(record.keys()) != column_set:
                raise ValueError(
                    f"Record at index {idx} has inconsistent columns with the first record"
                )

        missing_keys = [c for c in key_columns if c not in column_set]
        if missing_keys:
            raise ValueError(
                f"{key_param_name} contains unknown columns: {missing_keys}"
            )

        if update_columns is None:
            key_set = set(key_columns)
            target_update_columns = [c for c in columns if c not in key_set]
        else:
            missing_updates = [c for c in update_columns if c not in column_set]
            if missing_updates:
                raise ValueError(
                    f"update_columns contains unknown columns: {missing_updates}"
                )
            target_update_columns = list(update_columns)

        merge_columns = set(merge_jsonb_columns)
        if not merge_columns.issubset(target_update_columns):
            raise ValueError("merge_jsonb_columns must be a subset of update_columns")

        return table_ident, columns, target_update_columns, merge_columns

    def update_many(
        self,
        table: str,
        records: Sequence[Mapping[str, Any]],
        match_columns: Sequence[str],
        update_columns: Optional[Sequence[str]] = None,
        schema: Optional[str] = None,
        batch_size: Optional[int] = None,
        only_if_changed: bool = True,
        merge_jsonb_columns: Sequence[str] = (),
    ) -> int:
        """批次更新既有資料，不觸發 IDENTITY/Sequence 取號。

        - 若 `update_columns` 為 `None`，自動更新所有非比對欄位。
        - 若 `only_if_changed` 為 `True`（預設），`WHERE` 會加上 `IS DISTINCT FROM` 條件，
          僅在至少一個目標欄位有實際變動時才寫入並觸發 `updated_at` 更新。
        - `merge_jsonb_columns` 指定的 JSONB 物件會保留未傳入的頂層鍵，並以合併結果判斷異動。
        """
        if not records:
            return 0

        table_ident, _, target_update_columns, merge_columns = (
            self._validate_batch_records(
                table=table,
                records=records,
                key_columns=match_columns,
                key_param_name="match_columns",
                update_columns=update_columns,
                schema=schema,
                batch_size=batch_size,
                merge_jsonb_columns=merge_jsonb_columns,
            )
        )
        if not target_update_columns:
            raise ValueError("update_columns must not be empty")

        assignments = []
        diff_conditions = []
        for col in target_update_columns:
            ident = sql.Identifier(col)
            existing = sql.SQL("{}.{}").format(table_ident, ident)
            value: sql.Composable = sql.Placeholder(col)
            if col in merge_columns:
                value = sql.SQL("(COALESCE({}, '{{}}'::jsonb) || {}::jsonb)").format(
                    existing, value
                )
            assignments.append(sql.SQL("{} = {}").format(ident, value))
            diff_conditions.append(
                sql.SQL("{} IS DISTINCT FROM {}").format(existing, value)
            )

        match_conditions = [
            sql.SQL("{}.{} = {}").format(
                table_ident, sql.Identifier(col), sql.Placeholder(col)
            )
            for col in match_columns
        ]
        where_clause = sql.SQL(" AND ").join(match_conditions)
        if only_if_changed:
            diff_clause = (
                diff_conditions[0]
                if len(diff_conditions) == 1
                else sql.SQL("({})").format(sql.SQL(" OR ").join(diff_conditions))
            )
            where_clause = sql.SQL("{} AND {}").format(where_clause, diff_clause)

        query = sql.SQL("UPDATE {table} SET {assignments} WHERE {where}").format(
            table=table_ident,
            assignments=sql.SQL(", ").join(assignments),
            where=where_clause,
        )

        written = 0
        size = batch_size or len(records)
        with self._get_connection() as conn:
            with conn.cursor() as cur:
                for start in range(0, len(records), size):
                    cur.executemany(query, records[start : start + size])
                    written += cur.rowcount

        return written

    def upsert_many(
        self,
        table: str,
        records: Sequence[Mapping[str, Any]],
        conflict_columns: Sequence[str],
        update_columns: Optional[Sequence[str]] = None,
        schema: Optional[str] = None,
        batch_size: Optional[int] = None,
        only_if_changed: bool = True,
        merge_jsonb_columns: Sequence[str] = (),
    ) -> int:
        """批次寫入 list[dict]，衝突時依 conflict_columns 執行 DO UPDATE 或 DO NOTHING。

        - 若 `update_columns` 為 `None`，自動更新所有非衝突欄位（若全部皆為衝突欄位則改為 `DO NOTHING`）。
        - 若 `update_columns` 為空序列 `[]`，則固定執行 `ON CONFLICT (...) DO NOTHING`。
        - 若 `only_if_changed` 為 `True`（預設），`DO UPDATE` 會加上 `IS DISTINCT FROM` 條件，
          僅在至少一個目標欄位有實際變動時才寫入並觸發 `updated_at` 更新。
        - `merge_jsonb_columns` 指定的 JSONB 物件會保留未傳入的頂層鍵，並以合併結果判斷異動。
        - 支援傳入 `schema` 或 `table="schema.table"` 形式；所有識別字皆以 `psycopg.sql.Identifier` 跳脫。
        """
        if not records:
            return 0

        table_ident, columns, target_update_columns, merge_columns = (
            self._validate_batch_records(
                table=table,
                records=records,
                key_columns=conflict_columns,
                key_param_name="conflict_columns",
                update_columns=update_columns,
                schema=schema,
                batch_size=batch_size,
                merge_jsonb_columns=merge_jsonb_columns,
            )
        )

        if target_update_columns:
            assignments = []
            existing_cols = []
            new_values = []
            for col in target_update_columns:
                ident = sql.Identifier(col)
                existing = sql.SQL("{}.{}").format(table_ident, ident)
                value = sql.SQL("EXCLUDED.{}").format(ident)
                if col in merge_columns:
                    value = sql.SQL("(COALESCE({}, '{{}}'::jsonb) || {})").format(existing, value)
                assignments.append(sql.SQL("{} = {}").format(ident, value))
                existing_cols.append(existing)
                new_values.append(value)

            separator = sql.SQL(", ")
            conflict_action = sql.SQL("DO UPDATE SET {}").format(separator.join(assignments))
            if only_if_changed:
                comparison = (
                    " WHERE {} IS DISTINCT FROM {}"
                    if len(target_update_columns) == 1
                    else " WHERE ({}) IS DISTINCT FROM ({})"
                )
                conflict_action += sql.SQL(comparison).format(
                    separator.join(existing_cols), separator.join(new_values)
                )
        else:
            conflict_action = sql.SQL("DO NOTHING")

        query = sql.SQL(
            "INSERT INTO {table} ({columns}) VALUES ({placeholders}) "
            "ON CONFLICT ({conflicts}) {action}"
        ).format(
            table=table_ident,
            columns=sql.SQL(", ").join(sql.Identifier(col) for col in columns),
            placeholders=sql.SQL(", ").join(sql.Placeholder(col) for col in columns),
            conflicts=sql.SQL(", ").join(
                sql.Identifier(col) for col in conflict_columns
            ),
            action=conflict_action,
        )

        written = 0
        size = batch_size or len(records)
        with self._get_connection() as conn:
            with conn.cursor() as cur:
                for start in range(0, len(records), size):
                    cur.executemany(query, records[start : start + size])
                    # 每次 executemany 會重設 rowcount，跳過的資料不計入。
                    written += cur.rowcount

        return written

    @staticmethod
    def _build_table_identifier(table: str, schema: Optional[str]) -> sql.Identifier:
        if not table or not table.strip():
            raise ValueError("table must not be empty")

        if schema is not None:
            if not schema.strip():
                raise ValueError("schema must not be empty when provided")
            return sql.Identifier(schema.strip(), table.strip())

        parts = [part.strip() for part in table.split(".")]
        if any(not part for part in parts) or len(parts) > 2:
            raise ValueError(f"Invalid table name: {table!r}")
        return sql.Identifier(*parts)

    def close(self) -> None:
        """關閉連線池以釋放資源。"""
        if self._pool is not None:
            self._pool.close()
            self._pool = None

    def is_healthy(self) -> bool:
        """檢查資料庫連線狀態是否正常。"""
        if self._pool is None:
            return False

        try:
            self.execute("SELECT 1")
            return True
        except Exception:
            return False
