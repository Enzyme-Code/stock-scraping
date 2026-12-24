-- 003: 歷史 K 線日成交資訊（對應 TwseClient / TpexClient.get_stock_price -> StockPriceItem，保留 OHLCV 與成交金額）

CREATE TABLE IF NOT EXISTS market.stock_prices (
    symbol_id   BIGINT         NOT NULL
                               REFERENCES info.stocks_list (id)
                               ON DELETE RESTRICT,
    date        DATE           NOT NULL,
    open        NUMERIC(12, 4) NOT NULL,
    high        NUMERIC(12, 4) NOT NULL,
    low         NUMERIC(12, 4) NOT NULL,
    close       NUMERIC(12, 4) NOT NULL,
    volume      BIGINT         NOT NULL,
    value       BIGINT         NOT NULL,
    created_at  TIMESTAMPTZ    NOT NULL DEFAULT NOW(),
    updated_at  TIMESTAMPTZ    NOT NULL DEFAULT NOW(),
    PRIMARY KEY (symbol_id, date)
);

COMMENT ON TABLE market.stock_prices IS '個股日成交資訊（OHLCV，可供日/週/月 K 線聚合）';
COMMENT ON COLUMN market.stock_prices.symbol_id IS '外鍵關聯 info.stocks_list.id';
COMMENT ON COLUMN market.stock_prices.date IS '交易日期';
COMMENT ON COLUMN market.stock_prices.open IS '開盤價（單位：新台幣元）';
COMMENT ON COLUMN market.stock_prices.high IS '最高價（單位：新台幣元）';
COMMENT ON COLUMN market.stock_prices.low IS '最低價（單位：新台幣元）';
COMMENT ON COLUMN market.stock_prices.close IS '收盤價（單位：新台幣元）';
COMMENT ON COLUMN market.stock_prices.volume IS '成交股數（單位：股）';
COMMENT ON COLUMN market.stock_prices.value IS '成交金額（單位：新台幣元）';
COMMENT ON COLUMN market.stock_prices.created_at IS '資料建立時間';
COMMENT ON COLUMN market.stock_prices.updated_at IS '資料最後更新時間（由 trigger 自動維護）';

CREATE INDEX IF NOT EXISTS idx_stock_prices_date ON market.stock_prices (date);

DROP TRIGGER IF EXISTS trg_stock_prices_updated_at ON market.stock_prices;
CREATE TRIGGER trg_stock_prices_updated_at
    BEFORE UPDATE ON market.stock_prices
    FOR EACH ROW
    EXECUTE FUNCTION public.set_updated_at();
