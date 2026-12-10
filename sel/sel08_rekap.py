# ═══════════════════════════════════════════════════════════════════════
#  SEL 8 — Rekap nasional + CSV
#
#  Satu kecamatan bisa tersentuh beberapa DAS. Aturannya: AMBIL STATUS
#  TERTINGGI, dan catat semua DAS yang menyentuhnya di kolom DAS_semua.
#
#  KEC_PETA = SELURUH kecamatan Indonesia. Yang tidak dimodelkan otomatis
#  NORMAL dengan DIMODEL=0 — persis aturan peta PU: di luar threshold
#  statusnya normal. Bedakan "NORMAL karena dihitung" dari "NORMAL karena
#  tidak dihitung" lewat kolom dimodelkan.
# ═══════════════════════════════════════════════════════════════════════
assert HASIL, "tidak ada hasil — periksa Sel 7"

t = pd.concat(HASIL.values()).rename_axis("KEC_ID").reset_index()
t["_rank"] = t["status"].map(URUT_STATUS)
GAB = (t.loc[t.groupby("KEC_ID")["_rank"].idxmax()]
         .set_index("KEC_ID").drop(columns="_rank"))
GAB["DAS_semua"] = (t.groupby("KEC_ID")["NAMA_DAS"]
                      .apply(lambda x: ", ".join(sorted(set(x))))
                      .reindex(GAB.index))

rekap = GAB.reset_index().drop(columns=[c for c in ("geometry",) if c in GAB.columns])
KEC_PETA = kec[["KEC_ID", KEC_NAMA, KEC_KAB, KEC_PROV, "geometry"]].copy()
KEC_PETA = KEC_PETA.merge(rekap, on="KEC_ID", how="left", suffixes=("", "_m"))
KEC_PETA["status"]     = KEC_PETA["status"].fillna("NORMAL")
KEC_PETA["dimodelkan"] = KEC_PETA["KEC_ID"].isin(rekap["KEC_ID"])
KEC_PETA["warna"]      = KEC_PETA["status"].map(WARNA).fillna(WARNA_KOSONG)
KEC_PETA["_urut"]      = KEC_PETA["status"].map(URUT_STATUS).fillna(0).astype(int)
KEC_PETA = gpd.GeoDataFrame(KEC_PETA, geometry="geometry", crs=4326)

print(f"═══ RINGKASAN — {PERIODE_TEKS} ═══")
print(f"pemicu          : hujan BMKG ≥ {AMBANG_HUJAN:g} mm/24j ({UKURAN_PICU})")
print(f"DAS dimodelkan  : {len(HASIL)} dari {len(target)} target")
print(f"kecamatan model : {int(KEC_PETA.dimodelkan.sum()):,} dari {len(KEC_PETA):,}")
for s in ["AWAS", "SIAGA", "WASPADA", "NORMAL"]:
    n_mod = int(((KEC_PETA.status == s) & KEC_PETA.dimodelkan).sum())
    n_all = int((KEC_PETA.status == s).sum())
    print(f"  {s:8s} {n_all:6,}" + (f"  (dimodelkan {n_mod:,})" if s == "NORMAL" else ""))
print(f"genangan total  : {GAB.genangan_km2.sum():.2f} km²")

print("\n═══ KECAMATAN BERSTATUS ═══")
kol = [c for c in ["LABEL", KEC_PROV, "DAS_semua", "status", "res", "hari_maks",
                   "tgl_maks", "sel_maks_mm", "r24_mm", "inf_aktual",
                   "d_p95", "d_maks", "genangan_km2"] if c in GAB.columns]
print(GAB[GAB.status != "NORMAL"][kol]
      .sort_values(["status", "genangan_km2"],
                   key=lambda s: s.map(URUT_STATUS) if s.name == "status" else s,
                   ascending=[False, False]).round(3).to_string())

f_csv = f"{DIR_PRODUK}/status_kecamatan_{SLUG_PERIODE}.csv"
KEC_PETA.drop(columns=["geometry", "warna", "_urut"]).to_csv(f_csv, index=False)
pd.DataFrame(INFO_DAS).to_csv(f"{DIR_PRODUK}/ringkasan_das_{SLUG_PERIODE}.csv",
                              index=False)
if GAGAL:
    pd.DataFrame(GAGAL).to_csv(f"{DIR_PRODUK}/gagal_{SLUG_PERIODE}.csv", index=False)
print(f"\nCSV: {f_csv}")
