from contextlib import contextmanager
from unittest.mock import MagicMock, patch

import pytest

from src.storage import (
    DatabaseConnector,
    DatabaseFactory,
    PostgreConfig,
    PostgreSQLConnector,
)


def _make_config(**overrides) -> PostgreConfig:
    defaults = {
        "host": "localhost",
        "port": 5432,
        "user": "postgres",
        "password": "s'ecret p@ss\\word",
        "database": "stock_db",
    }
    defaults.update(overrides)
    return PostgreConfig(**defaults)


def _make_mock_pool():
    """建立可追蹤 connection / transaction / cursor 行為的假 ConnectionPool。"""
    cursor = MagicMock()
    cursor.description = None
    cursor.fetchall.return_value = []

    conn = MagicMock()
    tx_events = []

    @contextmanager
    def fake_cursor(*args, **kwargs):
        conn.last_cursor_kwargs = kwargs
        yield cursor

    @contextmanager
    def fake_transaction():
        tx_events.append("enter")
        try:
            yield
        except Exception:
            tx_events.append("rollback")
            raise
        else:
            tx_events.append("commit")

    conn.cursor.side_effect = fake_cursor
    conn.transaction.side_effect = fake_transaction
    conn.tx_events = tx_events

    pool = MagicMock()
    pool.conn_borrow_count = 0

    @contextmanager
    def fake_connection():
        pool.conn_borrow_count += 1
        yield conn

    pool.connection.side_effect = fake_connection
    return pool, conn, cursor


def test_postgre_config_hides_password_in_repr():
    config = _make_config(password="super_secret_123")
    assert "super_secret_123" not in repr(config)
    assert config.password == "super_secret_123"


def test_postgre_config_validation():
    with pytest.raises(ValueError, match="port"):
        _make_config(port=0)

    with pytest.raises(ValueError, match="min_size"):
        _make_config(min_size=5, max_size=2)


def test_postgre_config_from_env(monkeypatch):
    monkeypatch.setenv("PG_HOST", "db.internal")
    monkeypatch.setenv("PG_PORT", "5433")
    monkeypatch.setenv("PG_USER", "etl_user")
    monkeypatch.setenv("PG_PASSWORD", "etl_pass")
    monkeypatch.setenv("PG_DB", "stocks")
    monkeypatch.setenv("PG_POOL_MIN_SIZE", "2")
    monkeypatch.setenv("PG_POOL_MAX_SIZE", "8")
    monkeypatch.setenv("PG_POOL_TIMEOUT", "15.5")
    monkeypatch.setenv("PG_POOL_MAX_IDLE", "120.0")

    config = PostgreConfig.from_env(load_env=False)
    assert config.host == "db.internal"
    assert config.port == 5433
    assert config.user == "etl_user"
    assert config.password == "etl_pass"
    assert config.database == "stocks"
    assert config.min_size == 2
    assert config.max_size == 8
    assert config.timeout == 15.5
    assert config.max_idle == 120.0


def test_postgre_config_from_env_file(tmp_path, monkeypatch):
    for key in (
        "CUSTOM_HOST",
        "CUSTOM_PORT",
        "CUSTOM_USER",
        "CUSTOM_PASSWORD",
        "CUSTOM_DB",
    ):
        monkeypatch.delenv(key, raising=False)

    env_file = tmp_path / ".env.test"
    env_file.write_text(
        "CUSTOM_USER=alice\nCUSTOM_PASSWORD=pw123\nCUSTOM_DB=market\n",
        encoding="utf-8",
    )

    config = PostgreConfig.from_env(env_file=env_file, prefix="CUSTOM_")
    assert config.host == "localhost"
    assert config.port == 5432
    assert config.user == "alice"
    assert config.password == "pw123"
    assert config.database == "market"


def test_postgre_config_from_env_missing_required(monkeypatch):
    monkeypatch.delenv("PG_USER", raising=False)
    monkeypatch.delenv("PG_PASSWORD", raising=False)
    monkeypatch.delenv("PG_DB", raising=False)

    with pytest.raises(ValueError, match="PG_USER"):
        PostgreConfig.from_env(load_env=False)


