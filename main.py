import os
import re
import sqlite3
import pandas as pd


file_cabang = {
    "AP-UBUD.xlsx": "AP-UBUD.xlsx",
    "AP-DPS.xlsx": "AP-DPS.xlsx",
    "AP-SGR.xlsx": "AP-SGR.xlsx",
    "AP-KUTA.xlsx": "AP-KUTA.xlsx",
    "AP-SANUR.xlsx": "AP-SANUR.xlsx",
}

# Database
DB_RAW = "db_farma_raw.db"
DB_ANALYTICS = "db_farma_analytics.db"


# Cleaning formatnya
def clean_numeric(val):
    if pd.isna(val) or val == "":
        return None
    val_str = str(val).strip()
    # Hapus "Rp", "Rp.", titik, koma nol-nol di belakang, dan spasi
    val_str = re.sub(r"Rp\.?\s?", "", val_str, flags=re.IGNORECASE)
    # Jika ada format desimal ,00 di ujung (seperti data Sanur/Kuta), buang desimalnya
    if "," in val_str:
        val_str = val_str.split(",")[0]
    if "." in val_str:
        # Jika titik berfungsi sebagai pemisah ribuan, hapus titiknya
        val_str = val_str.replace(".", "")
    # Ambil hanya karakter angka
    clean_val = re.sub(r"\D", "", val_str)
    return int(clean_val) if clean_val else None


# Menggabungkan semua data cabang ke database
all_dfs = []

print("=== MEMULAI PROSES ETL APOTEK SEHAT FARMA ===")

for file_name, path in file_cabang.items():
    if os.path.exists(path):
        print(f"Membaca file: {file_name}...")
        df = pd.read_excel(path)
    else:
        print(f"File {file_name} tidak ditemukan secara lokal")
        continue

    df.columns = [col.strip() for col in df.columns]
    all_dfs.append(df)

if not all_dfs:
    print(
        "Tidak ada file .xlsx yang ditemukan."
    )

    exit()
df_merged = pd.concat(all_dfs, ignore_index=True)

df_merged["jumlah"] = pd.to_numeric(df_merged["jumlah"], errors="coerce")
df_merged["harga_satuan"] = df_merged["harga_satuan"].apply(clean_numeric)
df_merged["total_bayar"] = df_merged["total_bayar"].apply(clean_numeric)

# Penanganan anomali / Nilai kosong (Imputation)
df_merged.loc[
    df_merged["jumlah"].isna()
    & df_merged["total_bayar"].notna()
    & df_merged["harga_satuan"].notna(),
    "jumlah",
] = (
    df_merged["total_bayar"] / df_merged["harga_satuan"]
)

# Jika 'total_bayar' kosong tetapi ada jumlah & harga_satuan
df_merged.loc[
    df_merged["total_bayar"].isna()
    & df_merged["jumlah"].notna()
    & df_merged["harga_satuan"].notna(),
    "total_bayar",
] = (
    df_merged["jumlah"] * df_merged["harga_satuan"]
)

# Hapus baris transaksi yang tetap memiliki nilai kosong kritikal setelah imputasi
df_cleaned = df_merged.dropna(
    subset=["id_transaksi", "jumlah", "harga_satuan", "total_bayar"]
).copy()

# Konversi tipe data final
df_cleaned["jumlah"] = df_cleaned["jumlah"].astype(int)
df_cleaned["harga_satuan"] = df_cleaned["harga_satuan"].astype(float)
df_cleaned["total_bayar"] = df_cleaned["total_bayar"].astype(float)
df_cleaned["tanggal"] = pd.to_datetime(df_cleaned["tanggal"]).dt.strftime(
    "%Y-%m-%d"
)

# Simpan ke Database Raw Konsolidasi
conn_raw = sqlite3.connect(DB_RAW)
df_cleaned.to_sql("raw_transactions", conn_raw, if_exists="replace", index=False)
conn_raw.close()
print(
    f"-> Berhasil menggabungkan data dan menyimpan ke '{DB_RAW}'"
)


