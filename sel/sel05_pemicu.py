# ═══════════════════════════════════════════════════════════════════════
#  SEL 5 — GERBANG PEMICU TUNGGAL · hari terpilih · daftar target
#                                                     [10 Des 2026 · BMKG]
#  Gerbang: kecamatan dengan hujan prakiraan BMKG ≥ AMBANG_HUJAN mm/24 jam,
#           diukur pada SEL GRID TERBASAH di dalam kecamatan, pada hari
#           terbasahnya dalam 10 hari — ukuran yang sama dengan cara DAS
#           memilih harinya, jadi keduanya tidak saling bertentangan.
#
#  Satu kecamatan pemicu menarik SEMUA DAS yang beririsan dengannya.
#  TIDAK ADA batas jumlah DAS dan tidak ada batas luas: DAS besar ikut,
#  hanya dengan resolusi lebih kasar.
#
#  DIBUANG dari versi 3-gerbang: gerbang PDCHT (poligon kabupaten) dan
#  gerbang kerawanan BNPB. Kolom kat_maks / irisan_km2 / frac_warn TETAP
#  ADA bernilai netral (0), karena Sel 6 dan Sel 7 masih membacanya —
#  itu yang membuat kedua sel itu tidak perlu diubah sama sekali.
#
#  PERINGATAN ARTI AMBANG: pada grid ECMWF 0,25° kebanyakan kecamatan
#  lebih kecil dari satu sel, sehingga "sel terbasah" ≈ rata-rata wilayah.
#  Pada grid BMKG 0,025° satu kecamatan memuat ±44 sel, sehingga "sel
#  terbasah" adalah PUNCAK lokal dan jauh lebih tinggi. Sel ini mencetak
#  jumlah terpicu menurut KEDUA ukuran supaya selisihnya terlihat.
# ═══════════════════════════════════════════════════════════════════════
assert globals().get("SEL1_OK"), "Sel 1 gagal di tengah — jalankan ulang Sel 1"
for _w in ("dasg", "kec", "TP24", "LONV", "LATV", "TGL_AWAL", "TGL_HARI"):
    assert _w in globals(), f"jalankan Sel 3 & Sel 4 dulu — '{_w}' belum ada"

A_TP = TP24.reshape(N_HARI_NYATA, -1)
assert len(TGL_HARI) == N_HARI_NYATA, "TGL_HARI tidak sepanjang TP24"


def matriks_bobot(gdf, F=None, diam=False):
    """Bobot luas tiap poligon terhadap sel grid hujan.

    Tiap sel dibagi F×F subpiksel; poligon dirasterkan pada subgrid itu,
    jumlah subpiksel per sel = luas irisan. Analog grid dari Thiessen.
    Baris dinormalkan → jumlah 1. Pola nonzero-nya dipakai mencari sel
    terbasah di dalam poligon.
    """
    F = F_BOBOT if F is None else F
    nlon, nlat = LONV.size, LATV.size
    x0, y0 = LONV[0] - DLON/2, LATV[0] - DLAT/2
    rows, cols, vals, fb = [], [], [], 0
    for r, geom in enumerate(gdf.geometry.values):
        mnx, mny, mxx, mxy = geom.bounds
        i0 = max(int(np.floor((mnx-x0)/DLON)), 0); i1 = min(int(np.ceil((mxx-x0)/DLON)), nlon)
        j0 = max(int(np.floor((mny-y0)/DLAT)), 0); j1 = min(int(np.ceil((mxy-y0)/DLAT)), nlat)
        cnt = None
        if i1 > i0 and j1 > j0:
            nx, ny = i1-i0, j1-j0
            tr = from_origin(x0 + i0*DLON, y0 + j1*DLAT, DLON/F, DLAT/F)
            m  = rasterize([(geom, 1)], out_shape=(ny*F, nx*F), transform=tr,
                           fill=0, dtype="uint8")
            if m.sum() == 0:                  # poligon lebih kecil dari subpiksel
                m = rasterize([(geom, 1)], out_shape=(ny*F, nx*F), transform=tr,
                              fill=0, dtype="uint8", all_touched=True)
            if m.sum() > 0:
                cnt = m.reshape(ny, F, nx, F).sum(axis=(1, 3))[::-1, :]
        if cnt is None or cnt.sum() == 0:     # jatuh ke sel terdekat
            fb += 1
            c = geom.representative_point()
            i = int(np.clip(round((c.x-x0)/DLON - 0.5), 0, nlon-1))
            j = int(np.clip(round((c.y-y0)/DLAT - 0.5), 0, nlat-1))
            rows.append(r); cols.append(j*nlon + i); vals.append(1.0); continue
        jj, ii = np.nonzero(cnt)
        rows.extend([r]*jj.size)
        cols.extend(((j0+jj)*nlon + (i0+ii)).tolist())
        vals.extend(cnt[jj, ii].astype("float32").tolist())
    W  = sparse.coo_matrix((vals, (rows, cols)), shape=(len(gdf), nlat*nlon)).tocsr()
    rs = np.asarray(W.sum(1)).ravel()
    if diam is False:
        print(f"    nnz={W.nnz:,} | {W.nnz/len(gdf):.1f} sel/poligon | "
              f"jatuh ke sel terdekat {fb} ({100*fb/len(gdf):.0f}%)")
    return (sparse.diags(np.where(rs > 0, 1/np.maximum(rs, 1e-9), 0)) @ W).tocsr()


