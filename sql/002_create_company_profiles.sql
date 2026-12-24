-- 002: 公司基本資訊（對應 MopsClient.get_company_info -> MopsCompanyInfo，排除 ETF）

CREATE TABLE IF NOT EXISTS info.company_profiles (
    symbol_id                       BIGINT         PRIMARY KEY
                                                   REFERENCES info.stocks_list (id)
                                                   ON DELETE RESTRICT,
    company_name                    VARCHAR(200),
    company_abbreviation            VARCHAR(100),
    company_english_name            VARCHAR(200),
    company_english_abbreviation    VARCHAR(100),
    market_name                     VARCHAR(32),
    industry_category               VARCHAR(64),
    enterprise_unified_number       VARCHAR(32),
    establish_date                  DATE,
    publish_date                    DATE,
    listing_date                    DATE,
    otc_date                        DATE,
    rotc_date                       DATE,
    chairman                        VARCHAR(100),
    president                       VARCHAR(100),
    capital_amount                  BIGINT,
    common_stock_price              NUMERIC(12, 4),
    common_stock_amount             BIGINT,
    private_stock_amount            BIGINT,
    special_stock_amount            BIGINT,
    common_stock_distribute         VARCHAR(64),
    report_type                     VARCHAR(32),
    accounting_office               VARCHAR(100),
    internet_address                TEXT,
    address                         TEXT,
    main_business                   TEXT,
    created_at                      TIMESTAMPTZ    NOT NULL DEFAULT NOW(),
    updated_at                      TIMESTAMPTZ    NOT NULL DEFAULT NOW()
);

COMMENT ON TABLE info.company_profiles IS '公開資訊觀測站公司基本資訊（排除 00 開頭 ETF）';
COMMENT ON COLUMN info.company_profiles.symbol_id IS '外鍵關聯 info.stocks_list.id';
COMMENT ON COLUMN info.company_profiles.company_name IS '公司中文全稱（例如 台灣積體電路製造股份有限公司）';
COMMENT ON COLUMN info.company_profiles.company_abbreviation IS '公司中文簡稱（例如 台積電）';
COMMENT ON COLUMN info.company_profiles.company_english_name IS '公司英文全稱';
COMMENT ON COLUMN info.company_profiles.company_english_abbreviation IS '公司英文簡稱（例如 TSMC）';
COMMENT ON COLUMN info.company_profiles.market_name IS '市場別名稱（例如 上市公司、上櫃公司）';
COMMENT ON COLUMN info.company_profiles.industry_category IS '產業分類（例如 半導體業）';
COMMENT ON COLUMN info.company_profiles.enterprise_unified_number IS '營利事業統一編號';
COMMENT ON COLUMN info.company_profiles.establish_date IS '公司成立日期';
COMMENT ON COLUMN info.company_profiles.publish_date IS '公開發行日期';
COMMENT ON COLUMN info.company_profiles.listing_date IS '上市日期';
COMMENT ON COLUMN info.company_profiles.otc_date IS '上櫃日期';
COMMENT ON COLUMN info.company_profiles.rotc_date IS '興櫃日期';
COMMENT ON COLUMN info.company_profiles.chairman IS '董事長姓名';
COMMENT ON COLUMN info.company_profiles.president IS '總經理或總裁姓名';
COMMENT ON COLUMN info.company_profiles.capital_amount IS '實收資本額（單位：新台幣元）';
COMMENT ON COLUMN info.company_profiles.common_stock_price IS '普通股每股面額（單位：新台幣元，例如 10.0）';
COMMENT ON COLUMN info.company_profiles.common_stock_amount IS '已發行普通股股數或 TDR 原股發行股數（單位：股）';
COMMENT ON COLUMN info.company_profiles.private_stock_amount IS '普通股私募股數（單位：股）';
COMMENT ON COLUMN info.company_profiles.special_stock_amount IS '特別股發行股數（單位：股）';
COMMENT ON COLUMN info.company_profiles.common_stock_distribute IS '普通股盈餘分派或虧損撥補頻率（例如 每季、每半年、每年）';
COMMENT ON COLUMN info.company_profiles.report_type IS '財報編製類型（例如 合併、個別）';
COMMENT ON COLUMN info.company_profiles.accounting_office IS '簽證會計師事務所名稱';
COMMENT ON COLUMN info.company_profiles.internet_address IS '公司官方網站網址';
COMMENT ON COLUMN info.company_profiles.address IS '總公司中文地址';
COMMENT ON COLUMN info.company_profiles.main_business IS '主要經營業務說明';
COMMENT ON COLUMN info.company_profiles.created_at IS '資料建立時間';
COMMENT ON COLUMN info.company_profiles.updated_at IS '資料最後更新時間（由 trigger 自動維護）';

CREATE INDEX IF NOT EXISTS idx_company_profiles_industry ON info.company_profiles (industry_category);
CREATE INDEX IF NOT EXISTS idx_company_profiles_market ON info.company_profiles (market_name);

DROP TRIGGER IF EXISTS trg_company_profiles_updated_at ON info.company_profiles;
CREATE TRIGGER trg_company_profiles_updated_at
    BEFORE UPDATE ON info.company_profiles
    FOR EACH ROW
    EXECUTE FUNCTION public.set_updated_at();
