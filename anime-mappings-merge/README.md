# Anime Mappings Merge (`anime-mappings-merge`)

純本機、零依賴的視覺化 JSON 合併工具，用來合併 `bahamut-crawler` 產出的雲端基底 `anime-mappings.json` 與 User 腳本匯出的本地快取 `anime-mappings.json`。

## 使用方式

可選擇[線上開啟 `merge.html`（GitHub Pages）](https://downwarjers.github.io/bahamut-anilist-toolkit/anime-mappings-merge/merge.html)，或直接雙擊開啟本機 `merge.html`（不需安裝套件或啟動伺服器，全程在瀏覽器本機運算）：

1. 左側載入雲端基底 `anime-mappings.json`（拖曳、選擇檔案或貼上 JSON）。
2. 右側載入本地快取 `anime-mappings.json`。
3. 系統會自動聯集新增作品與集數；若有衝突則預設採納本地快取，並可逐筆改選雲端、行內編輯或排除。
4. 點擊「下載 `anime-mappings.json`」即可取得與 `bahamut-crawler/src/store.py` 排序縮排完全一致的結果。
