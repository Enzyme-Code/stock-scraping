# Stock Scraping 專案開發規範 (AGENTS.md)

本文件定義 `stock-scraping` 專案的架構設計、目錄規範與程式碼慣例，所有新增或修改的 Provider、Pipeline、Storage 模組皆須遵循以下準則。

---

## 1. 專案目錄架構

```text
stock-scraping/
├── sql/                     # PostgreSQL Schema 與建表 DDL (Single Source of Truth)
├── scripts/                 # 資料庫初始化與排程維運腳本 (init_db.py, run_pipeline.py, crontab.example)
├── tests/                   # Pytest 自動化測試目錄
│   ├── pipelines/           # Pipeline 與共用工具測試 (test_pipelines.py, test_utils.py)
│   ├── providers/           # 各 Provider 對應的單元與整合測試 (test_<provider>.py)
│   ├── scripts/             # 維運與排程腳本測試 (test_init_db.py, test_run_pipeline.py)
│   ├── storage/             # 資料庫連線器測試 (test_postgres.py)
│   └── utils/               # 共用工具測試 (test_logging.py)
└── src/
    ├── pipelines/           # 資料處理與篩選流程 (統一採 <name>/{__init__.py, _utils.py, update.py})
    │   ├── __init__.py      # 保持精簡，不預先匯入各子模組以避免 CLI 載入多餘依賴
    │   ├── utils/           # 跨 Pipeline 共用工具 (cli.py, dates.py, db.py, translation.py)
    │   ├── stock_list/      # 證券清單同步 -> info.stocks_list
    │   ├── company_profiles/# 公司基本資訊同步 -> info.company_profiles
    │   ├── stock_prices/    # 個股日成交資訊同步 -> market.stock_prices
    │   ├── institutional_investors/ # 三大法人買賣超同步 -> market.institutional_investors
    │   ├── margin_trading/  # 融資融券與借券同步 -> market.margin_trading
    │   ├── broker_trading/  # 主力分點進出排行同步 -> market.broker_trading
    │   ├── market_indices/  # 市場指數與大盤統計同步 -> info.market_indices, market.index_prices, market.market_statistics
    │   ├── trading_calendar/# 市場交易日曆同步 -> info.trading_calendar
    │   ├── financial_metrics/       # 季報財務指標同步 -> fundamental.financial_metrics
    │   └── exright_dividends/       # 除權息預告與結果同步 -> fundamental.exright_*
    ├── storage/             # 資料輸出與持久化層 (PostgreSQL Connector 等匯出邏輯)
    │   ├── __init__.py      # 匯出 DatabaseConnector, DatabaseFactory, PostgreConfig, PostgreSQLConnector
    │   ├── base.py          # 定義 DatabaseConnector 抽象介面與 QueryParams
    │   ├── config.py        # 定義 PostgreConfig (含 from_env()，預設前綴 PG_)
    │   ├── factory.py       # 定義 DatabaseFactory
    │   └── postgres.py      # 定義 PostgreSQLConnector (ConnectionPool, transaction, upsert_many 支援 only_if_changed / merge_jsonb_columns)
    ├── utils/               # 全專案通用工具
    │   ├── __init__.py
    │   └── logging/         # Pipeline 專用輕量級 Log 系統 (logger.py, base.py, client.py)
    └── providers/           # 外部資料源爬蟲層 (僅負責抓取與基礎格式清洗)
        ├── __init__.py      # 統一匯出各資料源 Client (TwseClient, TpexClient, MopsClient, MopsFinClient, YahooClient)
        ├── handler/         # 所有 Provider 共用的底層抽象類別、共用模型與設定
        │   ├── __init__.py
        │   ├── base.py      # 定義 BaseProvider (Session、Timeout、Sleep、Retry、UA 輪替、_request、Debug)
        │   ├── model.py     # 定義 BaseModel (含 to_dict) 與跨市場共用模型 (如 StockPriceItem)
        │   └── config.yml   # 集中管理 Provider 預設參數 (Single Source of Truth)
        ├── utils/           # 跨 Provider 共用的清洗工具
        │   ├── __init__.py
        │   └── utils.py     # clean_text(), split_symbol_name(), to_iso_date(), format_iso_date() 等
        ├── twse/            # 證交所 (TWSE / ISIN) Provider
        │   ├── __init__.py
        │   ├── base.py      # 定義 Base(BaseProvider)：處理端點請求與 HTML/JSON 解析
        │   ├── client.py    # 定義 Client(Base)：保持精簡，僅暴露對外公開查詢方法
        │   └── model.py     # 定義資料模型 (@dataclass)、欄位映射與參數型別 (Literal)
        ├── tpex/            # 櫃買中心 (TPEx) Provider (共用 handler/model.py 模型)
        │   ├── __init__.py
        │   ├── base.py
        │   └── client.py
        ├── mops/            # 公開資訊觀測站 (MOPS) Provider
        │   ├── __init__.py
        │   ├── base.py
        │   ├── client.py
        │   └── model.py
        ├── mops_fin/        # MOPS 財務比較e點通 (季報財務指標) Provider
        │   ├── __init__.py
        │   ├── base.py
        │   ├── client.py
        │   └── model.py
        └── yahoo/           # Yahoo 奇摩股市 Provider
            ├── __init__.py
            ├── base.py
            ├── client.py
            └── model.py
```