print("\n=== MEMBENTUK STRUKTUR DATA WAREHOUSE (STAR SCHEMA) ===")

# A. Dimensi Cabang
dim_cabang = (
    df_cleaned[["id_cabang", "nama_cabang"]]
    .drop_duplicates()
    .rename(columns={"id_cabang": "pk_cabang"})
)

# B. Dimensi Obat
dim_obat = (
    df_cleaned[["nama_obat", "kategori", "harga_satuan"]]
    .drop_duplicates(subset=["nama_obat"])
    .rename(columns={"nama_obat": "pk_obat"})
)

# C. Dimensi Tanggal
df_dates = pd.DataFrame(
    {"tanggal": pd.to_datetime(df_cleaned["tanggal"].unique())}
)
dim_tanggal = pd.DataFrame()
dim_tanggal["pk_tanggal"] = df_dates["tanggal"].dt.strftime("%Y-%m-%d")
dim_tanggal["hari"] = df_dates["tanggal"].dt.day_name()
dim_tanggal["bulan"] = df_dates["tanggal"].dt.strftime("%B")
dim_tanggal["tahun"] = df_dates["tanggal"].dt.year

# D. Tabel Fakta Penjualan (Fact Sales)
# Keuntungan diasumsikan 25% dari omset kotor untuk pemodelan analitis margin profit
fact_sales = df_cleaned[
    ["id_transaksi", "tanggal", "id_cabang", "nama_obat", "jumlah", "total_bayar"]
].copy()
fact_sales.columns = [
    "id_transaksi",
    "fk_tanggal",
    "fk_cabang",
    "fk_obat",
    "jumlah_terjual",
    "total_pendapatan",
]

# Menyimpan ke Database Analytics
conn_analytics = sqlite3.connect(DB_ANALYTICS)

dim_cabang.to_sql(
    "dim_cabang", conn_analytics, if_exists="replace", index=False
)
dim_obat.to_sql("dim_obat", conn_analytics, if_exists="replace", index=False)
dim_tanggal.to_sql(
    "dim_tanggal", conn_analytics, if_exists="replace", index=False
)
fact_sales.to_sql("fact_sales", conn_analytics, if_exists="replace", index=False)

print(
    f"-> Berhasil membangun Skema Bintang di '{DB_ANALYTICS}' (Tabel: dim_cabang, dim_obat, dim_tanggal, fact_sales)."
)



print("\n=== MENGEKSTRAK LAPORAN ANALISIS ===")

# Kueri 1: Kategori dengan Produk Terjual Terbanyak
query_kategori = """
SELECT o.kategori, SUM(f.jumlah_terjual) as total_terjual
FROM fact_sales f
JOIN dim_obat o ON f.fk_obat = o.pk_obat
GROUP BY o.kategori
ORDER BY total_terjual DESC;
"""

# Kueri 2: Produk dengan Pendapatan Terbanyak
query_produk = """
SELECT f.fk_obat as nama_obat, SUM(f.total_pendapatan) as total_pendapatan
FROM fact_sales f
GROUP BY f.fk_obat
ORDER BY total_pendapatan DESC
LIMIT 5;
"""

# Kueri 3: Cabang dengan Keuntungan Terbesar
query_cabang = """
SELECT c.nama_cabang, SUM(f.total_pendapatan) as total_pendapatan
FROM fact_sales f
JOIN dim_cabang c ON f.fk_cabang = c.pk_cabang
GROUP BY c.nama_cabang
ORDER BY total_pendapatan DESC;
"""

# Hasil
print("\n1. Kategori Obat dengan Penjualan Unit Terbanyak:")
print(pd.read_sql_query(query_kategori, conn_analytics).to_string(index=False))

print("\n2. Top 5 Produk Dengan Omset Terbesar:")
print(pd.read_sql_query(query_produk, conn_analytics).to_string(index=False))

print("\n3. Cabang Apotek Dengan Omset Terbesar:")
print(pd.read_sql_query(query_cabang, conn_analytics).to_string(index=False))

conn_analytics.close()