def selmax_dari(W, A):
    """(hari, poligon) berisi sel TERBASAH di dalam tiap poligon."""
    out = np.zeros((A.shape[0], W.shape[0]), "float32")
    for r in range(W.shape[0]):
        c = W.indices[W.indptr[r]:W.indptr[r+1]]
        if c.size:
            out[:, r] = A[:, c].max(axis=1)
    return out


# ═══ GERBANG — kecamatan: hujan prakiraan BMKG ═══════════════════════
#  Matriks bobot kecamatan hanya bergantung pada geometri dan grid hujan,
#  keduanya tetap antar-periode → disimpan sebagai checkpoint.
#
#  TAG_GRID WAJIB ada di nama checkpoint. Pindah dari ECMWF 0,25° ke BMKG
#  0,025° mengubah bentuk W_KEC dari (n, 160×82) menjadi (n, 1960×800);
#  tanpa sidik jari grid, checkpoint lama akan terbaca lalu ditolak assert
#  dan harus dihapus tangan tiap kali sumber hujan berganti.
TAG_GRID = (f"{LONV.size}x{LATV.size}_{LONV[0]:.3f}_{LATV[0]:.3f}"
            f"_{DLON:.4f}").replace(".", "p").replace("-", "m")
print(f"matriks bobot {len(kec):,} kecamatan (F={F_BOBOT}, grid {TAG_GRID})…")
W_KEC = ckpt(f"wbobot_kec_{PROFIL_KEC}_F{F_BOBOT}_{TAG_GRID}",
             lambda: matriks_bobot(kec))
assert W_KEC.shape == (len(kec), LATV.size * LONV.size), \
       ("bentuk W_KEC tidak cocok dengan grid/kecamatan — checkpoint lama. "
        f"Hapus {DIR_CKPT}/wbobot_kec_{PROFIL_KEC}_F{F_BOBOT}_{TAG_GRID}.pkl")

SELMAX_KEC = selmax_dari(W_KEC, A_TP)          # (hari, kec) puncak lokal
RERATA_KEC = (W_KEC @ A_TP.T).T.astype("float32")   # (hari, kec) rata2 wilayah

KECP = kec[["KEC_ID", "LABEL", KEC_PROV, "geometry"]].copy()
KECP["hujan_selmax_mm"] = SELMAX_KEC.max(axis=0).round(1)
KECP["hujan_wil_mm"]    = RERATA_KEC.max(axis=0).round(1)
#  UKURAN_PICU memilih mana yang MENENTUKAN; satunya tetap tercatat.
_UK = {"sel_maks": SELMAX_KEC, "wilayah": RERATA_KEC}[UKURAN_PICU]
KECP["hujan_mm"] = _UK.max(axis=0).round(1)
KECP["hari_mm"]  = _UK.argmax(axis=0) + 1
KECP["ambang"]   = float(AMBANG_HUJAN)
KECP["picu"]     = KECP.hujan_mm.values >= float(AMBANG_HUJAN)