def test_database_factory_returns_postgres_connector():
    config = _make_config()
    connector = DatabaseFactory.get_connector(config)
    assert isinstance(connector, DatabaseConnector)
    assert isinstance(connector, PostgreSQLConnector)


def test_database_factory_raises_for_unsupported_config():
    with pytest.raises(ValueError, match="Unsupported database config type"):
        DatabaseFactory.get_connector({"host": "localhost"})


def test_connector_escapes_special_chars_in_conninfo():
    config = _make_config(password="a'b c\\d")
    connector = PostgreSQLConnector(config)
    assert "dbname=stock_db" in connector._conninfo
    assert r"password='a\'b c\\d'" in connector._conninfo


def test_connector_context_manager_connects_and_closes():
    pool, _, _ = _make_mock_pool()
    config = _make_config()

    with patch("src.storage.postgres.ConnectionPool", return_value=pool) as mock_cls:
        with DatabaseFactory.get_connector(config) as db:
            assert db.is_healthy() is True
            mock_cls.assert_called_once()
            pool.wait.assert_called_once_with(timeout=config.timeout)

        pool.close.assert_called_once()
        assert db.is_healthy() is False


def test_connect_closes_pool_when_wait_fails():
    pool, _, _ = _make_mock_pool()
    pool.wait.side_effect = RuntimeError("connection timeout")
    connector = PostgreSQLConnector(_make_config())

    with patch("src.storage.postgres.ConnectionPool", return_value=pool):
        with pytest.raises(RuntimeError, match="connection timeout"):
            connector.connect()

    pool.close.assert_called_once()
    assert connector._pool is None


def test_execute_returns_rows_for_select_and_empty_for_dml():
    pool, conn, cursor = _make_mock_pool()
    connector = PostgreSQLConnector(_make_config())
    connector._pool = pool

    cursor.description = [("symbol",), ("close",)]
    cursor.fetchall.return_value = [{"symbol": "2330", "close": 1000.0}]

    rows = connector.execute(
        "SELECT symbol, close FROM stock_prices WHERE symbol = %(symbol)s",
        {"symbol": "2330"},
    )
    assert rows == [{"symbol": "2330", "close": 1000.0}]
    cursor.execute.assert_called_once_with(
        "SELECT symbol, close FROM stock_prices WHERE symbol = %(symbol)s",
        {"symbol": "2330"},
    )

    cursor.description = None
    result = connector.execute("DELETE FROM stock_prices WHERE symbol = %s", ("2330",))
    assert result == []
    assert conn.last_cursor_kwargs.get("row_factory") is not None


def test_executemany_returns_submitted_count_not_cursor_rowcount():
    pool, _, cursor = _make_mock_pool()
    cursor.rowcount = -1  # 模擬 psycopg3 executemany 常見行為
    connector = PostgreSQLConnector(_make_config())
    connector._pool = pool

    params_seq = [{"symbol": "2330"}, {"symbol": "2317"}, {"symbol": "2454"}]
    count = connector.executemany(
        "INSERT INTO stocks (symbol) VALUES (%(symbol)s)",
        params_seq,
    )
    assert count == 3
    cursor.executemany.assert_called_once_with(
        "INSERT INTO stocks (symbol) VALUES (%(symbol)s)",
        params_seq,
    )


def test_executemany_empty_skips_db_call():
    pool, _, _ = _make_mock_pool()
    connector = PostgreSQLConnector(_make_config())
    connector._pool = pool

    assert connector.executemany("INSERT INTO stocks VALUES (%s)", []) == 0
    assert pool.conn_borrow_count == 0


