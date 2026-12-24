-- 000: 初始化資料庫 Schema 與共用觸發器函式

-- 依資料屬性劃分 Schema：
--   info        : 證券主檔與公司基本資訊（相對靜態）
--   market      : 盤後行情、三大法人、融資融券、主力分點（每日交易與籌碼）
--   fundamental : 季報財務指標與除權息資料（基本面與股利）
CREATE SCHEMA IF NOT EXISTS info;
CREATE SCHEMA IF NOT EXISTS market;
CREATE SCHEMA IF NOT EXISTS fundamental;

-- 共用觸發器函式（更新資料時自動維護 updated_at）
CREATE OR REPLACE FUNCTION public.set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
