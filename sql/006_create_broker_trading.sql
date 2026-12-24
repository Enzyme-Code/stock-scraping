-- 006: 主力分點進出排行（對應 YahooClient.get_broker_trading -> YahooBrokerTradingItem）

CREATE TABLE IF NOT EXISTS market.broker_trading (
    symbol_id       BIGINT         NOT NULL
                                   REFERENCES info.stocks_list (id)
                                   ON DELETE RESTRICT,
    date            DATE           NOT NULL,
    side            VARCHAR(10)    NOT NULL CHECK (side IN ('buy', 'sell')),
    rank            SMALLINT       NOT NULL CHECK (rank >= 1),
    broker_name     VARCHAR(100)   NOT NULL,
    buy_volume      BIGINT         NOT NULL,
    sell_volume     BIGINT         NOT NULL,
    avg_price       NUMERIC(12, 4),
    created_at      TIMESTAMPTZ    NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ    NOT NULL DEFAULT NOW(),
    PRIMARY KEY (symbol_id, date, side, broker_name)
);

COMMENT ON TABLE market.broker_trading IS '個股當日主力券商分點買賣超排行（單位：股）';
COMMENT ON COLUMN market.broker_trading.symbol_id IS '外鍵關聯 info.stocks_list.id';
COMMENT ON COLUMN market.broker_trading.date IS '交易日期';
COMMENT ON COLUMN market.broker_trading.side IS '買賣超方向（buy: 買超排行, sell: 賣超排行）';
COMMENT ON COLUMN market.broker_trading.rank IS '該方向買賣超名次（例如 1 ~ 15）';
COMMENT ON COLUMN market.broker_trading.broker_name IS '券商分點名稱（例如 凱基台北、元大-台北）';
COMMENT ON COLUMN market.broker_trading.buy_volume IS '當日買進股數（單位：股）';
COMMENT ON COLUMN market.broker_trading.sell_volume IS '當日賣出股數（單位：股）';
COMMENT ON COLUMN market.broker_trading.avg_price IS '當日成交均價（單位：新台幣元；選填，預留未來資料源擴充）';
COMMENT ON COLUMN market.broker_trading.created_at IS '資料建立時間';
COMMENT ON COLUMN market.broker_trading.updated_at IS '資料最後更新時間（由 trigger 自動維護）';

CREATE INDEX IF NOT EXISTS idx_broker_trading_date ON market.broker_trading (date);
CREATE INDEX IF NOT EXISTS idx_broker_trading_broker ON market.broker_trading (broker_name, date);

DROP TRIGGER IF EXISTS trg_broker_trading_updated_at ON market.broker_trading;
CREATE TRIGGER trg_broker_trading_updated_at
    BEFORE UPDATE ON market.broker_trading
    FOR EACH ROW
    EXECUTE FUNCTION public.set_updated_at();
