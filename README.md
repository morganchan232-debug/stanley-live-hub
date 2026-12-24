# 赤柱實時資訊站 | Stanley Live Hub

赤柱聖誕市集、交通同突發新聞聚合站。設計源自 Chan 喺 Gemini 整嘅原版，
但所有資訊改用真數據：`fetch_news.py` 每小時用 Google News RSS（zh-HK）
抓「赤柱聖誕市集／赤柱交通／赤柱突發」等關鍵字，分 market / traffic / breaking
三類、去重、只收近 21 日；另外抓政府開放數據停車場空位
（data.gov.hk `carpark-info-vacancy`，赤柱一帶私家車位）同運輸署特別交通消息
XML（`resource.data.one.gov.hk/td/tc/specialtrafficnews.xml`，篩赤柱／南區路段、
標明交通意外、路段座標對照），一齊輸出 `data.json`
（`items` / `parking` / `traffic_incidents`）。任何一源失敗只影響嗰欄；
新聞全部查詢失敗會保留上一版，唔會清走個站。
`index.html` 載入 `data.json` 顯示，連 Leaflet + OpenStreetMap 地圖標記
停車場空位同交通意外。Facebook / Instagram / Threads / 小紅書要登入，
唔自動抓帖文，只提供「赤柱聖誕市集／赤柱交通」搜尋直達卡。

原則：冇資料寫「暫時冇資料」，唔作人流、停車位或通告數字。

## 檔案
- `index.html` — 前端（停車場空位、交通意外地圖、社交平台直達卡、分類／來源篩選、關鍵字搜尋、交通路線速查）
- `fetch_news.py` — 抓新聞＋停車場＋交通消息腳本（Python 標準庫，零依賴）
- `data.json` — 最新數據（`updated_at`、`counts`、`items[]`、`parking[]`、`traffic_incidents[]`）
- `.github/workflows/hourly.yml` — 每小時 :11 自動更新 `data.json`（有變先 commit）

## 本地測試
```bash
python3 fetch_news.py
python3 -m http.server 8000   # 開 http://localhost:8000
```

## 部署
GitHub Pages：Settings → Pages → Deploy from a branch → `main` / root。