---

## 2. Provider 層設計規範

### 2.1 職責分離 (Four-File Pattern)
每個新增的資料提供者（`src/providers/<provider_name>/`）應拆分為以下結構：

1. **`handler/base.py`、`handler/model.py` & `handler/config.yml`（共用基底層）**
   - 使用 `curl_cffi.requests.Session` 取代標準 `requests`，預設帶入 `impersonate="chrome"`。
   - 所有預設參數（`timeout`、`sleep_range: [2.0, 4.0]`、`max_retries: 3`、`backoff_factor: 2.0`、`debug`、`user_agents`）統一由 `src/providers/handler/config.yml` 管理，不在程式碼內重複寫死常數。
   - `handler/model.py` 提供 `BaseModel`（實作共用 `to_dict()`）以及跨市場共用的標準模型（如 `StockPriceItem`）。
   - 提供受保護的輔助方法供子類別呼叫：
     - `self._sleep()`：一般請求間隨機延遲 `2 ~ 4` 秒。
     - `self._retry_sleep(attempt)`：失敗重試時採指數退避（第 1 次 `1x`、第 2 次 `2x`、第 3 次 `4x`）。
     - `self._rotate_user_agent()`：隨機替換 Session 的 `User-Agent`。
     - `self._debug(message)`：由 `self.debug` 開關控制除錯訊息輸出。

2. **`<provider>/model.py`（資料模型與型別控制）**
   - 使用 `@dataclass` 並繼承自 `..handler.model.BaseModel`。
   - 所有輸出的 `dict` 欄位統一使用英文 `snake_case` 命名（例如證券代號統一命名為 `symbol`），並在每個欄位旁加上繁體中文註解說明該欄位代表的業務意義。
   - 若公開方法有固定選項參數，使用 `typing.Literal` 嚴格限制可傳入的英文小寫鍵值（例如 `MarketLiteral = Literal["all", "twse", "tpex", "esb"]`）。

3. **`<provider>/base.py`（內部請求與解析層）**
   - 類別固定命名為 `Base`，繼承自 `..handler.base.BaseProvider`（使用相對路徑匯入避免循環依賴）。
   - 所有內部方法以單底線 `_` 開頭（例如 `_request`、`_fetch_*`、`_parse_*`、`_get_*`）。
   - `_request()` 必須整合 `max_retries` 重試迴圈：請求成功後呼叫 `self._sleep()`；請求失敗時呼叫 `self._rotate_user_agent()` 與 `self._retry_sleep(attempt)`。

4. **`<provider>/client.py`（對外公開介面層）**
   - 類別固定命名為 `Client`，繼承自同目錄的 `.base.Base`。
   - **保持極簡**：不包含爬蟲解析細節或迴圈邏輯，方法主體僅負責呼叫 `Base` 層對應的 `return self._get_xxx(...)`，並附上清楚的 Docstring。
   - 完成後於 `src/providers/__init__.py` 以別名匯出：`from .<provider>.client import Client as <Provider>Client`。

---

## 3. 資料清洗與輸出格式規範

1. **統一輸出格式：` list[dict] `**
   - 所有 Provider 的公開查詢方法回傳型別一律為 `List[Dict[str, Any]]`，以便下游 `pipeline` 或 `pandas.DataFrame(data)` 可無縫接軌。