# ── perbandingan dua ukuran, dalam satu kali jalan ───────────────────
_n_sm = int((KECP.hujan_selmax_mm.values >= AMBANG_HUJAN).sum())
_n_wl = int((KECP.hujan_wil_mm.values    >= AMBANG_HUJAN).sum())
print(f"\nGERBANG — hujan ≥ {AMBANG_HUJAN:g} mm/24j, ukuran '{UKURAN_PICU}'")
print(f"  kecamatan terpicu : {int(KECP.picu.sum()):,} dari {len(KECP):,} "
      f"({KECP.picu.mean():.1%})")
print(f"  pembanding        : sel terbasah {_n_sm:,} | rata2 wilayah {_n_wl:,} "
      f"(rasio {_n_sm/max(_n_wl,1):.1f}×)")
print(f"  hujan maks kec.   : sel terbasah {KECP.hujan_selmax_mm.max():.0f} mm | "
      f"rata2 wilayah {KECP.hujan_wil_mm.max():.0f} mm")
_q = KECP.hujan_mm.quantile([.5, .9, .99]).round(1)
print(f"  sebaran hujan kec.: median {_q.iloc[0]:g} | p90 {_q.iloc[1]:g} | "
      f"p99 {_q.iloc[2]:g} mm")
if KECP.picu.sum() == 0:
    raise AssertionError(
        f"TIDAK ADA kecamatan dengan hujan ≥ {AMBANG_HUJAN:g} mm — gerbang "
        f"tunggal ini kosong, jadi tidak ada yang bisa dijalankan.\n"
        f"  hujan kecamatan tertinggi: {KECP.hujan_mm.max():.1f} mm\n"
        f"  turunkan AMBANG_HUJAN, atau periksa berkas BMKG di Sel 3.")
if KECP.picu.mean() > 0.5:
    print(f"  🚨 lebih dari separuh kecamatan Indonesia terpicu. Dengan grid "
          f"0,025° ambang 50 mm pada SEL TERBASAH jauh lebih longgar "
          f"daripada di grid 0,25°. Pertimbangkan UKURAN_PICU='wilayah' "
          f"atau AMBANG_HUJAN lebih tinggi sebelum menjalankan FastFlood.")
print(f"\n20 kecamatan terbasah:")
print(KECP.nlargest(20, "hujan_mm")[["LABEL", KEC_PROV, "hujan_selmax_mm",
      "hujan_wil_mm", "hari_mm"]].to_string(index=False))

# ── kecamatan pemicu → DAS ───────────────────────────────────────────
kp = KECP[KECP.picu].copy()
_d  = dasg[[DAS_NAMA, "geometry"]].reset_index().rename(columns={"index": "_i"})
SJK = gpd.sjoin(_d, kp[["KEC_ID", "LABEL", KEC_PROV, "hujan_mm", "hari_mm",
                        "ambang", "geometry"]],
                predicate="intersects", how="inner").drop(columns="index_right")
if IRISAN_MIN_KEC_KM2 > 0:        # 0 = terima semua irisan (default)
    _ga = gpd.GeoSeries(dasg.geometry.values[SJK._i.values],
                        crs=4326).to_crs(EA).values
    _gb = gpd.GeoSeries(kp.set_index("KEC_ID").geometry
                          .reindex(SJK.KEC_ID.values).values,
                        crs=4326).to_crs(EA).values
    _a = np.array([a.intersection(b).area for a, b in zip(_ga, _gb)]) / 1e6
    _n0 = len(SJK); SJK = SJK[_a >= IRISAN_MIN_KEC_KM2]
    print(f"  pagu irisan {IRISAN_MIN_KEC_KM2:g} km²: "
          f"{_n0:,} → {len(SJK):,} pasangan (DAS, kecamatan)")
idx_kec = set(SJK._i.unique().tolist())
print(f"\n→ menarik {len(idx_kec):,} DAS dari {len(dasg):,} "
      f"({len(idx_kec)/len(dasg):.1%})")

idx_all = sorted(idx_kec)
assert idx_all, "tidak ada DAS beririsan dengan kecamatan pemicu"

