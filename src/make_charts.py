"""Draw the README dashboard image (docs/dashboard.png) from the built database."""
import os
import sqlite3

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEXT, MUTED, GRID = "#191919", "#666666", "#e6e6e6"
STATUS_COLOURS = {
    "Out of stock": "#dc3c3d", "Under 7 days": "#f18a59", "Low": "#fbb315",
    "Healthy": "#0aac23", "Excess": "#257de0", "No sales": "#9c9c9c",
}


def style_axes(ax):
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(colors=MUTED, length=0, labelsize=9)
    ax.xaxis.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def main(db=os.path.join(ROOT, "dos.db"), out=os.path.join(ROOT, "docs", "dashboard.png")):
    con = sqlite3.connect(db)
    status = con.execute("SELECT substr(stock_status, 3), COUNT(*), SUM(stock_qty) "
                         "FROM v_days_of_supply GROUP BY stock_status ORDER BY stock_status").fetchall()
    plan = con.execute("SELECT sku, produce_qty, substr(stock_status, 3) FROM v_production_plan "
                       "ORDER BY priority LIMIT 10").fetchall()
    as_of, cover = con.execute("SELECT as_of, cover_days FROM v_settings").fetchone()
    total_pcs, total_skus = con.execute(
        "SELECT SUM(produce_qty), COUNT(*) FROM v_production_plan").fetchone()

    plt.rcParams["font.family"] = "DejaVu Sans"
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(12, 4.6), gridspec_kw={"width_ratios": [1, 1.25]})
    fig.patch.set_facecolor("white")

    # left: SKUs by stock status
    labels = [s[0] for s in status][::-1]
    counts = [s[1] for s in status][::-1]
    a1.barh(labels, counts, color=[STATUS_COLOURS[l] for l in labels], height=0.62)
    for y, (n, lab) in enumerate(zip(counts, labels)):
        a1.text(n + 0.3, y, f"{n}", va="center", fontsize=9, color=TEXT)
    a1.set_title("SKUs by stock status", loc="left", fontsize=12, color=TEXT, fontweight="bold", pad=10)
    a1.set_xlabel("Number of SKUs", fontsize=9, color=MUTED)
    a1.tick_params(axis="y", labelcolor=TEXT, labelsize=10)
    style_axes(a1)

    # right: top 10 SKUs to produce, most urgent at the top
    skus = [p[0] for p in plan][::-1]
    qty = [p[1] for p in plan][::-1]
    stat = [p[2] for p in plan][::-1]
    a2.barh(skus, qty, color=[STATUS_COLOURS[x] for x in stat], height=0.62)  # same status colours as the left chart
    for y, q in enumerate(qty):
        a2.text(q + max(qty) * 0.01, y, f"{q}", va="center", fontsize=9, color=TEXT)
    a2.set_title("Top 10 SKUs to produce, most urgent first",
                 loc="left", fontsize=12, color=TEXT, fontweight="bold", pad=10)
    a2.set_xlabel("Pieces to produce", fontsize=9, color=MUTED)
    a2.tick_params(axis="y", labelcolor=TEXT, labelsize=9)
    style_axes(a2)

    fig.text(0.01, 0.01, f"Report date {as_of}  ·  target cover {cover:.0f} days  ·  full plan: {total_skus} SKUs, {total_pcs:,} pieces  ·  synthetic data (DemoWear)",
             fontsize=8.5, color=MUTED)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    fig.savefig(out, dpi=150)
    print("wrote", out)


if __name__ == "__main__":
    main()
