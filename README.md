# Bahamut AniList Toolkit

整合**巴哈姆特動畫瘋同步腳本**、**自動化增量爬蟲**與**視覺化 JSON 合併工具**的 Monorepo，協助你自動化維護動畫瘋與 AniList 之間的系列與集數對應資料庫 (`anime-info.json`)。

## 工具組成

| 目錄 | 說明 |
| :--- | :--- |
| [`bahamut-anime-to-anilist-sync/`](./bahamut-anime-to-anilist-sync/) | Tampermonkey / Violentmonkey 使用者腳本（TypeScript + Preact + Vite），自動同步動畫瘋觀看進度至 AniList，並支援維護者模式一鍵回傳修正至雲端。 |
| [`bahamut-crawler/`](./bahamut-crawler/) | Python 自動化爬蟲，支援 `latest` 增量掃描新上架與連載中作品，比對 AniList / MAL / Syoboi 並產生有序的 `anime-data.json`。 |
| [`anime-info-merge/`](./anime-info-merge/) | 純本機、零依賴的視覺化 HTML JSON 合併工具（`merge.html`），作為離線檢查與手動合併備援。 |

## 自動化資料架構

本專案採用**雙層資料架構**，將爬蟲產出與維護者手動修正分離，徹底避免頻繁修改大型 JSON 的 Git 合併衝突：

```mermaid
flowchart TD
    C["crawler-data.json + crawler_state.json\n(每週增量爬蟲維護)"] --> B["scripts/build_db.py\n語意合併與排序"]
    M["manual-overrides.json\n(維護者手動覆寫，權重最高)"] --> B
    B --> OUT["bahamut-anime-to-anilist-sync/data/anime-info.json\n(公開供所有使用者腳本讀取)"]

    US["bahamut-sync 維護者模式\n(本地 GM_setValue PAT)"] -->|repository_dispatch| SYNC["sync-override.yml\n直推 main"]
    SYNC --> M

    CRON["weekly-crawler.yml\n(每週一 04:00 UTC+8)"] --> C
    CRON -->|單一滾動 PR + Markdown 摘要| PR["bot/crawler-update → main"]
```

- **一般使用者**：腳本預設直接讀取公開的 `anime-info.json`，並可自行調整瀏覽器本地快取；原始碼中**不包含任何金鑰**，也不具備寫入雲端權限。
- **維護者一鍵回傳**：在腳本「設定 → 維護者模式 (進階)」填入僅授權本 Repo `Actions / Contents: Read & Write` 的 GitHub Fine-grained PAT（僅儲存於本地 `GM_setValue`），即可將修正直接回傳至 `manual-overrides.json` 並自動重建 `anime-info.json`。

## GitHub Actions 工作流

- [`.github/workflows/weekly-crawler.yml`](./.github/workflows/weekly-crawler.yml)：每週定時執行 `latest` 增量爬蟲，並以單一滾動 PR (`bot/crawler-update`) 附上新增作品、集數更新與 `unmatched` 清單供確認後合併。亦支援手動觸發並指定 `mode`、`pages` 或 `sn`。
- [`.github/workflows/sync-override.yml`](./.github/workflows/sync-override.yml)：接收來自腳本維護者模式的 `repository_dispatch` (`sync-manual-override`)，將手動修正合併進 `manual-overrides.json` 後重建 `anime-info.json` 並推送至 `main`。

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