2. **日期格式標準化：ISO 8601 (`YYYY-MM-DD`)**
   - 外部傳入的查詢日期參數強制要求為 `YYYY-MM-DD` ISO 格式，並由 `src/providers/utils` 的 `format_iso_date()` 驗證並轉換為各資料源所需格式。
   - 不論原始回傳資料為西元斜線（`1962/02/09`）、無分隔（`19620209`）或台灣民國年（`83/09/05`、`113/02/09`），一律透過 `src/providers/utils` 的 `to_iso_date()` 轉換為 `YYYY-MM-DD`（例如 `1994-09-05`）；若為空值則轉為 `None`。
3. **空白與空值清理**
   - 使用 `clean_text()` 清除前後半形與全形空白（`\u3000`），空字串統一轉為 `None`（必要識別欄位除外）。
   - 若其他 Provider 也會用到的通用清洗函式，應提取至 `src/providers/utils/utils.py`。
4. **篩選職責邊界**
   - Provider 只負責「依請求條件抓取並完整清洗回傳」，不在 Provider 端過度綁定細部業務過濾（例如 `twse.get_list` 僅保留 `market` 參數並標記好 `type` 欄位，細部類別篩選交由 `pipeline` 層決定）。

---

## 4. 資料庫與 SQL Schema 規範

開發或修改 Pipeline、Storage、查詢邏輯前，**應先直接讀取 `sql/` 目錄下對應的 `.sql` 檔案**，以該處定義的表名、欄位型別、主鍵、外鍵與 `COMMENT` 為準（Single Source of Truth）。

### 4.1 Schema 分類與資料表總覽

| 檔案 | Schema | 資料表 | Primary Key（對應 `upsert_many`） | 對應資料來源 / 說明 |
| --- | --- | --- | --- | --- |
| `sql/000_common_functions.sql` | `info` / `market` / `fundamental` / `public` | `public.set_updated_at()` | — | 建立三大 Schema 與共用 `updated_at` 觸發器函式 |
| `sql/001_create_stocks_list.sql` | `info` | `info.stocks_list` | `(id)`（`symbol` 為 `UNIQUE`） | `TwseClient.get_list` + `MopsClient.get_list`；含 `exchange`（`TWSE`/`TPEX`/`ESB`）、`display_name JSONB`、`is_active`、`is_tradable`、`priority` |
| `sql/002_create_company_profiles.sql` | `info` | `info.company_profiles` | `(symbol_id)` | `MopsClient.get_company_info`（排除 00 開頭 ETF） |
| `sql/003_create_stock_prices.sql` | `market` | `market.stock_prices` | `(symbol_id, date)` | `TwseClient` / `TpexClient.get_daily_stock_prices`（全市場日行情 `MI_INDEX` / `dailyQuotes`）與 `get_stock_price`（個股月行情 `STOCK_DAY` / `tradingStock`）；保留 `open`/`high`/`low`/`close`/`volume`/`value` |
| `sql/004_create_institutional_investors.sql` | `market` | `market.institutional_investors` | `(symbol_id, date)` | `TwseClient` / `TpexClient.get_institutional_investors`（僅存原始買賣股數） |
| `sql/005_create_margin_trading.sql` | `market` | `market.margin_trading` | `(symbol_id, date)` | `TwseClient` / `TpexClient.get_margin_trading`（僅存原始融資融券與借券數據） |
| `sql/006_create_broker_trading.sql` | `market` | `market.broker_trading` | `(symbol_id, date, side, broker_name)` | `YahooClient.get_broker_trading`（僅存原始買賣股數） |
| `sql/007_create_financial_metrics.sql` | `fundamental` | `fundamental.financial_metrics` | `(symbol_id, date, metric)` | `MopsFinClient`（長表設計，存季報 EPS、累計 EPS、NAV 等指標） |
| `sql/008_create_exright_dividends.sql` | `fundamental` | `fundamental.exright_announcements`、`fundamental.exright_results` | `(symbol_id, date, ex_type)` | `TwseClient` / `TpexClient.get_exright_announcements` & `get_stock_dividend` |
| `sql/009_create_market_indices.sql` | `info` / `market` | `info.market_indices`、`market.index_prices`、`market.market_statistics` | `(id)` / `(index_id, date)` / `(exchange, date)` | TWSE `MI_INDEX` / `TAIEX/MI_5MINS_INDEX` / `TAIEX/MI_5MINS_HIST` + TPEx `sectinx` & `highlight`（市場指數主檔、指數日行情與大盤成交統計／漲跌家數） |
| `sql/010_create_trading_calendar.sql` | `info` | `info.trading_calendar` | `(exchange, date)` | TWSE `holidaySchedule` + `MI_5MINS_HIST`（年度開休市日曆與 1999 年起歷史真實交易日含週六補班日，供排程啟動預判） |

