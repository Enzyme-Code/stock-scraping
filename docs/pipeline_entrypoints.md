# Pipeline 啟動端點與執行說明

本文件整理 `stock-scraping` 全部 8 支資料 Pipeline 的 CLI 啟動指令、資料來源、建議排程時間與歷史回補起點。

---

## 1. 首次初始化順序

執行任何市場或基本面 Pipeline 前，請先完成以下三步（其餘 7 支 Pipeline 皆以 `info.stocks_list` 主檔的 `symbol_id` 為外鍵依據）：

```bash
# 1. 安裝相依套件
pip install -r requirements.txt

# 2. 建立所有 PostgreSQL Schema 與資料表（需先設定 .env 的 PG_* 連線參數）
python -m scripts.init_db

# 3. 同步上市／上櫃／興櫃證券主檔至 info.stocks_list
python -m src.pipelines.stock_list.update
```

---

## 2. Pipeline 啟動端點總覽

| 項目 | 目標資料表 | 資料來源（實際 API 端點） | 啟動指令 | 建議排程 | 最終歷史起點 |
| --- | --- | --- | --- | --- | --- |
| **股票列表** | `info.stocks_list` | TWSE ISIN (`C_public.jsp`)<br>MOPS (`ajax_t51sb01`) | `python -m src.pipelines.stock_list.update` | 每日 2 次（08:00、14:30） | 無（最新快照） |
| **公司基本資訊** | `info.company_profiles` | MOPS (`t05st03`) | `python -m src.pipelines.company_profiles.update` | 每週日 03:00 | 無（最新快照） |
| **股價（OHLCV）** | `market.stock_prices` | TWSE (`MI_INDEX` / `STOCK_DAY`)<br>TPEx (`dailyQuotes` / `tradingStock`) | `python -m src.pipelines.stock_prices.update` | 每交易日 16:30 | TWSE：`2004-02-11`（`MI_INDEX`）<br>TPEx：`2007-04-23`（`dailyQuotes`；個股月端點 `1994-01-05`） |
| **三大法人** | `market.institutional_investors` | TWSE (`T86`)<br>TPEx (`insti/dailyTrade`) | `python -m src.pipelines.institutional_investors.update` | 每交易日 17:00 | TWSE：`2017-12-18`（現行 19 欄解析器；API 最早 `2012-05-02`）<br>TPEx：`2018-01-15` |
| **融資融券與借券** | `market.margin_trading` | TWSE (`MI_MARGN` + `TWT93U`)<br>TPEx (`margin/balance` + `margin/sbl`) | `python -m src.pipelines.margin_trading.update` | 每交易日 21:30 | TWSE：資券 `2001-01-02` / 借券 `2012-03-19`（API 最早 `2005-07-01`）<br>TPEx：資券 `2007-01-02` / 借券 `2012-10-02` |
| **主力分點進出** | `market.broker_trading` | Yahoo 股市 (`broker-trading`) | `python -m src.pipelines.broker_trading.update` | 每交易日 18:00 | 無（僅最新 1 個交易日，須每日累積） |
| **基礎財務指標** | `fundamental.financial_metrics` | MOPS 財務比較e點通 (`mopsfin/compare/data`) | `python -m src.pipelines.financial_metrics.update` | 財報季每週日 06:00 + 截止日隔日（3/31、5/15、8/14、11/14） | `2013-01-01`（`2013Q1`，單次即回傳全歷季） |
| **除權息** | `fundamental.exright_announcements`<br>`fundamental.exright_results` | TWSE (`TWT48U` / `TWT49U`)<br>TPEx (`bulletin/prePost` / `exDailyQ`) | `python -m src.pipelines.exright_dividends.update` | 每交易日 15:30 | 預告表：無（僅未來名單）<br>結果表：TWSE `2003-05-05` / TPEx `2007-12-17` |

---

## 3. 各 Pipeline 常用執行範例

### 3.1 股票列表（`stock_list`）
同步上市、上櫃、興櫃之 `stock` 與 `etf`，並寫入繁中／簡中／英文多語系名稱（保留既有 `priority` 與 `is_tradable`）。
```bash
# 例行同步全市場
python -m src.pipelines.stock_list.update

# 只同步上市、且不抓 MOPS 英文簡稱
python -m src.pipelines.stock_list.update --market twse --no-english
```

### 3.2 公司基本資訊（`company_profiles`）
固定僅抓取 `info.stocks_list` 中 `type = 'stock'` 的一般公司（排除 ETF）。
```bash
# 全量更新（每週假日）
python -m src.pipelines.company_profiles.update

# 僅補抓資料庫尚未建立的新掛牌公司
python -m src.pipelines.company_profiles.update --only-missing
```

### 3.3 個股日成交資訊（`stock_prices`）
預設 `--mode auto`：未指定 `--symbols` 時自動採全市場日行情（`MI_INDEX` / `dailyQuotes`，每日僅需 2 次請求）；指定 `--symbols` 時自動切為個股月行情（`STOCK_DAY` / `tradingStock`）。
```bash
# 每日盤後全市場更新（2 次請求）
python -m src.pipelines.stock_prices.update

# 全市場歷史回補（建議分市場從各自起點跑，搭配 --skip-existing 支援續跑）
python -m src.pipelines.stock_prices.update --market twse --start-date 2004-02-11 --skip-existing
python -m src.pipelines.stock_prices.update --market tpex --start-date 2007-04-23 --skip-existing

# 補抓特定上市股 2004~2009（強制走 MI_INDEX 全市場端點再篩出該股）
python -m src.pipelines.stock_prices.update --symbols 2330 --start-date 2004-02-11 --end-date 2009-12-31 --mode daily

# 補抓特定上櫃股 1994~2007（自動走 tradingStock 個股月端點）
python -m src.pipelines.stock_prices.update --market tpex --symbols 5301 --start-date 1994-01-05 --end-date 2007-04-22 --skip-existing
```

