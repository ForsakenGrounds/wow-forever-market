import os
import re
import time
import json
import gzip
import urllib.request

REALM = "pve-forever-eu"   # "pve-forever-eu", "pvp-forever-eu", "rppvp-forever-eu", "rp-forever-eu"
FACTION = "horde"
ARCHIVE_FILE = "forever_eu_horde_archive.json"
CATALOG_FILE = "catalog_cache.json"

# Сколько дополнительных предметов из полного sitemap-каталога проверять за один часовой запуск
BATCH_SIZE_PER_HOUR = 150

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

def fetch_text(url):
    req = urllib.request.Request(url, headers=HEADERS)
    raw = urllib.request.urlopen(req, timeout=25).read()
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    return raw.decode("utf-8", errors="ignore")

def discover_all_item_urls(realm, faction):
    # Проверяем нужно ли обновить кэш каталога (раз в 24 часа)
    if os.path.exists(CATALOG_FILE):
        age = time.time() - os.path.getmtime(CATALOG_FILE)
        if age < 86400:
            with open(CATALOG_FILE, "r", encoding="utf-8") as f:
                cached = json.load(f)
                if len(cached) > 100:
                    print(f"[Catalog] Loaded {len(cached)} items from cache.")
                    return cached

    print("[Catalog] Discovering all items via sitemap.xml...")
    item_map = {}  # str(item_id) -> slug
    target_prefix = f"/auctionHouse/forever-eu/{realm}/{faction}/"

    sitemaps_to_check = ["https://wowauctions.net"]
    visited = set()

    while sitemaps_to_check:
        sm_url = sitemaps_to_check.pop(0)
        if sm_url in visited:
            continue
        visited.add(sm_url)

        try:
            xml = fetch_text(sm_url)
            # Если это индекс сайтмапов — добавляем дочерние sitemap.xml
            for loc in re.findall(r"<loc>(https?://[^<]+)</loc>", xml):
                if loc.endswith(".xml") or loc.endswith(".xml.gz"):
                    if "forever" in loc or "sitemap" in loc:
                        sitemaps_to_check.append(loc)
                elif target_prefix in loc:
                    # Пример: .../horde/black-lotus-13468
                    tail = loc.split(target_prefix, 1)[1].strip("/")
                    m = re.match(r"^([a-z0-9-]+)-(\d+)$", tail)
                    if m:
                        slug, item_id = m.group(1), m.group(2)
                        item_map[item_id] = slug
            time.sleep(0.4)
        except Exception as e:
            print(f"  [!] Sitemap error ({sm_url}): {e}")

    print(f"[Catalog] Discovered {len(item_map)} total items in sitemap!")
    if item_map:
        with open(CATALOG_FILE, "w", encoding="utf-8") as f:
            json.dump(item_map, f, separators=(",", ":"))
    return item_map

def extract_items_from_next_data(obj, found):
    if isinstance(obj, dict):
        item_id = obj.get("item_id") or obj.get("id")
        price = obj.get("min_buyout") or obj.get("minBuyout") or obj.get("buyout") or obj.get("avg_price")
        qty = obj.get("available") or obj.get("total_quantity") or obj.get("quantity") or obj.get("count") or 1

        if isinstance(item_id, int) and item_id >= 20 and isinstance(price, (int, float)) and price > 0:
            if item_id not in found or price < found[item_id]["p"]:
                found[item_id] = {"p": int(price), "v": int(qty) if isinstance(qty, (int, float)) else 1}

        for v in obj.values():
            extract_items_from_next_data(v, found)
    elif isinstance(obj, list):
        for item in obj:
            extract_items_from_next_data(item, found)

def main():
    archive = {}
    if os.path.exists(ARCHIVE_FILE):
        with open(ARCHIVE_FILE, "r", encoding="utf-8") as f:
            archive = json.load(f)

    now = int(time.time())
    found_items = {}
    base_url = f"https://wowauctions.net{REALM}/{FACTION}"

    # 1. Забираем топ активных предметов с главной страницы аукциона
    try:
        main_html = fetch_text(base_url)
        m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', main_html, re.S)
        if m:
            extract_items_from_next_data(json.loads(m.group(1)), found_items)
        print(f"[Main Page] Captured {len(found_items)} hot items.")
    except Exception as e:
        print(f"[Main Page] Error: {e}")

    # 2. Получаем полный каталог из sitemap.xml и берём очередной батч предметов
    catalog = discover_all_item_urls(REALM, FACTION)
    if catalog:
        all_ids = sorted(catalog.keys(), key=lambda x: int(x))
        # Сдвигаем окно каждый час, чтобы за сутки пройти весь каталог целиком
        hour_slot = int(now // 3600)
        start_idx = (hour_slot * BATCH_SIZE_PER_HOUR) % len(all_ids)
        batch_ids = []
        for i in range(min(BATCH_SIZE_PER_HOUR, len(all_ids))):
            batch_ids.append(all_ids[(start_idx + i) % len(all_ids)])

        print(f"[Batch] Scanning {len(batch_ids)} items from full catalog (index {start_idx}..{start_idx + len(batch_ids)})...")
        for item_id_str in batch_ids:
            item_id = int(item_id_str)
            if item_id in found_items:
                continue
            slug = catalog[item_id_str]
            try:
                html = fetch_text(f"{base_url}/{slug}-{item_id}")
                im = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
                if im:
                    extract_items_from_next_data(json.loads(im.group(1)), found_items)
                time.sleep(0.35)
            except Exception:
                continue

    print(f"Total items updated this run: {len(found_items)}")

    for item_id, stats in found_items.items():
        key = str(item_id)
        archive.setdefault(key, [])
        archive[key].append({"t": now, "p": stats["p"], "v": stats["v"]})
        archive[key] = archive[key][-720:]

    with open(ARCHIVE_FILE, "w", encoding="utf-8") as f:
        json.dump(archive, f, separators=(",", ":"))

if __name__ == "__main__":
    main()