def test_update_many_builds_sql_with_is_distinct_from_and_runs_executemany():
    pool, _, cursor = _make_mock_pool()
    cursor.rowcount = 1
    connector = PostgreSQLConnector(_make_config())
    connector._pool = pool

    records = [
        {"symbol": "2330", "exchange": "TWSE", "industry": "半導體業"},
        {"symbol": "2317", "exchange": "TWSE", "industry": "其他電子業"},
    ]
    count = connector.update_many(
        table="stocks_list",
        schema="info",
        records=records,
        match_columns=["symbol"],
    )

    assert count == 1
    query, passed_records = cursor.executemany.call_args[0]
    rendered = query.as_string(None)
    assert rendered == (
        'UPDATE "info"."stocks_list" '
        'SET "exchange" = %(exchange)s, "industry" = %(industry)s '
        'WHERE "info"."stocks_list"."symbol" = %(symbol)s '
        'AND ("info"."stocks_list"."exchange" IS DISTINCT FROM %(exchange)s '
        'OR "info"."stocks_list"."industry" IS DISTINCT FROM %(industry)s)'
    )
    assert passed_records == records


def test_update_many_single_column_and_disable_only_if_changed():
    pool, _, cursor = _make_mock_pool()
    cursor.rowcount = 1
    connector = PostgreSQLConnector(_make_config())
    connector._pool = pool

    records = [{"symbol": "2330", "industry": "半導體業"}]
    connector.update_many(
        table="stocks_list",
        schema="info",
        records=records,
        match_columns=["symbol"],
    )
    rendered_single = cursor.executemany.call_args[0][0].as_string(None)
    assert rendered_single == (
        'UPDATE "info"."stocks_list" SET "industry" = %(industry)s '
        'WHERE "info"."stocks_list"."symbol" = %(symbol)s '
        'AND "info"."stocks_list"."industry" IS DISTINCT FROM %(industry)s'
    )

    connector.update_many(
        table="stocks_list",
        schema="info",
        records=records,
        match_columns=["symbol"],
        only_if_changed=False,
    )
    rendered_unconditional = cursor.executemany.call_args[0][0].as_string(None)
    assert rendered_unconditional == (
        'UPDATE "info"."stocks_list" SET "industry" = %(industry)s '
        'WHERE "info"."stocks_list"."symbol" = %(symbol)s'
    )


def test_update_many_compares_merged_jsonb_before_updating():
    pool, _, cursor = _make_mock_pool()
    connector = PostgreSQLConnector(_make_config())
    connector._pool = pool
    cursor.rowcount = 0

    records = [{"symbol": "2330", "display_name": {"zh-CN": "台积电"}}]
    assert (
        connector.update_many(
            "info.stocks_list",
            records,
            ["symbol"],
            merge_jsonb_columns=["display_name"],
        )
        == 0
    )
    query = cursor.executemany.call_args[0][0].as_string(None)
    current = '"info"."stocks_list"."display_name"'
    merged = f"""(COALESCE({current}, '{{}}'::jsonb) || %(display_name)s::jsonb)"""
    assert query == (
        f'UPDATE "info"."stocks_list" SET "display_name" = {merged} '
        f'WHERE "info"."stocks_list"."symbol" = %(symbol)s '
        f"AND {current} IS DISTINCT FROM {merged}"
    )


def test_update_many_supports_batch_size_and_validation_errors():
    pool, _, cursor = _make_mock_pool()
    affected = iter([2, 0, 1])
    cursor.executemany.side_effect = lambda *_: setattr(cursor, "rowcount", next(affected))
    connector = PostgreSQLConnector(_make_config())
    connector._pool = pool

    records = [{"symbol": str(i), "name": f"S{i}"} for i in range(5)]
    count = connector.update_many(
        table="stocks",
        records=records,
        match_columns=["symbol"],
        batch_size=2,
    )
    assert count == 3
    assert cursor.executemany.call_count == 3

    assert connector.update_many("stocks", [], ["symbol"]) == 0

    sample = [{"symbol": "2330", "name": "TSMC"}]
    with pytest.raises(ValueError, match="match_columns must not be empty"):
        connector.update_many("stocks", sample, [])

    with pytest.raises(ValueError, match="update_columns must not be empty"):
        connector.update_many("stocks", sample, ["symbol"], update_columns=[])

    with pytest.raises(ValueError, match="match_columns contains unknown columns"):
        connector.update_many("stocks", sample, ["missing_col"])

    with pytest.raises(ValueError, match="merge_jsonb_columns"):
        connector.update_many("stocks", sample, ["symbol"], merge_jsonb_columns=["symbol"])