- **Schema 職責**：
  - `info`：證券主檔與公司基本資訊（相對靜態）。
  - `market`：盤後行情、三大法人、融資融券、主力分點（每日交易與籌碼）。
  - `fundamental`：季報財務指標與除權息資料（基本面與股利）。

### 4.2 建表與資料慣例

1. **主外鍵關聯**：`info.stocks_list` 使用 `id`（`GENERATED BY DEFAULT AS IDENTITY`）作為 Primary Key、`symbol` 設為 `UNIQUE`；其餘所有子表（`002`～`008`）統一透過 `symbol_id BIGINT NOT NULL REFERENCES info.stocks_list (id) ON DELETE RESTRICT` 關聯。
2. **僅存放原始資料**：不在資料庫建立 `GENERATED ALWAYS` 計算欄位（如 `*_net`、`short_margin_ratio`、`net_volume`），衍生指標統一由後端或前端計算。
3. **排程與狀態欄位**：`info.stocks_list` 的 `is_active` 與 `is_tradable` 預設為 `FALSE`；`priority` 預設為 `0`（建議數字越大越先更新，搭配 `ORDER BY priority DESC, id ASC`）。
4. **冪等性與註解要求**：新增或修改 `.sql` 檔須採 `IF NOT EXISTS` 冪等寫法、掛載 `public.set_updated_at()` `BEFORE UPDATE` trigger，並為**資料表與每個欄位**補上 `COMMENT ON TABLE` / `COMMENT ON COLUMN`（含單位說明）。
5. **執行與擴充方式**：新增資料表只需在 `sql/` 依三位數編號新增 `.sql` 檔，不需修改 Python 腳本；初始化指令如下：
   ```bash
   python -m scripts.init_db              # 建立所有尚未存在的資料表與索引
   python -m scripts.init_db --dry-run    # 預覽將執行的 SQL 檔
   python -m scripts.init_db --only 003_create_stock_prices.sql
   ```
6. **同步維護規範**：每當新增、修改或移除 `sql/` 中的資料表、主外鍵或 Schema 時，須一併更新上方 **4.1 總覽表**，確保未來 Agent 讀取結構索引時與實際 `.sql` 一致。

---

## 5. Pipeline 層設計規範

### 5.1 目錄與職責分離 (Three-File Pattern)
每個 Pipeline 獨立一個目錄（`src/pipelines/<pipeline_name>/`），固定分為以下三個檔案：
1. **`__init__.py`**：透過模組層級 `__getattr__` 延遲匯出核心公開函式（例如 `sync_stock_prices`），避免 `python -m src.pipelines.<name>.update` 觸發 `runpy` `RuntimeWarning`。`src/pipelines/__init__.py` 本身**保持精簡**，不預先匯入各子模組；`translation.py` 亦採延遲載入 `OpenCC`，避免非翻譯型 Pipeline 載入多餘依賴。
2. **`_utils.py`**：存放僅專屬於該 Pipeline 的資料轉換函式、欄位常數與計算邏輯（如 `transform_*`、`compute_cumulative_eps`）。
3. **`update.py`**：封裝核心 `sync_<name>(db, ...)` 函式與 CLI 入口（`build_parser()`、`main()`），支援 `python -m src.pipelines.<name>.update ...` 執行。
- **跨 Pipeline 共用邏輯**統一集中於 `src/pipelines/utils/`：
  - `cli.py`：共用 CLI 參數（`--env-file`、`--log-level`、`--batch-size`、`--dry-run`、`--market`、`--types`、`--symbols`、`--date` / `--start-date` / `--end-date` / `--skip-existing`）。
  - `dates.py`：台灣時區（`Asia/Taipei` / `UTC+8` fallback）的 `today_taipei()`、`iter_weekdays()`、`iter_month_starts()`。
  - `db.py`：`fetch_target_stocks()`（依 `priority DESC, id ASC`）、`fetch_symbol_id_map()`、`attach_symbol_id()` 與已存在日期查詢。
  - `translation.py`：以 `OpenCC` 進行繁簡中文轉換（`to_simplified()`、`to_traditional()`）。

### 5.2 Pipeline 對照表與執行慣例

