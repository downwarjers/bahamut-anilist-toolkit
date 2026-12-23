# Bahamut AniList Toolkit

整合**巴哈姆特動畫瘋同步腳本**、**自動化增量爬蟲**與**視覺化 JSON 合併工具**的 Monorepo，協助你自動化維護動畫瘋與 AniList 之間的系列與集數對應資料庫 (`anime-mappings.json`)。

## 工具組成

| 目錄 | 說明 |
| :--- | :--- |
| [`bahamut-anime-to-anilist-sync/`](./bahamut-anime-to-anilist-sync/) | Tampermonkey / Violentmonkey 使用者腳本（TypeScript + Preact + Vite），自動同步動畫瘋觀看進度至 AniList，並支援維護者模式一鍵回傳修正至雲端。 |
| [`bahamut-crawler/`](./bahamut-crawler/) | Python 自動化爬蟲，支援 `latest` 增量掃描新上架與連載中作品，比對 AniList / MAL / Syoboi 並產生有序的 `anime-mappings.json`。 |
| [`anime-mappings-merge/`](./anime-mappings-merge/) | 純本機、零依賴的視覺化 HTML JSON 合併工具（`merge.html`），作為離線檢查與手動合併備援。 |

### 快速使用連結

- **Userscript 一鍵安裝**：[安裝 `bahamut-anime-to-anilist-sync.user.js`](https://raw.githubusercontent.com/downwarjers/bahamut-anilist-toolkit/main/bahamut-anime-to-anilist-sync/bahamut-sync/dist/bahamut-anime-to-anilist-sync.user.js)（Tampermonkey / Violentmonkey）
- **JSON 視覺化合併工具**：[線上開啟 `merge.html`](https://downwarjers.github.io/bahamut-anilist-toolkit/anime-mappings-merge/merge.html)（純瀏覽器本機運算，不會上傳資料）

## 自動化資料架構

本專案採用**雙層資料架構**，將「爬蟲自動抓到的資料」與「維護者手動修正」分離管理，再透過 [`bahamut-crawler/scripts/build_db.py`](./bahamut-crawler/scripts/build_db.py) 語意合併成最終對外發佈的 `anime-mappings.json`。這樣既不會被爬蟲蓋掉人工修正，也能避免頻繁修改大型 JSON 的 Git 合併衝突。

### 三個 JSON 檔案的角色與關係

| 檔案路徑 | 層級角色 | 由誰更新 | 是否直接給腳本讀取 |
| :--- | :--- | :--- | :--- |
| `bahamut-crawler/data/output/anime-mappings.json` | **爬蟲基底層** | `weekly-crawler.yml` 每週自動更新（或本機執行爬蟲） | 否（作為合併來源之一） |
| `bahamut-anime-to-anilist-sync/data/manual-overrides.json` | **人工修正層**（權重最高） | 維護者從腳本「一鍵回傳」觸發 `sync-override.yml` 更新 | 否（覆蓋爬蟲結果，避免被洗掉） |
| `bahamut-anime-to-anilist-sync/data/anime-mappings.json` | **最終發佈層** | 上述**兩條路徑**最後都會自動執行 `build_db.py` 重新產生 | **是**（所有使用者腳本預設讀取此檔） |

```mermaid
flowchart TD
    C["bahamut-crawler/data/output/anime-mappings.json\n(爬蟲基底層)"] --> B["scripts/build_db.py\n語意合併與排序"]
    M["bahamut-anime-to-anilist-sync/data/manual-overrides.json\n(人工修正層，權重最高)"] --> B
    B --> OUT["bahamut-anime-to-anilist-sync/data/anime-mappings.json\n(最終發佈層：公開供所有使用者腳本讀取)"]

    US["bahamut-sync 維護者模式\n(本地 GM_setValue PAT)"] -->|repository_dispatch| SYNC["sync-override.yml\n合併並重建後直推 main"]
    SYNC --> M
    SYNC --> OUT

    CRON["weekly-crawler.yml\n(每週一 04:00 UTC+8)"] --> C
    CRON -->|合併並重建後開單一滾動 PR| PR["bot/crawler-update → main"]
    PR -->|"人工確認摘要後 Merge"| OUT
```

- **一般使用者**：腳本預設直接讀取公開的 `anime-mappings.json`，並可自行調整瀏覽器本地快取；原始碼中**不包含任何金鑰**，也不具備寫入雲端權限。
- **維護者一鍵回傳**：在腳本「設定 → 維護者模式 (進階)」填入僅授權本 Repo `Actions / Contents: Read & Write` 的 GitHub Fine-grained PAT（僅儲存於本地 `GM_setValue`），即可將修正直接回傳至 `manual-overrides.json` 並自動重建 `anime-mappings.json`。

## GitHub Actions 工作流

- [`.github/workflows/weekly-crawler.yml`](./.github/workflows/weekly-crawler.yml)：每週定時執行 `latest` 增量爬蟲，並以單一滾動 PR (`bot/crawler-update`) 附上新增作品、集數更新與 `unmatched` 清單供確認後合併。亦支援手動觸發並指定 `mode`、`pages` 或 `sn`。
- [`.github/workflows/sync-override.yml`](./.github/workflows/sync-override.yml)：接收來自腳本維護者模式的 `repository_dispatch` (`sync-manual-override`)，將手動修正合併進 `manual-overrides.json` 後重建 `anime-mappings.json` 並推送至 `main`。
- [`.github/workflows/deploy-pages.yml`](./.github/workflows/deploy-pages.yml)：依 Repo 階層部署純靜態頁面至 GitHub Pages：
  - AniList OAuth Redirect URL：`https://downwarjers.github.io/bahamut-anilist-toolkit/bahamut-anime-to-anilist-sync/anilist-auth.html`
  - JSON 視覺化合併工具：`https://downwarjers.github.io/bahamut-anilist-toolkit/anime-mappings-merge/merge.html`

## 本機開發與測試

### 爬蟲與資料庫建置 (`bahamut-crawler`)

```powershell
cd bahamut-crawler
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe main.py --mode latest --pages 10
```

### 使用者腳本 (`bahamut-anime-to-anilist-sync/bahamut-sync`)

```powershell
cd bahamut-anime-to-anilist-sync/bahamut-sync
pnpm test
pnpm build
```

## 授權條款

本專案採用 [MIT License](./LICENSE)。
