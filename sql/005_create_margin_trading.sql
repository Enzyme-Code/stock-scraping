-- 005: 融資融券與借券賣出日報（對應 TwseClient / TpexClient.get_margin_trading -> MarginTradingItem）

CREATE TABLE IF NOT EXISTS market.margin_trading (
    symbol_id               BIGINT         NOT NULL
                                           REFERENCES info.stocks_list (id)
                                           ON DELETE RESTRICT,
    date                    DATE           NOT NULL,
    margin_buy              BIGINT         NOT NULL,
    margin_sell             BIGINT         NOT NULL,
    margin_cash_repay       BIGINT         NOT NULL,
    margin_prev_balance     BIGINT         NOT NULL,
    margin_balance          BIGINT         NOT NULL,
    margin_limit            BIGINT         NOT NULL,
    short_buy               BIGINT         NOT NULL,
    short_sell              BIGINT         NOT NULL,
    short_stock_repay       BIGINT         NOT NULL,
    short_prev_balance      BIGINT         NOT NULL,
    short_balance           BIGINT         NOT NULL,
    short_limit             BIGINT         NOT NULL,
    "offset"                BIGINT         NOT NULL,
    sbl_prev_balance        BIGINT         NOT NULL,
    sbl_sell                BIGINT         NOT NULL,
    sbl_repay               BIGINT         NOT NULL,
    sbl_adjust              BIGINT         NOT NULL,
    sbl_balance             BIGINT         NOT NULL,
    sbl_limit               BIGINT         NOT NULL,
    created_at              TIMESTAMPTZ    NOT NULL DEFAULT NOW(),
    updated_at              TIMESTAMPTZ    NOT NULL DEFAULT NOW(),
    PRIMARY KEY (symbol_id, date)
);

COMMENT ON TABLE market.margin_trading IS '融資融券與借券賣出盤後明細（單位統一為股）';
COMMENT ON COLUMN market.margin_trading.symbol_id IS '外鍵關聯 info.stocks_list.id';
COMMENT ON COLUMN market.margin_trading.date IS '交易日期';
COMMENT ON COLUMN market.margin_trading.margin_buy IS '融資買進股數（單位：股）';
COMMENT ON COLUMN market.margin_trading.margin_sell IS '融資賣出股數（單位：股）';
COMMENT ON COLUMN market.margin_trading.margin_cash_repay IS '融資現金償還股數（單位：股）';
COMMENT ON COLUMN market.margin_trading.margin_prev_balance IS '融資前日餘額股數（單位：股）';
COMMENT ON COLUMN market.margin_trading.margin_balance IS '融資今日餘額股數（單位：股）';
COMMENT ON COLUMN market.margin_trading.margin_limit IS '融資次一營業日限額股數（單位：股）';
COMMENT ON COLUMN market.margin_trading.short_buy IS '融券買進（回補）股數（單位：股）';
COMMENT ON COLUMN market.margin_trading.short_sell IS '融券賣出股數（單位：股）';
COMMENT ON COLUMN market.margin_trading.short_stock_repay IS '融券現券償還股數（單位：股）';
COMMENT ON COLUMN market.margin_trading.short_prev_balance IS '融券前日餘額股數（單位：股）';
COMMENT ON COLUMN market.margin_trading.short_balance IS '融券今日餘額股數（單位：股）';
COMMENT ON COLUMN market.margin_trading.short_limit IS '融券次一營業日限額股數（單位：股）';
COMMENT ON COLUMN market.margin_trading."offset" IS '資券互抵股數（對應 MarginTradingItem.offset，單位：股）';
COMMENT ON COLUMN market.margin_trading.sbl_prev_balance IS '借券賣出前日餘額股數（單位：股）';
COMMENT ON COLUMN market.margin_trading.sbl_sell IS '借券賣出當日賣出股數（單位：股）';
COMMENT ON COLUMN market.margin_trading.sbl_repay IS '借券賣出當日還券股數（單位：股）';
COMMENT ON COLUMN market.margin_trading.sbl_adjust IS '借券賣出當日調整股數（單位：股）';
COMMENT ON COLUMN market.margin_trading.sbl_balance IS '借券賣出當日餘額股數（單位：股）';
COMMENT ON COLUMN market.margin_trading.sbl_limit IS '借券賣出次一營業日可借券賣出限額股數（單位：股）';
COMMENT ON COLUMN market.margin_trading.created_at IS '資料建立時間';
COMMENT ON COLUMN market.margin_trading.updated_at IS '資料最後更新時間（由 trigger 自動維護）';

CREATE INDEX IF NOT EXISTS idx_margin_trading_date ON market.margin_trading (date);

DROP TRIGGER IF EXISTS trg_margin_trading_updated_at ON market.margin_trading;
CREATE TRIGGER trg_margin_trading_updated_at
    BEFORE UPDATE ON market.margin_trading
    FOR EACH ROW
    EXECUTE FUNCTION public.set_updated_at();