cand = dasg.iloc[idx_all].copy().reset_index(drop=True)
cand["_i"] = idx_all

layak_bentuk = (cand.luas_km2 >= LUAS_MIN_DAS) & (cand.rasio_bbox >= RASIO_BBOX_MIN)
if LUAS_MAKS      is not None: layak_bentuk &= cand.luas_km2      <= LUAS_MAKS
if LUAS_BBOX_MAKS is not None: layak_bentuk &= cand.luas_bbox_km2 <= LUAS_BBOX_MAKS

print(f"  terbuang serpihan : {int((~layak_bentuk).sum()):,} "
      f"(luas < {LUAS_MIN_DAS:g} km²)")

sel_das = cand[layak_bentuk].copy().reset_index(drop=True)
assert len(sel_das), "tidak ada DAS lolos saringan bentuk"

# ── kolom warisan PDCHT, bernilai netral ─────────────────────────────
#  JANGAN DIHAPUS. Sel 6 (ringkas_das) dan Sel 7 (info_das, baris log)
#  masih membaca ketiganya. Mempertahankannya bernilai 0 membuat Sel 6
#  dan Sel 7 tidak perlu disentuh sama sekali oleh perubahan ini.
sel_das["kat_maks"]   = 0
sel_das["irisan_km2"] = 0.0
sel_das["frac_warn"]  = 0.0

# ── atribut dari gerbang kecamatan ───────────────────────────────────
sel_das["n_kec_picu"]     = 0
sel_das["kec_picu"]       = ""
sel_das["kec_hujan_maks"] = 0.0
_prov_kec = pd.Series(dtype=object)

if len(SJK):
    _g = SJK.groupby(DAS_NAMA).agg(
        n_kec_picu=("KEC_ID", "nunique"),
        kec_hujan_maks=("hujan_mm", "max"),
        kec_picu=("LABEL", lambda s: ", ".join(sorted(set(s.astype(str))))[:200]))
    for _c in _g.columns:
        sel_das[_c] = sel_das[DAS_NAMA].map(_g[_c]).fillna(sel_das[_c])
    sel_das["n_kec_picu"] = sel_das.n_kec_picu.astype(int)
    _prov_kec = SJK.groupby(DAS_NAMA)[KEC_PROV].agg(
        lambda s: s.dropna().astype(str).mode().iloc[0] if s.notna().any() else np.nan)

#  Provinsi kini MURNI dari layer kecamatan (dulu PDCHT lebih diutamakan),
#  jadi ejaannya mengikuti SHP_KEC. Laporan yang mencocokkan nama provinsi
#  antar-periode perlu tahu ini.
sel_das["provinsi"] = sel_das[DAS_NAMA].map(_prov_kec).fillna("—")


# ═══ HARI TERPILIH per DAS (tidak berubah: sel terbasah di dalam DAS) ═
print(f"\nmatriks bobot {len(sel_das):,} DAS terpilih (F={F_BOBOT})…")
W = matriks_bobot(sel_das)
assert np.allclose(np.asarray(W.sum(1)).ravel(), 1.0)

RERATA = (W @ A_TP.T).T                            # (hari, DAS) hujan wilayah
SELMAX = selmax_dari(W, A_TP)                      # (hari, DAS) sel terbasah
DASAR  = SELMAX if HARI_CARA == "sel_maks" else RERATA
idx    = DASAR.argmax(axis=0); kol = np.arange(len(sel_das))
sel_das["hari_maks"]   = idx + 1
sel_das["tgl_maks"]    = [(TGL_AWAL + pd.Timedelta(days=int(h))).strftime("%d-%m-%Y")
                          for h in idx]
sel_das["sel_maks_mm"] = np.round(SELMAX[idx, kol], 1)
sel_das["r24_mm"]      = np.round(RERATA[idx, kol], 1)
sel_das["rain_mmh"]    = (sel_das.r24_mm / BAGI_DUR).round(2)

