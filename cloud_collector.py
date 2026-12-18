import os
import re
import time
import json
import urllib.request

REALM = "pve-forever-eu"   # "pve-forever-eu", "pvp-forever-eu", "rppvp-forever-eu", "rp-forever-eu"
FACTION = "horde"

WATCHLIST_ITEMS = {
    2447:  "peacebloom",
    765:   "silverleaf",
    2770:  "copper-ore",
    2772:  "iron-ore",
    13468: "black-lotus",
    3820:  "stranglekelp",
}

ARCHIVE_FILE = "forever_eu_horde_archive.json"

def fetch_item_page_stats(realm, faction, item_id, item_slug):
    url = "/".join(["https:/", "www.wowauctions.net", "auctionHouse", "forever-eu", realm, faction, f"{item_slug}-{item_id}"])
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        }
    )

    html = urllib.request.urlopen(req, timeout=25).read().decode("utf-8", errors="ignore")
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    if not m:
        return None

    data = json.loads(m.group(1))
    page_props = data.get("props", {}).get("pageProps", {})
    item_block = page_props.get("item", {})
    stats = item_block.get("stats", {})

    min_buyout = stats.get("min_buyout") or stats.get("avg_price")
    qty = stats.get("available") or stats.get("total_quantity") or stats.get("quantity") or 1
    median_30d = stats.get("median_30d")

    if not min_buyout or min_buyout <= 0:
        return None

    return {
        "p": int(min_buyout),
        "v": int(qty),
        "median_30d": int(median_30d) if median_30d else None,
    }

def main():
    archive = {}
    if os.path.exists(ARCHIVE_FILE):
        with open(ARCHIVE_FILE, "r", encoding="utf-8") as f:
            archive = json.load(f)

    now = int(time.time())
    for item_id, slug in WATCHLIST_ITEMS.items():
        try:
            res = fetch_item_page_stats(REALM, FACTION, item_id, slug)
            if res:
                key = str(item_id)
                archive.setdefault(key, [])
                if len(archive[key]) == 0 and res.get("median_30d"):
                    archive[key].append({"t": now - 86400, "p": res["median_30d"], "v": res["v"]})

                archive[key].append({"t": now, "p": res["p"], "v": res["v"]})
                # Храним последние 1440 часов (60 дней 24/7 истории)
                archive[key] = archive[key][-1440:]
                print(f"[+] {slug} ({item_id}): min={res['p']}c, qty={res['v']}")
            time.sleep(1.0)
        except Exception as e:
            print(f"[!] Error on {slug} ({item_id}): {e}")

    with open(ARCHIVE_FILE, "w", encoding="utf-8") as f:
        json.dump(archive, f, indent=2)

if __name__ == "__main__":
    main()
