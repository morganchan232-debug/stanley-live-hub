#!/usr/bin/env python3
"""
赤柱實時資訊站 Stanley Live Hub - 每小時自動抓取腳本
零外部依賴（Python 標準庫）。用 Google News RSS (zh-HK) 查赤柱相關新聞，
分 market（聖誕市集）/ traffic（交通）/ breaking（突發）三類，去重後輸出 data.json。
另外抓政府開放數據：停車場空位（data.gov.hk carpark-info-vacancy）同運輸署
特別交通消息 XML，篩赤柱／南區相關路段。任何一源失敗只影響嗰欄，唔會成個死。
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


# ---------- 停車場空位（政府開放數據） ----------
PARKING_BASE = (
    "https://api.data.gov.hk/v1/carpark-info-vacancy"
    "?vehicleTypes=privateCar&extent=114.18,22.20,114.23,22.24&lang=zh_TW&data="
)


def fetch_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 StanleyLiveHubBot/1.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_parking():
    """回傳 (parking_list, error_or_None)。vacancy=-1 代表冇即時數據，照實輸出。"""
    try:
        info = {r["park_Id"]: r for r in fetch_json(PARKING_BASE + "info").get("results", [])}
        vacancy = {r["park_Id"]: r for r in fetch_json(PARKING_BASE + "vacancy").get("results", [])}
    except Exception as exc:
        return [], f"parking: {exc}"
    out = []
    for park_id, r in info.items():
        vac_entries = (vacancy.get(park_id) or {}).get("privateCar") or []
        vac = vac_entries[0] if vac_entries else {}
        out.append({
            "id": park_id,
            "name": r.get("name") or park_id,
            "address": r.get("displayAddress") or "",
            "lat": r.get("latitude"),
            "lng": r.get("longitude"),
            "opening_status": r.get("opening_status") or "",
            "vacancy": vac.get("vacancy"),          # -1 = 冇即時數據，None = 冇紀錄
            "vacancy_type": vac.get("vacancy_type") or "",  # A=有數據 C=關閉
            "lastupdate": vac.get("lastupdate") or "",
            "website": r.get("website") or "",
        })
    # 有空位數據嘅排先，其次開緊嘅
    out.sort(key=lambda x: (x["vacancy"] is None or x["vacancy"] < 0, x["opening_status"] != "OPEN"))
    return out, None


# ---------- 運輸署特別交通消息 ----------
TRAFFIC_NEWS_URL = "https://resource.data.one.gov.hk/td/tc/specialtrafficnews.xml"
# 路段 -> 大約座標（地圖標記用；對唔到就唔標，唔亂估位置）
ROAD_COORDS = [
    ("赤柱廣場", 22.2201, 114.2092),
    ("佳美道", 22.2201, 114.2092),
    ("赤柱大街", 22.2186, 114.2110),
    ("赤柱村道", 22.2195, 114.2125),
    ("赤柱炮台道", 22.2140, 114.2140),
    ("東頭灣道", 22.2210, 114.2160),
    ("赤柱峽道", 22.2350, 114.2050),
    ("淺水灣道", 22.2430, 114.1980),
    ("深水灣道", 22.2470, 114.1880),
    ("香島道", 22.2430, 114.1850),
    ("大潭道", 22.2450, 114.2150),
    ("大潭水塘道", 22.2370, 114.2230),
    ("黃泥涌峽道", 22.2600, 114.1970),
    ("司徒拔道", 22.2580, 114.1830),
    ("南風道", 22.2480, 114.1780),
    ("香港仔隧道", 22.2500, 114.1780),
    ("薄扶林道", 22.2620, 114.1350),
    ("赤柱", 22.2201, 114.2092),
]
ACCIDENT_RE = re.compile(r"交通意外|意外|車輛故障|故障車輛")


def fetch_traffic_incidents():
    """回傳 (incidents_list, error_or_None)。只留赤柱／南區相關路段。"""
    try:
        req = urllib.request.Request(
            TRAFFIC_NEWS_URL, headers={"User-Agent": "Mozilla/5.0 StanleyLiveHubBot/1.0"}
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            root = ET.fromstring(resp.read())
    except Exception as exc:
        return [], f"traffic_incidents: {exc}"
    ns = {"t": "http://data.one.gov.hk/td"}
    out = []
    for msg in root.findall("t:message", ns):
        text = re.sub(r"\s+", " ", (msg.findtext("t:ChinText", namespaces=ns) or "")).strip()
        if not text:
            continue
        road = lat = lng = None
        for name, la, ln in ROAD_COORDS:
            if name in text:
                road, lat, lng = name, la, ln
                break
        if road is None:
            continue
        out.append({
            "id": (msg.findtext("t:msgID", namespaces=ns) or "").strip(),
            "text": text,
            "road": road,
            "lat": lat,
            "lng": lng,
            "is_accident": bool(ACCIDENT_RE.search(text)),
            "status": (msg.findtext("t:CurrentStatus", namespaces=ns) or "").strip(),
            "reference_date": (msg.findtext("t:ReferenceDate", namespaces=ns) or "").strip(),
        })
    return out, None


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

    if not items and errors:
        # 全部查詢失敗（例如 Google News 503）就保留上一版新聞，唔好清走個站
        try:
            with open(OUTPUT, encoding="utf-8") as fh:
                prev = json.load(fh)
            items = prev.get("items") or []
            for i in items:
                dt = parse_pub_date(i.get("pubDate") or "") or None
                try:
                    i["_ts"] = datetime.datetime.fromisoformat(i["pubDate"]).timestamp()
                except Exception:
                    i["_ts"] = 0
            if items:
                errors.append("news: all queries failed, kept previous items")
        except Exception:
            pass

    cutoff = (datetime.datetime.now(HK_TZ) - datetime.timedelta(days=21)).timestamp()
    items = [i for i in items if i["_ts"] >= cutoff]  # 無日期/epoch舊聞一律唔收
    items.sort(key=lambda x: x["_ts"], reverse=True)
    items = items[:MAX_ITEMS]
    for item in items:
        item.pop("_ts", None)

    counts = {"market": 0, "traffic": 0, "breaking": 0}
    for item in items:
        counts[item["category"]] = counts.get(item["category"], 0) + 1

    parking, parking_err = fetch_parking()
    incidents, incidents_err = fetch_traffic_incidents()
    if parking_err:
        errors.append(parking_err)
    if incidents_err:
        errors.append(incidents_err)

    payload = {
        "updated_at": datetime.datetime.now(HK_TZ).isoformat(timespec="seconds"),
        "counts": counts,
        "items": items,
        "parking": parking,
        "parking_error": parking_err,
        "traffic_incidents": incidents,
        "traffic_incidents_error": incidents_err,
    }
    with open(OUTPUT, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
        fh.write("\n")

    print(f"Wrote {OUTPUT}: {len(items)} items {counts}, "
          f"parking {len(parking)}, incidents {len(incidents)}")
    for err in errors:
        print(f"WARN query failed: {err}")


if __name__ == "__main__":
    main()