| Pipeline 目錄 | 對應資料表 | 預設篩選與業務慣例 |
| --- | --- | --- |
| `src/pipelines/stock_list/` | `info.stocks_list` | 預設 `types=("stock", "etf", "innovation_board")`；將 `market`（含 `上市臺灣創新板`）正規化為大寫 `exchange`（`TWSE`/`TPEX`/`ESB`），並將 `innovation_board` 統一歸類寫入為 `type = 'stock'`；整合 OpenCC 與 `MopsClient.get_list()` 寫入 `display_name`（`zh-TW`、`zh-CN`、`en`，MOPS 異常時自動降級）並搭配 `merge_jsonb_columns=("display_name",)` 保留其他語系；`priority` 預設 `0`，且 `ON CONFLICT` 不覆蓋 `priority` 與 `is_tradable` |
| `src/pipelines/company_profiles/` | `info.company_profiles` | 預設 `types=("stock", "innovation_board")`（支援 `--types`）；CLI 預設每 `200` 筆批次落盤並支援 `--only-missing` 補抓缺漏公司 |
| `src/pipelines/stock_prices/` | `market.stock_prices` | 預設 `types=("stock", "etf", "innovation_board")`、`--mode auto`（未指定 `--symbols` 採全市場日行情 `MI_INDEX` / `dailyQuotes`，指定 `--symbols` 採個股月行情 `STOCK_DAY` / `tradingStock`）；略過興櫃，僅保留 OHLCV + `value` |
| `src/pipelines/institutional_investors/` | `market.institutional_investors` | 單日與平日區間回補（`--skip-existing`），移除 `name` 並對應 `symbol_id` |
| `src/pipelines/margin_trading/` | `market.margin_trading` | 單日與平日區間回補（`--skip-existing`），移除 `name` 並對應 `symbol_id` |
| `src/pipelines/broker_trading/` | `market.broker_trading` | 預設 `types=("stock", "etf", "innovation_board")`；僅支援當日排行，僅存原始買賣股數 |
| `src/pipelines/financial_metrics/` | `fundamental.financial_metrics` | 預設 `types=("stock", "innovation_board")`（支援 `--types`）與 `--chunk-size 1000` 抓取全部 34 項 `VALID_COMPARE_ITEMS`（全市場約 15～25 分鐘完成）並自動依年度累計計算 `CUMULATIVE_EPS`（可用 `--no-cumulative-eps` 關閉） |
| `src/pipelines/exright_dividends/` | `fundamental.exright_announcements`、`fundamental.exright_results` | 支援 `--target`（`all`/`announcements`/`results`）；區間模式（`--start-date`）預設僅回補 `exright_results` |
| `src/pipelines/market_indices/` | `info.market_indices`、`market.index_prices`、`market.market_statistics` | 支援 `--target`（`all`/`indices`/`taiex`/`sector_ohlc`/`statistics`）與 `--skip-existing`；TWSE 整合 `MI_INDEX`（收盤指數＋大盤統計）、`MI_5MINS_INDEX`（38 條類股 OHLC，自 2004-10-15 起）與 `MI_5MINS_HIST`（1999～2004 加權 OHLC），TPEx 整合 `sectinx`（OHLC）與 `highlight`（元／股） |
| `src/pipelines/trading_calendar/` | `info.trading_calendar` | 預設同步當年＋明年 TWSE 官方開休市行事曆（`--years`）；`--history`（可加 `--from-db`）以加權指數真實開盤日建置 1999 年起歷史交易日曆（含週六補班日）；所有每日盤後 Pipeline 透過 `resolve_trading_dates()` / `is_trading_day()` 啟動預判開休市 |

- **統一入口模式**：不另拆 `history.py`，一律由 `update.py` 透過 `--date`（單日/單月）與 `--start-date` / `--end-date`（區間回補）切換執行模式。
- **避免無效重寫**：寫入資料庫統一呼叫 `db.upsert_many()`（預設 `only_if_changed=True`，以 `IS DISTINCT FROM` 判斷欄位確有變動才實際 `UPDATE` 與觸發 `updated_at`）。
- **排程防重疊與日誌維運**：正式站排程統一透過 `python -m scripts.run_pipeline <pipeline_name>` 啟動（附非阻塞檔案鎖 `logs/.locks/<name>.lock` 避免重疊執行，並支援 `--cleanup-logs --retain-days 30` 清理過期日誌）；完整範本見 `scripts/crontab.example`。
- **日誌整合**：每個 Pipeline 的 `main()` 皆透過 `with LogClient("<pipeline_name>") as log:` 寫入當日日誌與集中錯誤檔；每日盤後 Pipeline 遇到當日官方尚未公布時改記 `INFO`，僅於歷史交易日缺漏時記 `WARNING`。

