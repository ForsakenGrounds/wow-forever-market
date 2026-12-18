import os
import re
import time
import json
import urllib.request

REALM = "pve-forever-eu"   # "pve-forever-eu", "pvp-forever-eu", "rppvp-forever-eu", "rp-forever-eu"
FACTION = "horde"
ARCHIVE_FILE = "forever_eu_horde_archive.json"
ACTIVE_IDS_FILE = "catalog_cache.json"

SCAN_BATCH_SIZE = 300

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

def fetch_text(url):
    req = urllib.request.Request(url, headers=HEADERS)
    return urllib.request.urlopen(req, timeout=20).read().decode("utf-8", errors="ignore")

def extract_items_from_next_data(data, found, fallback_item_id=None):
    # 1. Проверяем формат страницы конкретного предмета (pageProps.item.stats)
    if isinstance(data, dict):
        page_props = data.get("props", {}).get("pageProps", {})
        item_block = page_props.get("item")
        if isinstance(item_block, dict):
            info = item_block.get("item_info") or {}
            stats = item_block.get("stats") or {}
            iid = info.get("id") or info.get("item_id") or fallback_item_id
            price = stats.get("min_buyout") or stats.get("avg_price")
            qty = stats.get("available") or stats.get("total_quantity") or stats.get("quantity") or 1
            if isinstance(iid, int) and iid >= 20 and isinstance(price, (int, float)) and price > 0:
                if iid not in found or price < found[iid]["p"]:
                    found[iid] = {"p": int(price), "v": int(qty) if isinstance(qty, (int, float)) else 1}

    # 2. Рекурсивный обход списков/таблиц на главной странице
    def walk(obj):
        if isinstance(obj, dict):
            item_id = obj.get("item_id") or obj.get("id")
            price = obj.get("min_buyout") or obj.get("minBuyout") or obj.get("buyout") or obj.get("avg_price")
            qty = obj.get("available") or obj.get("total_quantity") or obj.get("quantity") or obj.get("count") or 1

            if isinstance(item_id, int) and item_id >= 20 and isinstance(price, (int, float)) and price > 0:
                if item_id not in found or price < found[item_id]["p"]:
                    found[item_id] = {"p": int(price), "v": int(qty) if isinstance(qty, (int, float)) else 1}

            for v in obj.values():
                walk(v)
        elif isinstance(obj, list):
            for el in obj:
                walk(el)

    walk(data)

def build_classic_id_universe():
    ids = []
    ranges = [
        (700, 9500),
        (10000, 14600),
        (15000, 24500),
    ]
    for start_id, end_id in ranges:
        ids.extend(range(start_id, end_id + 1))
    return ids

def main():
    archive = {}
    if os.path.exists(ARCHIVE_FILE):
        with open(ARCHIVE_FILE, "r", encoding="utf-8") as f:
            archive = json.load(f)

    known_active = set()
    if os.path.exists(ACTIVE_IDS_FILE):
        with open(ACTIVE_IDS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, list):
                known_active = set(int(x) for x in data)
            elif isinstance(data, dict):
                known_active = set(int(x) for x in data.keys())

    now = int(time.time())
    found_items = {}
    base_url = "/".join(["https:/", "www.wowauctions.net", "auctionHouse", "forever-eu", REALM, FACTION])

    try:
        main_html = fetch_text(base_url)
        m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', main_html, re.S)
        if m:
            extract_items_from_next_data(json.loads(m.group(1)), found_items)
        print(f"[Main Page] Captured {len(found_items)} hot items.")
    except Exception as e:
        print(f"[Main Page] Error: {e}")

    universe = build_classic_id_universe()
    slot = int(now // 900)
    start_idx = (slot * SCAN_BATCH_SIZE) % len(universe)

    batch = [universe[(start_idx + i) % len(universe)] for i in range(SCAN_BATCH_SIZE)]
    print(f"[Discovery Batch] Scanning {len(batch)} IDs (range {batch[0]}..{batch[-1]})...")
    for item_id in batch:
        if item_id in found_items:
            continue
        try:
            html = fetch_text(f"{base_url}/item-{item_id}")
            im = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
            if im:
                extract_items_from_next_data(json.loads(im.group(1)), found_items, fallback_item_id=item_id)
            time.sleep(0.25)
        except Exception:
            continue

    priority_list = sorted(known_active - set(found_items.keys()))
    if priority_list:
        p_start = (slot * 150) % len(priority_list)
        p_batch = [priority_list[(p_start + i) % len(priority_list)] for i in range(min(150, len(priority_list)))]
        print(f"[Known Refresh] Updating {len(p_batch)} previously discovered items...")
        for item_id in p_batch:
            try:
                html = fetch_text(f"{base_url}/item-{item_id}")
                im = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
                if im:
                    extract_items_from_next_data(json.loads(im.group(1)), found_items, fallback_item_id=item_id)
                time.sleep(0.25)
            except Exception:
                continue

    known_active.update(found_items.keys())
    print(f"Total items updated this run: {len(found_items)} | Total known active catalog: {len(known_active)}")

    for item_id, stats in found_items.items():
        key = str(item_id)
        archive.setdefault(key, [])
        archive[key].append({"t": now, "p": stats["p"], "v": stats["v"]})
        archive[key] = archive[key][-720:]

    with open(ARCHIVE_FILE, "w", encoding="utf-8") as f:
        json.dump(archive, f, separators=(",", ":"))

    with open(ACTIVE_IDS_FILE, "w", encoding="utf-8") as f:
        json.dump(sorted(known_active), f, separators=(",", ":"))

if __name__ == "__main__":
    main()