def test_upsert_many_builds_do_update_sql_and_runs_executemany():
    pool, _, cursor = _make_mock_pool()
    cursor.rowcount = 2
    connector = PostgreSQLConnector(_make_config())
    connector._pool = pool

    records = [
        {"symbol": "2330", "date": "2026-10-01", "close": 1000.0, "volume": 50000},
        {"symbol": "2317", "date": "2026-10-01", "close": 200.0, "volume": 80000},
    ]

    count = connector.upsert_many(
        table="stock_prices",
        records=records,
        conflict_columns=["symbol", "date"],
        schema="market",
    )

    assert count == 2
    query, passed_records = cursor.executemany.call_args[0]
    rendered = query.as_string(None)
    assert rendered == (
        'INSERT INTO "market"."stock_prices" ("symbol", "date", "close", "volume") '
        "VALUES (%(symbol)s, %(date)s, %(close)s, %(volume)s) "
        'ON CONFLICT ("symbol", "date") '
        'DO UPDATE SET "close" = EXCLUDED."close", "volume" = EXCLUDED."volume" '
        'WHERE ("market"."stock_prices"."close", "market"."stock_prices"."volume") '
        'IS DISTINCT FROM (EXCLUDED."close", EXCLUDED."volume")'
    )
    assert passed_records == records


def test_upsert_many_single_update_column_and_disable_only_if_changed():
    pool, _, cursor = _make_mock_pool()
    connector = PostgreSQLConnector(_make_config())
    connector._pool = pool

    records = [{"symbol": "2330", "close": 1000.0}]
    connector.upsert_many(
        table="stock_prices",
        schema="market",
        records=records,
        conflict_columns=["symbol"],
    )
    rendered_single = cursor.executemany.call_args[0][0].as_string(None)
    assert rendered_single.endswith(
        'DO UPDATE SET "close" = EXCLUDED."close" '
        'WHERE "market"."stock_prices"."close" IS DISTINCT FROM EXCLUDED."close"'
    )

    connector.upsert_many(
        table="stock_prices",
        schema="market",
        records=records,
        conflict_columns=["symbol"],
        only_if_changed=False,
    )
    rendered_unconditional = cursor.executemany.call_args[0][0].as_string(None)
    assert rendered_unconditional.endswith(
        'DO UPDATE SET "close" = EXCLUDED."close"'
    )
    assert "IS DISTINCT FROM" not in rendered_unconditional


def test_upsert_many_compares_merged_jsonb_before_updating():
    pool, _, cursor = _make_mock_pool()
    connector = PostgreSQLConnector(_make_config())
    connector._pool = pool
    cursor.rowcount = 0
    records = [{"symbol": "2330", "display_name": {"zh-CN": "台积电"}}]
    assert connector.upsert_many(
        "info.stocks_list", records, ["symbol"], merge_jsonb_columns=["display_name"]
    ) == 0
    query = cursor.executemany.call_args[0][0].as_string(None)
    current = '"info"."stocks_list"."display_name"'
    merged = f"""(COALESCE({current}, '{{}}'::jsonb) || EXCLUDED."display_name")"""
    assert query.endswith(
        f'DO UPDATE SET "display_name" = {merged} WHERE {current} IS DISTINCT FROM {merged}'
    )
    with pytest.raises(ValueError, match="merge_jsonb_columns"):
        connector.upsert_many("stocks", records, ["symbol"], merge_jsonb_columns=["symbol"])


