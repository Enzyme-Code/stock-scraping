-- 007: 基礎財務與季報指標（對應 MopsFinClient -> MopsFinItem，長表設計支援 34 項指標與累計 EPS）

CREATE TABLE IF NOT EXISTS fundamental.financial_metrics (
    symbol_id       BIGINT         NOT NULL
                                   REFERENCES info.stocks_list (id)
                                   ON DELETE RESTRICT,
    date            DATE           NOT NULL,
    metric          VARCHAR(64)    NOT NULL,
    value           NUMERIC(18, 4) NOT NULL,
    created_at      TIMESTAMPTZ    NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ    NOT NULL DEFAULT NOW(),
    PRIMARY KEY (symbol_id, date, metric)
);

COMMENT ON TABLE fundamental.financial_metrics IS '個股季度財務指標（季報 EPS、累計 EPS、每股淨值 NAV 等）';
COMMENT ON COLUMN fundamental.financial_metrics.symbol_id IS '外鍵關聯 info.stocks_list.id';
COMMENT ON COLUMN fundamental.financial_metrics.date IS '財報季度起始日（例如 2026Q3 -> 2026-07-01）';
COMMENT ON COLUMN fundamental.financial_metrics.metric IS '指標代號（例如 EPS、CUMULATIVE_EPS、NAV、ROE、Revenue）';
COMMENT ON COLUMN fundamental.financial_metrics.value IS '指標數值（EPS/NAV 為元、營收為仟元、比率為 %）';
COMMENT ON COLUMN fundamental.financial_metrics.created_at IS '資料建立時間';
COMMENT ON COLUMN fundamental.financial_metrics.updated_at IS '資料最後更新時間（由 trigger 自動維護）';

CREATE INDEX IF NOT EXISTS idx_financial_metrics_metric_date ON fundamental.financial_metrics (metric, date);

DROP TRIGGER IF EXISTS trg_financial_metrics_updated_at ON fundamental.financial_metrics;
CREATE TRIGGER trg_financial_metrics_updated_at
    BEFORE UPDATE ON fundamental.financial_metrics
    FOR EACH ROW
    EXECUTE FUNCTION public.set_updated_at();
