import sqlite3
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
import matplotlib.ticker as mticker
import pandas as pd
import seaborn as sns

DB_ANALYTICS = "db_farma_analytics.db"

# Palet pastel yang ramah mata, satu warna dasar per chart
PALETTE = ["#8FD3C0", "#FFC98B", "#9BC9F2"]

sns.set_theme(style="white")
plt.rcParams["font.family"] = "sans-serif"
plt.rcParams["axes.edgecolor"] = "#DDD"


def rupiah_fmt(x, _pos=None):
    if x >= 1_000_000:
        return f"Rp{x/1_000_000:,.1f}jt"
    if x >= 1_000:
        return f"Rp{x/1_000:,.0f}rb"
    return f"Rp{x:,.0f}"


def rounded_bar(ax, x, height, color, width=0.55):
    """Gambar satu batang dengan sudut atas membulat (gaya 'friendly')."""
    bar = FancyBboxPatch(
        (x - width / 2, 0), width, height,
        boxstyle="round,pad=0,rounding_size=0.06",
        linewidth=0, facecolor=color, mutation_aspect=height / width if height else 1,
    )
    ax.add_patch(bar)


def friendly_bar_chart(ax, categories, values, color, title, value_fmt=None, ylabel=""):
    x = range(len(categories))
    for xi, v in zip(x, values):
        rounded_bar(ax, xi, v, color)

    ax.set_xlim(-0.6, len(categories) - 0.4)
    ax.set_ylim(0, max(values) * 1.25)
    ax.set_xticks(list(x))
    ax.set_xticklabels(categories, fontsize=10, rotation=15, ha="right")
    ax.set_title(title, fontsize=13, fontweight="bold", pad=14)
    ax.set_ylabel(ylabel, fontsize=10, color="#666")

    # Buang border & grid supaya kesan ringan
    for spine in ["top", "right", "left"]:
        ax.spines[spine].set_visible(False)
    ax.spines["bottom"].set_color("#CCC")
    ax.tick_params(left=False)
    ax.set_yticks([])

    # Label nilai di atas tiap batang
    for xi, v in zip(x, values):
        label = value_fmt(v) if value_fmt else f"{int(v):,}"
        ax.text(xi, v + max(values) * 0.03, label, ha="center", va="bottom",
                 fontsize=10, fontweight="bold", color="#333")


def main():
    conn = sqlite3.connect(DB_ANALYTICS)

    # --- Fakta 1: kategori jumlah produk terjual terbanyak ---
    df_kategori = pd.read_sql_query("""
        SELECT o.kategori, SUM(f.jumlah_terjual) AS total_terjual
        FROM fact_sales f
        JOIN dim_obat o ON f.fk_obat = o.pk_obat
        GROUP BY o.kategori
        ORDER BY total_terjual DESC
    """, conn)

    # --- Fakta 2: produk dengan pendapatan terbanyak (top 5 agar chart tetap ringkas) ---
    df_produk = pd.read_sql_query("""
        SELECT f.fk_obat AS nama_obat, SUM(f.total_pendapatan) AS total_omset
        FROM fact_sales f
        GROUP BY f.fk_obat
        ORDER BY total_omset DESC
        LIMIT 5
    """, conn)

    # --- Fakta 3: cabang dengan pendapatan (omzet) terbesar ---
    df_cabang = pd.read_sql_query("""
        SELECT c.nama_cabang, SUM(f.total_pendapatan) AS total_pendapatan
        FROM fact_sales f
        JOIN dim_cabang c ON f.fk_cabang = c.pk_cabang
        GROUP BY c.nama_cabang
        ORDER BY total_pendapatan DESC
    """, conn)
    conn.close()

    fig, axes = plt.subplots(1, 3, figsize=(15, 5.5))
    fig.suptitle("Ringkasan Prospek Apotek Sehat Farma (Mei 2026)",
                 fontsize=15, fontweight="bold", y=1.03)

    friendly_bar_chart(
        axes[0], df_kategori["kategori"], df_kategori["total_terjual"],
        PALETTE[0], "Kategori Terlaris\n(unit terjual)", ylabel="Unit",
    )
    friendly_bar_chart(
        axes[1], df_produk["nama_obat"], df_produk["total_omset"],
        PALETTE[1], "Top 5 Produk\nPendapatan Terbanyak",
        value_fmt=rupiah_fmt, ylabel="Pendapatan",
    )
    friendly_bar_chart(
        axes[2], df_cabang["nama_cabang"], df_cabang["total_pendapatan"],
        PALETTE[2], "Cabang dengan\nPendapatan Terbesar",
        value_fmt=rupiah_fmt, ylabel="Pendapatan",
    )

    plt.tight_layout()
    plt.savefig("diagram_batang_ringkasan.png", dpi=200, bbox_inches="tight")
    print("Diagram tersimpan: diagram_batang_ringkasan.png")


if __name__ == "__main__":
    main()