-- 010: 市場交易日曆主表（供每日排程啟動前預判開休市與歷史回補精準涵蓋週六補班日）

CREATE TABLE IF NOT EXISTS info.trading_calendar (
    exchange        VARCHAR(16)  NOT NULL,
    date            DATE         NOT NULL,
    is_trading_day  BOOLEAN      NOT NULL,
    day_type        VARCHAR(32)  NOT NULL,
    holiday_name    VARCHAR(128),
    description     TEXT,
    source          VARCHAR(32)  NOT NULL,
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    PRIMARY KEY (exchange, date)
);

COMMENT ON TABLE info.trading_calendar IS '市場交易日曆主表（整合 TWSE 官方開休市行事曆與 1999 年起加權指數真實開盤日，供排程啟動預判與歷史回補）';
COMMENT ON COLUMN info.trading_calendar.exchange IS '交易所代碼（TWSE 代表台股上市櫃共用交易日曆；保留擴充他國市場彈性）';
COMMENT ON COLUMN info.trading_calendar.date IS '日曆日期';
COMMENT ON COLUMN info.trading_calendar.is_trading_day IS '當日是否開盤交易（TRUE=開盤日含歷史週六補班、FALSE=休市日含週末/國定假日/颱風假/僅交割日）';
COMMENT ON COLUMN info.trading_calendar.day_type IS '日期類型（trading_day、makeup_trading_day、weekend、holiday、settlement_only）';
COMMENT ON COLUMN info.trading_calendar.holiday_name IS '休市或特殊交易日名稱（例如 農曆除夕及春節、市場無交易，僅辦理結算交割作業、週六補班開盤）';
COMMENT ON COLUMN info.trading_calendar.description IS '官方補充說明';
COMMENT ON COLUMN info.trading_calendar.source IS '資料來源標記（HOLIDAY_SCHEDULE=TWSE 開休市行事曆、MI_5MINS_HIST=加權指數歷史真實開盤日）';
COMMENT ON COLUMN info.trading_calendar.created_at IS '資料建立時間';
COMMENT ON COLUMN info.trading_calendar.updated_at IS '資料最後更新時間（由 trigger 自動維護）';

CREATE INDEX IF NOT EXISTS idx_trading_calendar_open_dates
    ON info.trading_calendar (exchange, date)
    WHERE is_trading_day = TRUE;

DROP TRIGGER IF EXISTS trg_trading_calendar_updated_at ON info.trading_calendar;
CREATE TRIGGER trg_trading_calendar_updated_at
    BEFORE UPDATE ON info.trading_calendar
    FOR EACH ROW
    EXECUTE FUNCTION public.set_updated_at();
