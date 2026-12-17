"""
Generate fake data for the Days-of-Supply project.

Everything here is made up: the brand "DemoWear", SKUs, sales, stock and
production orders. The shape copies how a fashion brand's real data looks:
several marketplaces, size curves (M and L sell most), seasonal styles that
rise or fall, and production orders that are issued for cutting and then
received back from stitching in parts.

Run:  python data/make_data.py      (writes the CSV files next to this script)
"""
import csv
import math
import os
import random
from datetime import date, timedelta

random.seed(7)
HERE = os.path.dirname(os.path.abspath(__file__))

AS_OF = date(2026, 12, 16)          # last day of sales data = "today" for the report
DAYS = 90

# style code, name, category, season, base pieces/day for the whole style, MRP
STYLES = [
    ("TSH", "Cotton T-Shirt", "Men", "All", 36.0, 499),
    ("POLO", "Polo T-Shirt", "Men", "All", 16.0, 799),
    ("TRK", "Track Pants", "Men", "Winter", 24.0, 899),
    ("HOOD", "Fleece Hoodie", "Men", "Winter", 14.0, 1299),
    ("SHT", "Running Shorts", "Men", "Summer", 18.0, 549),
    ("TNK", "Tank Top", "Women", "Summer", 12.0, 399),
]
COLOURS = {"TSH": ["BLK", "WHT"], "POLO": ["NVY", "OLV"], "TRK": ["BLK", "GRY"],
           "HOOD": ["MRN", "BLK"], "SHT": ["BLK", "BLU"], "TNK": ["PNK", "WHT"]}
SIZES = {"S": 0.15, "M": 0.35, "L": 0.32, "XL": 0.18}   # size curve
PORTALS = {"Amazon": 0.34, "Flipkart": 0.24, "Myntra": 0.22, "Ajio": 0.12, "Blinkit": 0.08}


def poisson(lam):
    # Knuth's method; fine for the small rates used here
    if lam <= 0:
        return 0
    L, k, p = math.exp(-lam), 0, 1.0
    while True:
        k += 1
        p *= random.random()
        if p <= L:
            return k - 1


def season_trend(season, day_index):
    """Multiplier over the 90 days (Sep to Dec): winter styles rise, summer styles fade."""
    t = day_index / (DAYS - 1)
    if season == "Winter":
        return 0.5 + 1.0 * t
    if season == "Summer":
        return 1.3 - 0.8 * t
    return 1.0


def write(name, header, rows):
    with open(os.path.join(HERE, name), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    print(f"{name:28s} {len(rows):>6,} rows")


def main():
    skus = []
    for code, name, cat, season, base, mrp in STYLES:
        for colour in COLOURS[code]:
            colour_share = random.uniform(0.4, 0.6)
            for size, share in SIZES.items():
                sku = f"DW-{code}-{colour}-{size}"
                rate = base * colour_share * share * random.uniform(0.7, 1.3)
                skus.append({"sku": sku, "style": f"DW-{code}", "style_name": name, "colour": colour,
                             "size": size, "category": cat, "season": season, "mrp": mrp, "rate": rate})

    # one discontinued SKU: in stock, no recent sales (should show up as "No sales")
    skus[5]["rate"] = 0.0

    sales = []
    start = AS_OF - timedelta(days=DAYS - 1)
    for d in range(DAYS):
        day = start + timedelta(days=d)
        weekend = 1.15 if day.weekday() >= 5 else 1.0
        for s in skus:
            for portal, w in PORTALS.items():
                qty = poisson(s["rate"] * w * season_trend(s["season"], d) * weekend)
                if qty:
                    price = round(s["mrp"] * random.uniform(0.55, 0.75))
                    sales.append([day.isoformat(), portal, s["sku"], qty, qty * price])

    # stock on hand: spread so every status band appears
    stock = []
    for i, s in enumerate(skus):
        last30 = s["rate"] * 30 * season_trend(s["season"], DAYS - 1)
        pick = random.random()
        if i % 11 == 3:
            qty = 0                                       # out of stock
        elif pick < 0.20:
            qty = int(last30 / 30 * random.uniform(1, 6))  # under a week
        elif pick < 0.40:
            qty = int(last30 / 30 * random.uniform(8, 14))
        elif pick < 0.80:
            qty = int(last30 / 30 * random.uniform(16, 44))
        else:
            qty = int(last30 / 30 * random.uniform(60, 140))  # excess
        if s["rate"] == 0:
            qty = 85
        stock.append([AS_OF.isoformat(), s["sku"], max(qty, 0)])

    # production orders: issued for cutting, partly received back from stitching
    orders = []
    po = 1001
    for s in random.sample(skus, 16):
        qty = random.choice([150, 200, 250, 300, 400])
        issued = AS_OF - timedelta(days=random.randint(3, 25))
        received = random.choice([0, 0, qty // 2, qty])
        status = "Closed" if received == qty else "Open"
        orders.append([f"PO-{po}", s["sku"], issued.isoformat(), qty, received, status])
        po += 1

    write("sku_master.csv", ["sku", "style", "style_name", "colour", "size", "category", "season", "mrp"],
          [[s[k] for k in ("sku", "style", "style_name", "colour", "size", "category", "season", "mrp")] for s in skus])
    write("daily_sales.csv", ["sale_date", "portal", "sku", "qty", "amount"], sales)
    write("inventory.csv", ["snapshot_date", "sku", "stock_qty"], stock)
    write("production_orders.csv", ["po_id", "sku", "issued_date", "issued_qty", "received_qty", "status"], orders)


if __name__ == "__main__":
    main()
