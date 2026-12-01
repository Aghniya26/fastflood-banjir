# ═══════════════════════════════════════════════════════════════════════
#  SEL 9 — KELUARAN 1: shapefile STATUS per kecamatan (nasional)
#
#  Seluruh kecamatan Indonesia, lengkap dengan yang berstatus NORMAL.
#  Nama kolom dipaksa ≤10 karakter (batas keras format .dbf) dan teks
#  dipotong ≤254 karakter. CRS EPSG:4326.
#
#  Debug: kalau ada kolom hilang di ArcGIS, hampir pasti namanya >10 huruf
#  dan GDAL memotongnya jadi duplikat. Semua nama di PETA_KOL sudah dihitung.
# ═══════════════════════════════════════════════════════════════════════
assert "KEC_PETA" in globals(), "jalankan Sel 8 dulu"
from datetime import datetime

DIBUAT = datetime.now().strftime("%Y-%m-%d %H:%M")

S = KEC_PETA.copy()
for c in ["d_p95", "d_maks", "genangan_km2", "luas_dangkal", "luas_sedang",
          "luas_dalam", "frac_dangkal", "frac_sedang", "frac_dalam",
          "sel_maks_mm", "r24_mm", "inf_aktual", "hari_maks"]:
    if c not in S.columns:
        S[c] = 0.0
S["luas_km2"] = (S.to_crs(EA).area / 1e6).round(3)

out = gpd.GeoDataFrame({
    "KEC_ID":     S["KEC_ID"].astype(str).str.slice(0, 20),
    "KECAMATAN":  S[KEC_NAMA].astype(str).str.slice(0, 60),
    "KABKOTA":    S[KEC_KAB].astype(str).str.slice(0, 60),
    "PROVINSI":   S[KEC_PROV].astype(str).str.slice(0, 60),
    "STATUS":     S["status"].astype(str),
    "STATUS_N":   S["status"].map(URUT_STATUS).fillna(0).astype("int16"),
    "DIMODEL":    S["dimodelkan"].astype("int16"),
    "DAS":        S.get("DAS_semua", pd.Series("", index=S.index))
                    .fillna("").astype(str).str.slice(0, 254),
    "HARI":       pd.to_numeric(S["hari_maks"], errors="coerce").fillna(0).astype("int16"),
    "R24_MM":     pd.to_numeric(S["r24_mm"], errors="coerce").fillna(0).round(1),
    "SEL_MAX_MM": pd.to_numeric(S["sel_maks_mm"], errors="coerce").fillna(0).round(1),
    "INF_AKT":    pd.to_numeric(S["inf_aktual"], errors="coerce").fillna(0).round(2),
    "RES":        S.get("res", pd.Series("", index=S.index)).fillna("").astype(str),
    "D_P95_M":    pd.to_numeric(S["d_p95"], errors="coerce").fillna(0).round(3),
    "D_MAKS_M":   pd.to_numeric(S["d_maks"], errors="coerce").fillna(0).round(3),
    "GENANG_KM2": pd.to_numeric(S["genangan_km2"], errors="coerce").fillna(0).round(4),
    "L_DANGKAL":  pd.to_numeric(S["luas_dangkal"], errors="coerce").fillna(0).round(4),
    "L_SEDANG":   pd.to_numeric(S["luas_sedang"],  errors="coerce").fillna(0).round(4),
    "L_DALAM":    pd.to_numeric(S["luas_dalam"],   errors="coerce").fillna(0).round(4),
    "F_DANGKAL":  pd.to_numeric(S["frac_dangkal"], errors="coerce").fillna(0).round(4),
    "F_SEDANG":   pd.to_numeric(S["frac_sedang"],  errors="coerce").fillna(0).round(4),
    "F_DALAM":    pd.to_numeric(S["frac_dalam"],   errors="coerce").fillna(0).round(4),
    "LUAS_KM2":   S["luas_km2"],
    "F_TERMODEL": pd.to_numeric(S.get("frac_termodel", 1.0),
                                errors="coerce").fillna(1.0).round(3),
    "PCT_GENANG": (pd.to_numeric(S["genangan_km2"], errors="coerce").fillna(0)
                   / S["luas_km2"].clip(lower=1e-9) * 100).round(2),
    "PERIODE":    PERIODE_TEKS[:254],
    "SUMBER":     SUMBER_TEKS[:254],
    "DIBUAT":     DIBUAT,
}, geometry=S.geometry.values, crs=4326)

assert all(len(c) <= 10 for c in out.columns if c != "geometry"), \
       [c for c in out.columns if len(c) > 10]

DIR_SHP = f"{DIR_PRODUK}/shp_{SLUG_PERIODE}"
os.makedirs(DIR_SHP, exist_ok=True)
f_shp1 = f"{DIR_SHP}/status_kecamatan_{SLUG_PERIODE}.shp"
out.to_file(f_shp1, driver="ESRI Shapefile", encoding="utf-8")
out.to_file(f"{DIR_SHP}/peringatan_banjir_{SLUG_PERIODE}.gpkg",
            layer="status_kecamatan", driver="GPKG")

print(f"✅ KELUARAN 1: {f_shp1}")
print(f"   {len(out):,} poligon | {len(out.columns)-1} kolom")
print(out.groupby("STATUS").agg(n=("KEC_ID", "size"),
      genangan_km2=("GENANG_KM2", "sum")).round(2).to_string())