### 3.4 三大法人買賣超（`institutional_investors`）
自動跳過週六、週日，並對應 `info.stocks_list` 寫入 `symbol_id`。
```bash
# 每日盤後更新
python -m src.pipelines.institutional_investors.update

# 歷史區間回補
python -m src.pipelines.institutional_investors.update --market twse --start-date 2017-12-18 --skip-existing
python -m src.pipelines.institutional_investors.update --market tpex --start-date 2018-01-15 --skip-existing
```

### 3.5 融資融券與借券（`margin_trading`）
自動合併融資融券與借券賣出表，單位統一換算為「股」。
```bash
# 每日盤後更新
python -m src.pipelines.margin_trading.update

# 從各市場最早資券起點回補
python -m src.pipelines.margin_trading.update --market twse --start-date 2001-01-02 --skip-existing
python -m src.pipelines.margin_trading.update --market tpex --start-date 2007-01-02 --skip-existing

# 或從雙市場借券皆完整的 2012-10-02 起一起回補
python -m src.pipelines.margin_trading.update --start-date 2012-10-02 --skip-existing
```

### 3.6 主力分點進出排行（`broker_trading`）
Yahoo 僅提供最近 1 個交易日之買賣超 Top 15 分點，無歷史查詢端點，需透過每日排程累積。
```bash
# 每日盤後逐檔抓取（預設 stock + etf）
python -m src.pipelines.broker_trading.update

# 只抓已啟用／可交易標的
python -m src.pipelines.broker_trading.update --only-tradable
```

### 3.7 基礎財務指標（`financial_metrics`）
固定只針對 `type = 'stock'`，預設一次抓取全部 34 項指標（自 `2013Q1` 至今全歷季）並自動計算 `CUMULATIVE_EPS`。
```bash
# 全部 34 項指標 + CUMULATIVE_EPS
python -m src.pipelines.financial_metrics.update

# 只同步指定核心指標以縮短執行時間
python -m src.pipelines.financial_metrics.update --metrics EPS NAV ROE
```

### 3.8 除權息預告與計算結果（`exright_dividends`）
單日模式同時更新預告表與結果表；區間模式（`--start-date`）預設僅回補計算結果表（`exright_results`）。
```bash
# 每日盤後更新（預告表 + 當日結果表）
python -m src.pipelines.exright_dividends.update

# 歷史計算結果表回補
python -m src.pipelines.exright_dividends.update --market twse --start-date 2003-05-05
python -m src.pipelines.exright_dividends.update --market tpex --start-date 2007-12-17
```

---

## 4. 常用共用參數

| 參數 | 適用 Pipeline | 說明 |
| --- | --- | --- |
| `--date YYYY-MM-DD` | 日期型（股價、法人、資券、除權息） | 指定單一日期（預設台灣時區今日） |
| `--start-date` / `--end-date` | 日期型 | 歷史區間回補（`--end-date` 預設今日） |
| `--skip-existing` | 股價、法人、資券 | 跳過資料庫已存在資料的交易日／月份，支援斷點續跑 |
| `--market` | 全部 | 指定市場別（`all` / `twse` / `tpex` / `esb`） |
| `--types` | 股票列表、股價、主力分點 | 篩選證券類別（預設 `stock etf`，傳 `all` 代表不限） |
| `--symbols` | 公司基本資訊、股價、主力分點、財務 | 指定單一或多檔股票代號（如 `--symbols 2330 2317`） |
| `--only-active` / `--only-tradable` | 公司基本資訊、股價、主力分點、財務 | 僅抓取 `info.stocks_list` 中標記為 `TRUE` 的標的 |
| `--dry-run` | 全部 | 只抓資料與清洗，不寫入資料庫（適合上線前試跑） |
| `--env-file PATH` | 全部 | 指定 `.env` 檔案路徑 |
| `--batch-size N` | 全部 | 單批 `upsert_many` 筆數（預設 `1000`） |

---

## 5. 股價資料來源對照（官方網頁與 API）

- **全市場日行情（預設模式）**
  - TWSE 每日收盤行情（`MI_INDEX`，`2004-02-11` 起）：https://www.twse.com.tw/zh/trading/historical/mi-index.html
  - TPEx 上櫃股票行情（`dailyQuotes`，`2007-04-23` 起）：https://www.tpex.org.tw/zh-tw/mainboard/trading/info/pricing.html
- **個股月行情（指定 `--symbols` 模式）**
  - TWSE 個股日成交資訊（`STOCK_DAY`，`2010-01-04` 起）：https://www.twse.com.tw/zh/trading/historical/stock-day.html
  - TPEx 個股日成交資訊（`tradingStock`，`1994-01-05` 起）：https://www.tpex.org.tw/zh-tw/mainboard/trading/info/stock-pricing.html
