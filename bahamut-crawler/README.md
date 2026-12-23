# Bahamut Crawler (`bahamut-crawler`)

自動抓取巴哈姆特動畫瘋作品與集數 SN，並比對 AniList 產生與更新 `anime-mappings.json`。

## 一鍵執行（Windows）

直接雙擊 `bahamut-crawler/run.bat`（會自動呼叫 `run.ps1`），按下 `Enter` 即可執行預設的 `latest` 模式（掃描前 10 頁新上架與更新作品），也支援切換 `recent`、`--sn` 單筆補抓、`full` 與 `--dry-run` 測試。

## 命令列使用

```powershell
# 1. 近期新上架／重新上架與集數更新（預設抓前 10 頁並跳過已收錄且無變動者）
.\.venv\Scripts\python.exe main.py --mode latest --pages 10

# 2. 指定單筆或多筆 SN 補抓（跳過列表掃描）
.\.venv\Scripts\python.exe main.py --sn 51930 12906

# 3. 僅抓近 3 個月開播新番 + 既有連載中作品
.\.venv\Scripts\python.exe main.py --mode recent --months 3

# 4. 首次全量建立完整資料
.\.venv\Scripts\python.exe main.py --mode full

# 5. 測試（不寫入檔案，僅處理前 5 部）
.\.venv\Scripts\python.exe main.py --mode latest --pages 2 --limit 5 --dry-run
```

## 資料夾結構與設定 (`config.json`)

所有輸入與輸出資料集中管理於 `bahamut-crawler/data/`：
- `data/input/`：放置外部匯入或手動提供的基底 `anime-mappings.json` 與 `crawler_state.json`。
- `data/output/`：集中輸出 `anime-mappings.json`、`crawler_state.json`、`unmatched.json` 與 `archive/`。所有輸出 JSON 均會依 ID／集數從小到大排序，方便後續比對與合併。
- **與使用者腳本的關係**：本工具輸出的 `data/output/anime-mappings.json` 是**爬蟲基底層**；在 GitHub Actions（`weekly-crawler.yml`）中會自動透過 `scripts/build_db.py` 將它與人工修正層 `bahamut-anime-to-anilist-sync/data/manual-overrides.json` 合併，產出給所有使用者腳本讀取的最終發佈檔 `bahamut-anime-to-anilist-sync/data/anime-mappings.json`。
- `--base-source`：`auto`（預設，若 `data/input/` 有檔案則優先讀取，否則接續 `data/output/`）、`input` 或 `output`。

`config.json` 主要欄位：
- `mode`: `"latest"`、`"recent"` 或 `"full"`
- `latest_pages`: `latest` 模式下掃描的最大頁數（預設 `10`）
- `recent_months`: `recent` 模式下要回溯的月數（預設 `3`）
- `input_dir`: 輸入基底資料夾（預設 `data/input`）
- `output_path` / `unmatched_path` / `state_path`: 集中輸出路徑（預設位於 `data/output/`）
- `fetch_syoboi`: 是否從 MyAnimeList 頁面補齊 `mappings.syoboiTid`（預設 `true`，可用 `--skip-syoboi` 暫時跳過；已有快取者不會重複請求）