# ── diagnosa: kecamatan pemicu yang KERING pada hari terpilih DAS ────
#  Hari dipilih dari sel terbasah SE-DAS. Kalau badai pemicu kecamatan
#  jatuh di hari lain, kecamatan itu ikut dimodelkan pada hari yang salah
#  dan akan dilaporkan NORMAL. Kolom ini menandai di mana itu terjadi.
sel_das["kec_beda_hari"] = 0
if len(SJK):
    _pos  = {k: i for i, k in enumerate(kec.KEC_ID)}
    _hari = dict(zip(sel_das[DAS_NAMA], sel_das.hari_maks))
    _s2   = SJK[SJK[DAS_NAMA].isin(set(sel_das[DAS_NAMA]))].copy()
    _s2["_h"] = _s2[DAS_NAMA].map(_hari).astype(int)
    _s2["_p"] = _s2.KEC_ID.map(_pos).astype(int)
    _s2["kering"] = _UK[_s2._h.values - 1, _s2._p.values] < _s2.ambang.values
    sel_das["kec_beda_hari"] = (sel_das[DAS_NAMA]
        .map(_s2.groupby(DAS_NAMA).kering.sum()).fillna(0).astype(int))

atas_lantai = sel_das.sel_maks_mm >= LANTAI_HUJAN
print(f"\nlantai hujan {LANTAI_HUJAN:g} mm: {int(atas_lantai.sum()):,} lolos, "
      f"{int((~atas_lantai).sum()):,} dibuang")

pemicu = sel_das[atas_lantai].copy()
assert len(pemicu), (f"semua DAS terbuang lantai hujan "
                     f"{LANTAI_HUJAN:g} mm — turunkan LANTAI_HUJAN")
pemicu["detik"] = pemicu.luas_bbox_km2.apply(detik_das).round(0)
#  Prioritas kini hanya dari hujan: tidak ada lagi kategori PDCHT atau
#  tingkat kerawanan BNPB yang bisa menaikkan urutan.
pemicu["prioritas"] = pemicu.kec_hujan_maks.round(1)
pemicu = pemicu.sort_values(["prioritas", "sel_maks_mm", "luas_km2"],
                            ascending=False).reset_index(drop=True)
pilihan  = pemicu.head(MAKS_DAS) if MAKS_DAS else pemicu
target   = DAS_TARGET or pilihan[DAS_NAMA].tolist()
GEOM_CAL = sel_das.set_index(DAS_NAMA)
PEMICU_KEC = KECP.drop(columns="geometry")         # sumber CSV QC

# ── tabel QC kecamatan pemicu → CSV ──────────────────────────────────
_fcsv = f"{DIR_PRODUK}/pemicu_kecamatan_{SLUG_PERIODE}.csv"
(PEMICU_KEC[PEMICU_KEC.picu]
 .sort_values("hujan_mm", ascending=False)
 .to_csv(_fcsv, index=False))
print(f"tabel kecamatan pemicu → {_fcsv}")

_menit = pilihan.detik.sum() / 60
print(f"\n=== TARGET ({len(target)} DAS) ===")
print(pilihan[[DAS_NAMA, "provinsi", "n_kec_picu", "kec_hujan_maks",
               "luas_km2", "res", "msel", "hari_maks", "tgl_maks",
               "sel_maks_mm", "r24_mm", "rain_mmh",
               "kec_beda_hari"]].head(60).to_string(index=False))

print("\nsebaran resolusi:")
print(pilihan.groupby("res").agg(n=(DAS_NAMA, "size"),
      bbox_maks=("luas_bbox_km2", "max"), msel_maks=("msel", "max"),
      menit=("detik", lambda s: s.sum()/60)).round(1).to_string())

_bh = int(pilihan.kec_beda_hari.sum())
if _bh:
    print(f"\nCATATAN: {_bh} pasangan (DAS, kecamatan pemicu) punya hari "
          f"badai BERBEDA dari hari terpilih DAS-nya — kecamatan itu "
          f"dimodelkan pada hari yang relatif kering.\n"
          f"  {int((pilihan.kec_beda_hari > 0).sum())} DAS terdampak. "
          f"Lihat kolom kec_beda_hari.")

print(f"\nperkiraan waktu: {_menit:.0f} menit seri → ~{_menit/N_UTAS:.0f} menit "
      f"dengan {N_UTAS} utas")
print(f"hari terpilih  : {sorted(pilihan.hari_maks.unique().tolist())}")
