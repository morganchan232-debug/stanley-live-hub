# 赤柱實時資訊站 | Stanley Live Hub

赤柱聖誕市集、交通同突發新聞聚合站。設計源自 Chan 喺 Gemini 整嘅原版，
但所有資訊改用真數據：`fetch_news.py` 每小時用 Google News RSS（zh-HK）
抓「赤柱聖誕市集／赤柱交通／赤柱突發」等關鍵字，分 market / traffic / breaking
三類、去重、只收近 21 日，輸出 `data.json`；`index.html` 載入 `data.json` 顯示。

原則：冇資料寫「暫時冇資料」，唔作人流、停車位或通告數字。

## 檔案
- `index.html` — 前端（分類／來源篩選、關鍵字搜尋、一鍵直達搜尋、交通路線速查）
- `fetch_news.py` — 抓新聞腳本（Python 標準庫，零依賴）
- `data.json` — 最新新聞數據（`updated_at`、`counts`、`items[]`）
- `.github/workflows/hourly.yml` — 每小時 :11 自動更新 `data.json`（有變先 commit）

## 本地測試
```bash
python3 fetch_news.py
python3 -m http.server 8000   # 開 http://localhost:8000
```

## 部署
GitHub Pages：Settings → Pages → Deploy from a branch → `main` / root。
