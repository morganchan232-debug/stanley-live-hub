#!/usr/bin/env python3
"""
赤柱實時資訊站 Stanley Live Hub - 每小時自動抓取腳本
零外部依賴（Python 標準庫）。用 Google News RSS (zh-HK) 查赤柱相關新聞，
分 market（聖誕市集）/ traffic（交通）/ breaking（突發）三類，去重後輸出 data.json。
冇抓到就輸出空清單，唔會作假數據。
"""

import datetime
import email.utils
import hashlib
import html
import json
import os
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

HK_TZ = datetime.timezone(datetime.timedelta(hours=8))
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
OUTPUT = os.path.join(BASE_DIR, "data.json")
MAX_ITEMS = 60


def rss_url(query: str) -> str:
    return (
        "https://news.google.com/rss/search?q="
        + urllib.parse.quote(query)
        + "&hl=zh-HK&gl=HK&ceid=HK:zh-Hant"
    )


# (分類, 查詢) — 每類多條查詢互相補充，之後去重
QUERIES = [
    ("market", '"赤柱聖誕市集" OR "赤柱市集"'),
    ("market", '赤柱廣場 聖誕 OR 美利樓 聖誕 OR 赤柱 聖誕市集'),
    ("traffic", '"赤柱交通" OR 赤柱 巴士 OR 赤柱 塞車'),
    ("traffic", '"淺水灣道" OR "赤柱峽道" OR "赤柱村道" OR "佳美道"'),
    ("breaking", '"赤柱" 突發 OR 赤柱 警方 OR 赤柱 意外'),
    ("breaking", '"赤柱" when:2d'),
]

# 必須同赤柱一帶有關先收
RELEVANT = ["赤柱", "淺水灣道", "佳美道", "美利樓", "卜公碼頭", "stanley"]
# 排除地產／馬經等唔相關內容
EXCLUDE_REGEX = re.compile(
    r"racing\.on\.cc|馬經|派彩|地產|樓市|新盤|樓盤|呎價|示範單位|成交價|置業|按揭|豪宅|二手樓|易手|放售|搵樓|洋房|招標|售價|意向價|市值|獨立屋|複式|萬呎|呎",
    re.IGNORECASE,
)

MARKET_KW = re.compile(r"聖誕|市集|美利樓|赤柱廣場|打卡|攤位|節慶|嘉年華")
TRAFFIC_KW = re.compile(r"交通|巴士|小巴|塞車|車龍|封閉|封路|改道|停車場|淺水灣道|赤柱峽道|赤柱村道|佳美道|運輸署|班次")
BREAKING_KW = re.compile(r"突發|意外|警方|警員|拘捕|火警|受傷|死亡|墮海|搜救|失蹤|爆竊|搶劫|襲擊")


def classify(title: str, summary: str, hint: str) -> str:
    text = f"{title} {summary}"
    # 突發優先：有意外／警方字眼先歸突發，避免交通查詢撈到嘅事故被當普通交通
    if BREAKING_KW.search(text):
        return "breaking"
    if re.search(r"交通安排|封路|行人專用區|塞車|車龍|改道", text):
        return "traffic"
    if MARKET_KW.search(text):
        return "market"
    if TRAFFIC_KW.search(text):
        return "traffic"
    return hint


def strip_html(raw: str) -> str:
    text = re.sub(r"<[^>]+>", " ", raw or "")
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def parse_pub_date(raw: str):
    if raw:
        try:
            dt = email.utils.parsedate_to_datetime(raw)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=datetime.timezone.utc)
            return dt.astimezone(HK_TZ)
        except Exception:
            pass
    return None


def fetch_feed(category_hint: str, query: str):
    req = urllib.request.Request(
        rss_url(query),
        headers={"User-Agent": "Mozilla/5.0 StanleyLiveHubBot/1.0"},
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        root = ET.fromstring(resp.read())

    results = []
    for item in root.findall(".//item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        summary = strip_html(item.findtext("description") or "")
        pub_dt = parse_pub_date((item.findtext("pubDate") or "").strip())
        source_el = item.find("source")
        source = (source_el.text or "").strip() if source_el is not None else ""

        if not title or not link:
            continue
        if not source and " - " in title:
            title, source = [p.strip() for p in title.rsplit(" - ", 1)]
        elif source and title.endswith(f" - {source}"):
            title = title[: -len(f" - {source}")].strip()
        if not source:
            source = "新聞傳媒"

        combined = f"{title} {summary}".lower()
        if not any(k in combined for k in RELEVANT):
            continue
        if EXCLUDE_REGEX.search(f"{title} {summary} {link}"):
            continue

        # Google News 摘要多數只係重複標題＋來源，咁就唔好當摘要顯示
        if summary and (title in summary or len(summary) < 20):
            summary = ""
        if len(summary) > 200:
            summary = summary[:200].rstrip() + "…"

        results.append({
            "id": hashlib.md5(link.encode("utf-8")).hexdigest()[:12],
            "category": classify(title, summary, category_hint),
            "source": source,
            "title": title,
            "link": link,
            "summary": summary,
            "pubDate": pub_dt.isoformat() if pub_dt else None,
            "_ts": pub_dt.timestamp() if pub_dt else 0,
        })
    return results


def main():
    seen_links = set()
    seen_titles = set()
    items = []
    errors = []
    for hint, query in QUERIES:
        try:
            for item in fetch_feed(hint, query):
                title_key = re.sub(r"\W+", "", item["title"].lower())
                if item["link"] in seen_links or title_key in seen_titles:
                    continue
                seen_links.add(item["link"])
                seen_titles.add(title_key)
                items.append(item)
        except Exception as exc:  # 單一查詢失敗唔好拖冧成個更新
            errors.append(f"{query}: {exc}")

    cutoff = (datetime.datetime.now(HK_TZ) - datetime.timedelta(days=21)).timestamp()
    items = [i for i in items if i["_ts"] >= cutoff]  # 無日期/epoch舊聞一律唔收
    items.sort(key=lambda x: x["_ts"], reverse=True)
    items = items[:MAX_ITEMS]
    for item in items:
        item.pop("_ts", None)

    counts = {"market": 0, "traffic": 0, "breaking": 0}
    for item in items:
        counts[item["category"]] = counts.get(item["category"], 0) + 1

    payload = {
        "updated_at": datetime.datetime.now(HK_TZ).isoformat(timespec="seconds"),
        "counts": counts,
        "items": items,
    }
    with open(OUTPUT, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
        fh.write("\n")

    print(f"Wrote {OUTPUT}: {len(items)} items {counts}")
    for err in errors:
        print(f"WARN query failed: {err}")


if __name__ == "__main__":
    main()
