-- 004: 三大法人買賣超日報（對應 TwseClient / TpexClient.get_institutional_investors -> InstitutionalInvestorItem）

CREATE TABLE IF NOT EXISTS market.institutional_investors (
    symbol_id           BIGINT       NOT NULL
                                     REFERENCES info.stocks_list (id)
                                     ON DELETE RESTRICT,
    date                DATE         NOT NULL,
    foreign_buy         BIGINT       NOT NULL,
    foreign_sell        BIGINT       NOT NULL,
    foreign_dealer_buy  BIGINT       NOT NULL,
    foreign_dealer_sell BIGINT       NOT NULL,
    trust_buy           BIGINT       NOT NULL,
    trust_sell          BIGINT       NOT NULL,
    dealer_self_buy     BIGINT       NOT NULL,
    dealer_self_sell    BIGINT       NOT NULL,
    dealer_hedge_buy    BIGINT       NOT NULL,
    dealer_hedge_sell   BIGINT       NOT NULL,
    created_at          TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    PRIMARY KEY (symbol_id, date)
);

COMMENT ON TABLE market.institutional_investors IS '三大法人買賣超日報明細（單位統一為股）';
COMMENT ON COLUMN market.institutional_investors.symbol_id IS '外鍵關聯 info.stocks_list.id';
COMMENT ON COLUMN market.institutional_investors.date IS '交易日期';
COMMENT ON COLUMN market.institutional_investors.foreign_buy IS '外陸資買進股數（不含外資自營商，單位：股）';
COMMENT ON COLUMN market.institutional_investors.foreign_sell IS '外陸資賣出股數（不含外資自營商，單位：股）';
COMMENT ON COLUMN market.institutional_investors.foreign_dealer_buy IS '外資自營商買進股數（單位：股）';
COMMENT ON COLUMN market.institutional_investors.foreign_dealer_sell IS '外資自營商賣出股數（單位：股）';
COMMENT ON COLUMN market.institutional_investors.trust_buy IS '投信買進股數（單位：股）';
COMMENT ON COLUMN market.institutional_investors.trust_sell IS '投信賣出股數（單位：股）';
COMMENT ON COLUMN market.institutional_investors.dealer_self_buy IS '自營商買進股數（自行買賣，單位：股）';
COMMENT ON COLUMN market.institutional_investors.dealer_self_sell IS '自營商賣出股數（自行買賣，單位：股）';
COMMENT ON COLUMN market.institutional_investors.dealer_hedge_buy IS '自營商買進股數（避險，單位：股）';
COMMENT ON COLUMN market.institutional_investors.dealer_hedge_sell IS '自營商賣出股數（避險，單位：股）';
COMMENT ON COLUMN market.institutional_investors.created_at IS '資料建立時間';
COMMENT ON COLUMN market.institutional_investors.updated_at IS '資料最後更新時間（由 trigger 自動維護）';

CREATE INDEX IF NOT EXISTS idx_institutional_investors_date ON market.institutional_investors (date);

DROP TRIGGER IF EXISTS trg_institutional_investors_updated_at ON market.institutional_investors;
CREATE TRIGGER trg_institutional_investors_updated_at
    BEFORE UPDATE ON market.institutional_investors
    FOR EACH ROW
    EXECUTE FUNCTION public.set_updated_at();
