import os
import re
import time
import json
import urllib.request

REALM = "pve-forever-eu"   # "pve-forever-eu", "pvp-forever-eu", "rppvp-forever-eu", "rp-forever-eu"
FACTION = "horde"
ARCHIVE_FILE = "forever_eu_horde_archive.json"

def extract_all_items_from_next_data(obj, found):
    if isinstance(obj, dict):
        # Ищем словари, похожие на запись предмета с аукциона (есть ID и цена)
        item_id = obj.get("item_id") or obj.get("id")
        price = obj.get("min_buyout") or obj.get("minBuyout") or obj.get("buyout") or obj.get("avg_price")
        qty = obj.get("available") or obj.get("total_quantity") or obj.get("quantity") or obj.get("count") or 1

        if isinstance(item_id, int) and item_id > 0 and isinstance(price, (int, float)) and price > 0:
            # Исключаем служебные ID самого аукционного дома (обычно < 20)
            if item_id >= 20:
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

    # Проверяем главную страницу аукциона и популярные категории/страницы пагинации
    urls_to_scan = [
        "/".join(["https:/", "www.wowauctions.net", "auctionHouse", "forever-eu", realm, faction]),
    ]
    for page in range(1, 25):
        urls_to_scan.append(
            "/".join(["https:/", "www.wowauctions.net", "auctionHouse", "forever-eu", realm, faction]) + f"?page={page}"
        )

    for idx, url in enumerate(urls_to_scan):
        try:
            req = urllib.request.Request(url, headers=headers)
            html = urllib.request.urlopen(req, timeout=25).read().decode("utf-8", errors="ignore")
            m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
            if not m:
                continue
            data = json.loads(m.group(1))
            before = len(found_items)
            extract_all_items_from_next_data(data, found_items)
            added = len(found_items) - before
            print(f"[Page {idx}] +{added} new items (total: {len(found_items)})")
            # Если на очередной странице новых предметов больше нет — пагинация закончилась
            if idx >= 2 and added == 0:
                break
            time.sleep(0.8)
        except Exception as e:
            print(f"[Page {idx}] Stopped or error: {e}")
            break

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
        # Храним до 720 часов (30 дней) на каждый предмет, чтобы файл оставался компактным
        archive[key] = archive[key][-720:]

    with open(ARCHIVE_FILE, "w", encoding="utf-8") as f:
        json.dump(archive, f, separators=(",", ":"))

if __name__ == "__main__":
    main()