---

## 6. 測試與驗證規範 (Pytest)

1. **所有模組變更完成後必須通過 `pytest` 測試**
   - 依模組對應放置測試檔案，執行 `pytest tests -v` 確認全數通過後才算完成開發：
     - `tests/providers/test_<provider>.py`：各外部資料源 Provider 測試。
     - `tests/pipelines/`（`test_pipelines.py`、`test_utils.py`）：各 Pipeline 轉換、篩選、參數解析與 DB `upsert_many` 呼叫驗證（搭配 mock Client 與 Fake DB）。
     - `tests/storage/test_postgres.py`：`PostgreConfig`、`DatabaseFactory`、`PostgreSQLConnector`（含 `transaction`、`upsert_many` 的 `only_if_changed` / `merge_jsonb_columns`）。
     - `tests/scripts/`（`test_init_db.py`、`test_run_pipeline.py`）：`sql/` 建表檔結構檢查、`init_db` 與 `run_pipeline` 排程鎖／日誌清理測試。
     - `tests/utils/test_logging.py`：`LogClient` 格式、隔離與錯誤檔測試。
2. **Provider 測試規範（僅測試 `Client` 對外公開方法）**
   - 因為 `Client` 直接繼承 `Base`，測試時只需呼叫 `<Provider>Client` 的公開方法即可（`base.py` 內部私有方法、`handler` 與 `providers/utils` 皆不需額外獨立測試）。
   - **Client 回吐資料驗證**：驗證呼叫 `<Provider>Client` 的公開方法能正確回傳 `list[dict]`，且欄位符合 `model.py` 定義、日期為 `YYYY-MM-DD` ISO 格式、空值或隱藏欄位（如 `isHidden=True`）已正確處理。
   - **Error Handler 驗證**：驗證對 `<Provider>Client` 傳入非法參數或發生連線/HTTP 錯誤時，重試機制與例外拋出行為符合預期。

---

## 7. Git Commit 與 Pull Request (PR) 規範

### 7.1 Commit 訊息規範 (Conventional Commits)
- 一律遵循國際通用的 **Conventional Commits** 格式，使用**英文小寫**與**祈使句（現在式原形動詞）**撰寫：
  ```text
  <type>: <short summary in English>
  ```
- 常見 `<type>` 分類：
  - `feat`: 新增功能、Provider 或查詢方法（例如 `feat: add tpex provider with get_stock_price`）
  - `fix`: 修正 Bug 或匯入/解析錯誤（例如 `fix: rename module name`）
  - `refactor`: 重構程式碼或共用模組抽離（例如 `refactor: simplify get_list market params and remove type filter`）
  - `test`: 新增或修改 `pytest` 測試案例（例如 `test: add pytest unit tests for twse, tpex, and mops providers`）
  - `docs`: 文件與規範更新（例如 `docs: update AGENTS.md commit and PR guidelines`）
  - `chore`: 套件依賴、設定檔或專案雜項更新
- **拆分原則**：若一次調整涵蓋多個獨立功能層（如「共用模型/工具」、「Provider 實作」、「單元測試」），應按邏輯拆分為多個獨立 Commit，保持每個 Commit 職責單一。

### 7.2 Pull Request (PR) 規範
- **PR 標題 (Title)**：採用與 Commit 相同的 Conventional Commits 英文格式（例如 `feat: add TWSE & TPEx stock price providers and pytest unit tests`）。
- **PR 內容 (Body)**：一律以**簡短英文條列敘述**為主，直接列出本次變更重點與對應檔案路徑，不需冗長描述。
- **PR 內容標準範例 (Template)**：
  ```markdown
  ## Summary
  - Add shared `BaseModel` and `StockPriceItem` (`src/providers/handler/model.py`)
  - Add date and numeric parsing helpers (`format_iso_date`, `to_int`, `to_float`)
  - Add `get_stock_price(symbol, date)` to `TwseClient` (`src/providers/twse`)
  - Add `TpexClient` with `get_stock_price(symbol, date)` (`src/providers/tpex`)
  - Add `pytest` unit tests for `twse`, `tpex`, and `mops` providers (`tests/providers/`)
  ```
