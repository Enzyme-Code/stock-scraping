-- 008: 除權息預告與計算結果（對應 TwseClient / TpexClient.get_exright_announcements & get_stock_dividend）

CREATE TABLE IF NOT EXISTS fundamental.exright_announcements (
    symbol_id               BIGINT         NOT NULL
                                           REFERENCES info.stocks_list (id)
                                           ON DELETE RESTRICT,
    date                    DATE           NOT NULL,
    ex_type                 VARCHAR(16)    NOT NULL CHECK (ex_type IN ('息', '權', '權息')),
    stock_dividend_ratio    NUMERIC(12, 6),
    cash_increase_ratio     NUMERIC(12, 6),
    subscription_price      NUMERIC(12, 4),
    cash_dividend           NUMERIC(12, 6),
    created_at              TIMESTAMPTZ    NOT NULL DEFAULT NOW(),
    updated_at              TIMESTAMPTZ    NOT NULL DEFAULT NOW(),
    PRIMARY KEY (symbol_id, date, ex_type)
);

COMMENT ON TABLE fundamental.exright_announcements IS '除權除息預告表（供計算每年除息總和與現金殖利率）';
COMMENT ON COLUMN fundamental.exright_announcements.symbol_id IS '外鍵關聯 info.stocks_list.id';
COMMENT ON COLUMN fundamental.exright_announcements.date IS '除權除息交易日期';
COMMENT ON COLUMN fundamental.exright_announcements.ex_type IS '除權息類別（息 / 權 / 權息）';
COMMENT ON COLUMN fundamental.exright_announcements.stock_dividend_ratio IS '無償配股率';
COMMENT ON COLUMN fundamental.exright_announcements.cash_increase_ratio IS '現金增資配股率';
COMMENT ON COLUMN fundamental.exright_announcements.subscription_price IS '現金增資認購價（單位：新台幣元）';
COMMENT ON COLUMN fundamental.exright_announcements.cash_dividend IS '現金股利（單位：新台幣元/股；待公告時為 NULL）';
COMMENT ON COLUMN fundamental.exright_announcements.created_at IS '資料建立時間';
COMMENT ON COLUMN fundamental.exright_announcements.updated_at IS '資料最後更新時間（由 trigger 自動維護）';

CREATE INDEX IF NOT EXISTS idx_exright_announcements_date ON fundamental.exright_announcements (date);

DROP TRIGGER IF EXISTS trg_exright_announcements_updated_at ON fundamental.exright_announcements;
CREATE TRIGGER trg_exright_announcements_updated_at
    BEFORE UPDATE ON fundamental.exright_announcements
    FOR EACH ROW
    EXECUTE FUNCTION public.set_updated_at();


CREATE TABLE IF NOT EXISTS fundamental.exright_results (
    symbol_id                       BIGINT         NOT NULL
                                                   REFERENCES info.stocks_list (id)
                                                   ON DELETE RESTRICT,
    date                            DATE           NOT NULL,
    ex_type                         VARCHAR(16)    NOT NULL CHECK (ex_type IN ('息', '權', '權息')),
    before_close                    NUMERIC(12, 4) NOT NULL,
    reference_price                 NUMERIC(12, 4) NOT NULL,
    right_and_dividend_value        NUMERIC(12, 4) NOT NULL,
    limit_up                        NUMERIC(12, 4) NOT NULL,
    limit_down                      NUMERIC(12, 4) NOT NULL,
    opening_reference_price         NUMERIC(12, 4) NOT NULL,
    ex_dividend_reference_price     NUMERIC(12, 4) NOT NULL,
    created_at                      TIMESTAMPTZ    NOT NULL DEFAULT NOW(),
    updated_at                      TIMESTAMPTZ    NOT NULL DEFAULT NOW(),
    PRIMARY KEY (symbol_id, date, ex_type)
);

COMMENT ON TABLE fundamental.exright_results IS '除權除息計算結果表（除權息前收盤價、參考價、權值+息值）';
COMMENT ON COLUMN fundamental.exright_results.symbol_id IS '外鍵關聯 info.stocks_list.id';
COMMENT ON COLUMN fundamental.exright_results.date IS '除權除息交易日期';
COMMENT ON COLUMN fundamental.exright_results.ex_type IS '除權息類別（息 / 權 / 權息）';
COMMENT ON COLUMN fundamental.exright_results.before_close IS '除權息前收盤價（單位：新台幣元）';
COMMENT ON COLUMN fundamental.exright_results.reference_price IS '除權息參考價（單位：新台幣元）';
COMMENT ON COLUMN fundamental.exright_results.right_and_dividend_value IS '權值 + 息值（單位：新台幣元）';
COMMENT ON COLUMN fundamental.exright_results.limit_up IS '除權息當日漲停價格（單位：新台幣元）';
COMMENT ON COLUMN fundamental.exright_results.limit_down IS '除權息當日跌停價格（單位：新台幣元）';
COMMENT ON COLUMN fundamental.exright_results.opening_reference_price IS '開盤競價基準 / 開始交易基準價（單位：新台幣元）';
COMMENT ON COLUMN fundamental.exright_results.ex_dividend_reference_price IS '減除股利參考價（單位：新台幣元）';
COMMENT ON COLUMN fundamental.exright_results.created_at IS '資料建立時間';
COMMENT ON COLUMN fundamental.exright_results.updated_at IS '資料最後更新時間（由 trigger 自動維護）';

CREATE INDEX IF NOT EXISTS idx_exright_results_date ON fundamental.exright_results (date);

DROP TRIGGER IF EXISTS trg_exright_results_updated_at ON fundamental.exright_results;
CREATE TRIGGER trg_exright_results_updated_at
    BEFORE UPDATE ON fundamental.exright_results
    FOR EACH ROW
    EXECUTE FUNCTION public.set_updated_at();