def test_upsert_many_supports_do_nothing_and_schema_qualified_table():
    pool, _, cursor = _make_mock_pool()
    connector = PostgreSQLConnector(_make_config())
    connector._pool = pool

    records = [{"symbol": "2330", "date": "2026-10-01", "close": 1000.0}]
    connector.upsert_many(
        table="raw.stock_prices",
        records=records,
        conflict_columns=["symbol", "date"],
        update_columns=[],
    )

    rendered = cursor.executemany.call_args[0][0].as_string(None)
    assert rendered.startswith('INSERT INTO "raw"."stock_prices"')
    assert rendered.endswith('ON CONFLICT ("symbol", "date") DO NOTHING')


def test_upsert_many_supports_batch_size():
    pool, _, cursor = _make_mock_pool()
    affected = iter([2, 0, 1])
    cursor.executemany.side_effect = lambda *_: setattr(cursor, "rowcount", next(affected))
    connector = PostgreSQLConnector(_make_config())
    connector._pool = pool

    records = [{"symbol": str(i), "name": f"S{i}"} for i in range(5)]
    count = connector.upsert_many(
        table="stocks",
        records=records,
        conflict_columns=["symbol"],
        batch_size=2,
    )

    assert count == 3
    assert cursor.executemany.call_count == 3
    batch_sizes = [len(call[0][1]) for call in cursor.executemany.call_args_list]
    assert batch_sizes == [2, 2, 1]


def test_upsert_many_validation_errors():
    connector = PostgreSQLConnector(_make_config())
    sample = [{"symbol": "2330", "close": 1000.0}]

    assert connector.upsert_many("stocks", [], ["symbol"]) == 0

    with pytest.raises(ValueError, match="conflict_columns must not be empty"):
        connector.upsert_many("stocks", sample, [])

    with pytest.raises(ValueError, match="unknown columns"):
        connector.upsert_many("stocks", sample, ["missing_col"])

    with pytest.raises(ValueError, match="unknown columns"):
        connector.upsert_many("stocks", sample, ["symbol"], update_columns=["bad_col"])

    with pytest.raises(ValueError, match="inconsistent columns"):
        connector.upsert_many(
            "stocks",
            [{"symbol": "2330", "close": 1000.0}, {"symbol": "2317"}],
            ["symbol"],
        )

    with pytest.raises(ValueError, match="batch_size"):
        connector.upsert_many("stocks", sample, ["symbol"], batch_size=0)


def test_transaction_shares_single_connection_and_handles_nested_savepoints():
    pool, conn, cursor = _make_mock_pool()
    connector = PostgreSQLConnector(_make_config())
    connector._pool = pool

    with connector.transaction():
        connector.upsert_many(
            "stocks",
            [{"symbol": "2330", "name": "TSMC"}],
            conflict_columns=["symbol"],
        )
        with connector.transaction():
            connector.execute("INSERT INTO sync_logs (job) VALUES (%(job)s)", {"job": "daily"})

    assert pool.conn_borrow_count == 1
    assert conn.tx_events == ["enter", "enter", "commit", "commit"]
    assert cursor.executemany.call_count == 1
    assert cursor.execute.call_count == 1


def test_transaction_rolls_back_on_error_and_resets_context():
    pool, conn, cursor = _make_mock_pool()
    connector = PostgreSQLConnector(_make_config())
    connector._pool = pool

    cursor.execute.side_effect = RuntimeError("db error")

    with pytest.raises(RuntimeError, match="db error"):
        with connector.transaction():
            connector.execute("INSERT INTO sync_logs VALUES (1)")

    assert conn.tx_events == ["enter", "rollback"]
    assert connector._tx_conn.get() is None


def test_is_healthy_returns_false_when_query_fails():
    pool, _, cursor = _make_mock_pool()
    connector = PostgreSQLConnector(_make_config())
    assert connector.is_healthy() is False

    connector._pool = pool
    cursor.execute.side_effect = RuntimeError("connection lost")
    assert connector.is_healthy() is False
