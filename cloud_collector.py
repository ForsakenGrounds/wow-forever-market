import os
import re
import time
import json
import urllib.request

REALM = "pve-forever-eu"   # "pve-forever-eu", "pvp-forever-eu", "rppvp-forever-eu", "rp-forever-eu"
FACTION = "horde"
ARCHIVE_FILE = "forever_eu_horde_archive.json"

# Сюда можно дописать любые конкретные ID предметов, которые ты хочешь отслеживать гарантированно
CUSTOM_ITEMS = {
    2447:  "peacebloom",
    765:   "silverleaf",
    2770:  "copper-ore",
    2772:  "iron-ore",
    13468: "black-lotus",
    3820:  "stranglekelp",
}

def extract_all_items_from_next_data(obj, found):
    if isinstance(obj, dict):
        item_id = obj.get("item_id") or obj.get("id")
        price = obj.get("min_buyout") or obj.get("minBuyout") or obj.get("buyout") or obj.get("avg_price")
        qty = obj.get("available") or obj.get("total_quantity") or obj.get("quantity") or obj.get("count") or 1

        if isinstance(item_id, int) and item_id >= 20 and isinstance(price, (int, float)) and price > 0:
            if item_id not in found or price < found[item_id]["p"]:
                found[item_id] = {"p": int(price), "v": int(qty) if isinstance(qty, (int, float)) else 1}

        for v in obj.values():
            extract_all_items_from_next_data(v, found)
    elif isinstance(obj, list):
        for item in obj:
            extract_all_items_from_next_data(item, found)

def fetch_entire_auction_house(realm, faction):
    found_items = {}
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    }

    base_path = f"/auctionHouse/forever-eu/{realm}/{faction}"
    base_url = "https://wowauctions.net" + base_path

    # 1. Загружаем главную страницу аукциона и ищем все ссылки на разделы/категории
    req = urllib.request.Request(base_url, headers=headers)
    html = urllib.request.urlopen(req, timeout=25).read().decode("utf-8", errors="ignore")
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    if m:
        extract_all_items_from_next_data(json.loads(m.group(1)), found_items)
    print(f"[Main] Total items: {len(found_items)}")

    # Находим все подпути внутри /auctionHouse/forever-eu/{realm}/{faction}/...
    sub_paths = set(re.findall(r'href=["\'](' + re.escape(base_path) + r'/[^"\'?#]+)["\']', html))
    print(f"Found {len(sub_paths)} sub-links on main page.")

    for path in sorted(sub_paths)[:40]:
        try:
            sub_url = "https://wowauctions.net" + path
            sub_html = urllib.request.urlopen(urllib.request.Request(sub_url, headers=headers), timeout=20).read().decode("utf-8", errors="ignore")
            sm = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', sub_html, re.S)
            if sm:
                before = len(found_items)
                extract_all_items_from_next_data(json.loads(sm.group(1)), found_items)
                added = len(found_items) - before
                if added > 0:
                    print(f"  [+] {path}: +{added} items (total: {len(found_items)})")
            time.sleep(0.5)
        except Exception as e:
            print(f"  [!] {path}: {e}")

    # 2. Докачиваем гарантированный список CUSTOM_ITEMS
    for item_id, slug in CUSTOM_ITEMS.items():
        if item_id in found_items:
            continue
        try:
            item_url = f"{base_url}/{slug}-{item_id}"
            i_html = urllib.request.urlopen(urllib.request.Request(item_url, headers=headers), timeout=20).read().decode("utf-8", errors="ignore")
            im = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', i_html, re.S)
            if im:
                extract_all_items_from_next_data(json.loads(im.group(1)), found_items)
            time.sleep(0.5)
        except Exception:
            pass

    return found_items

def main():
    archive = {}
    if os.path.exists(ARCHIVE_FILE):
        with open(ARCHIVE_FILE, "r", encoding="utf-8") as f:
            archive = json.load(f)

    now = int(time.time())
    snapshot = fetch_entire_auction_house(REALM, FACTION)
    print(f"Total active items captured: {len(snapshot)}")

    for item_id, stats in snapshot.items():
        key = str(item_id)
        archive.setdefault(key, [])
        archive[key].append({"t": now, "p": stats["p"], "v": stats["v"]})
        archive[key] = archive[key][-720:]

    with open(ARCHIVE_FILE, "w", encoding="utf-8") as f:
        json.dump(archive, f, separators=(",", ":"))

if __name__ == "__main__":
    main()
