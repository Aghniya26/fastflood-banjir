# ═══════════════════════════════════════════════════════════════════════
#  SEL 5 — TIGA GERBANG PEMICU · hari terpilih · daftar target
#                                                   [29 Okt 2026]
#  Gerbang 1  PDCHT BMKG      : kabupaten dengan KATEGORI_INDEX ≥ ambang
#  Gerbang 2  Kerawanan BNPB  : kecamatan Sangat Rentan ≥ 10 mm
#                               kecamatan Rentan        ≥ 20 mm
#  Gerbang 3  Hujan ekstrem   : kecamatan mana pun      ≥ 50 mm
#
#  Hujan yang diuji di gerbang 2 dan 3 = SEL GRID TERBASAH di dalam
#  kecamatan, pada hari terbasahnya dalam dasarian — ukuran yang sama
#  dengan cara DAS memilih harinya, jadi dua gerbang tidak saling
#  bertentangan.
#
#  Hasil ketiga gerbang DIGABUNG (union), bukan saling menggantikan.
#  Satu kecamatan pemicu menarik SEMUA DAS yang beririsan dengannya.
#  TIDAK ADA batas jumlah DAS dan tidak ada batas luas: DAS besar ikut,
#  hanya dengan resolusi lebih kasar.
# ═══════════════════════════════════════════════════════════════════════
assert globals().get("SEL1_OK"), "Sel 1 gagal di tengah — jalankan ulang Sel 1"
for _w in ("dasg", "pdcht", "kec", "TP24", "LONV", "LATV"):
    assert _w in globals(), f"jalankan Sel 3 & Sel 4 dulu — '{_w}' belum ada"
assert "S_BNPB" in kec.columns, "kec['S_BNPB'] belum ada — jalankan ulang Sel 4"

A_TP = TP24.reshape(N_HARI_NYATA, -1)


def matriks_bobot(gdf, F=None, diam=False):
    """Bobot luas tiap poligon terhadap sel grid ECMWF.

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


# ═══ GERBANG 1 — PDCHT BMKG ══════════════════════════════════════════
warn = pdcht[pdcht[PD_INDEX] >= AMBANG_KATEGORI].copy()
IRIS_KM2, FRAC_W, idx_pdcht, geom_warn = {}, {}, set(), None

if len(warn):
    print(f"GERBANG 1 — PDCHT: {len(warn)} kabupaten {PD_INDEX} ≥ {AMBANG_KATEGORI}")
    print(warn[[PD_KAB, PD_PROV, PD_KAT]].sort_values(PD_PROV)
              .head(40).to_string(index=False))
    geom_warn = unary_union(warn.geometry.values)
    warn_ea   = gpd.GeoSeries([geom_warn], crs=4326).to_crs(EA).iloc[0]
    print(f"  luas wilayah peringatan: {warn_ea.area/1e6:,.0f} km²")

    _idx = np.sort(np.asarray(dasg.sindex.query(geom_warn, predicate="intersects")))
    if _idx.size:
        _c    = dasg.iloc[_idx]
        _c_ea = _c.to_crs(EA)
        _ir   = _c_ea.geometry.intersection(warn_ea).area.values / 1e6
        _fr   = _ir / (_c_ea.geometry.area.values / 1e6)
        _ok   = (_ir >= IRISAN_MIN_KM2) | (_fr >= FRAC_WARN_MIN)
        IRIS_KM2 = dict(zip(_idx.tolist(), _ir.round(3).tolist()))
        FRAC_W   = dict(zip(_idx.tolist(), _fr.round(4).tolist()))
        idx_pdcht = set(_idx[_ok].tolist())
    print(f"  DAS beririsan {_idx.size:,} → lolos saringan serpihan "
          f"{len(idx_pdcht):,}")
else:
    print(f"GERBANG 1 — PDCHT: tidak ada kabupaten {PD_INDEX} ≥ "
          f"{AMBANG_KATEGORI} (gerbang ini kosong dasarian ini)")


# ═══ GERBANG 2 & 3 — kecamatan: kerawanan BNPB + hujan ekstrem ═══════
#  Matriks bobot kecamatan hanya bergantung pada geometri dan grid ECMWF,
#  keduanya tetap antar-dasarian → disimpan sebagai checkpoint.
print(f"\nmatriks bobot {len(kec):,} kecamatan (F={F_BOBOT})…")
W_KEC = ckpt(f"wbobot_kec_{PROFIL_KEC}_F{F_BOBOT}", lambda: matriks_bobot(kec))
assert W_KEC.shape == (len(kec), LATV.size * LONV.size), \
       ("bentuk W_KEC tidak cocok dengan grid/kecamatan — checkpoint lama. "
        f"Hapus {DIR_CKPT}/wbobot_kec_{PROFIL_KEC}_F{F_BOBOT}.pkl")

SELMAX_KEC = selmax_dari(W_KEC, A_TP)

KECP = kec[["KEC_ID", "LABEL", KEC_PROV, "S_BNPB", "geometry"]].copy()
KECP["hujan_mm"] = SELMAX_KEC.max(axis=0).round(1)
KECP["hari_mm"]  = SELMAX_KEC.argmax(axis=0) + 1

_amb_b = KECP.S_BNPB.map(AMBANG_BNPB).astype("float64").fillna(np.inf).values
if not PAKAI_PEMICU_BNPB:
    _amb_b = np.full(len(KECP), np.inf)
_amb_h = float(AMBANG_HUJAN_PAKSA) if PAKAI_PEMICU_HUJAN else np.inf

KECP["ambang"]     = np.minimum(_amb_b, _amb_h)
KECP["picu"]       = KECP.hujan_mm.values >= KECP.ambang.values
KECP["picu_bnpb"]  = KECP.picu.values & (KECP.hujan_mm.values >= _amb_b)
KECP["picu_hujan"] = KECP.picu.values & (KECP.hujan_mm.values >= _amb_h)

print(f"\nGERBANG 2 & 3 — kecamatan pemicu: {int(KECP.picu.sum()):,} "
      f"dari {len(KECP):,}")
_rk = (KECP[KECP.picu].groupby("S_BNPB")
       .agg(n=("KEC_ID", "size"), hujan_min=("hujan_mm", "min"),
            hujan_maks=("hujan_mm", "max"))
       .reindex(STATUS_BNPB).dropna(how="all").round(1))
print(_rk.to_string() if len(_rk) else "  (tidak ada)")
print(f"  lewat kerawanan BNPB : {int(KECP.picu_bnpb.sum()):,}")
print(f"  lewat hujan ≥ {AMBANG_HUJAN_PAKSA:g} mm : {int(KECP.picu_hujan.sum()):,}")
print(f"  hanya hujan ekstrem  : "
      f"{int((KECP.picu_hujan & ~KECP.picu_bnpb).sum()):,} "
      f"(kecamatan Aman / di luar data BNPB)")

kp = KECP[KECP.picu].copy()
idx_kec, SJK = set(), None
if len(kp):
    _d  = dasg[[DAS_NAMA, "geometry"]].reset_index().rename(columns={"index": "_i"})
    SJK = gpd.sjoin(_d, kp[["KEC_ID", "LABEL", KEC_PROV, "S_BNPB", "hujan_mm",
                            "hari_mm", "ambang", "geometry"]],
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
print(f"  → menarik {len(idx_kec):,} DAS")


# ═══ GABUNGKAN KETIGA GERBANG ════════════════════════════════════════
idx_all = sorted(idx_pdcht | idx_kec)
assert idx_all, "tidak ada DAS terpicu oleh gerbang mana pun"

cand = dasg.iloc[idx_all].copy().reset_index(drop=True)
cand["_i"]         = idx_all
cand["irisan_km2"] = cand["_i"].map(IRIS_KM2).fillna(0.0)
cand["frac_warn"]  = cand["_i"].map(FRAC_W).fillna(0.0)
cand["picu_pdcht"] = cand["_i"].isin(idx_pdcht)

layak_bentuk = (cand.luas_km2 >= LUAS_MIN_DAS) & (cand.rasio_bbox >= RASIO_BBOX_MIN)
if LUAS_MAKS      is not None: layak_bentuk &= cand.luas_km2      <= LUAS_MAKS
if LUAS_BBOX_MAKS is not None: layak_bentuk &= cand.luas_bbox_km2 <= LUAS_BBOX_MAKS

print(f"\nDAS gabungan           : {len(cand):,} "
      f"(PDCHT {len(idx_pdcht):,} · kecamatan {len(idx_kec):,} · "
      f"irisan keduanya {len(idx_pdcht & idx_kec):,})")
print(f"  DAS baru dari gerbang BNPB/hujan: {len(idx_kec - idx_pdcht):,}")
print(f"  terbuang serpihan    : {int((~layak_bentuk).sum()):,} "
      f"(luas < {LUAS_MIN_DAS:g} km²)")

sel_das = cand[layak_bentuk].copy().reset_index(drop=True)
assert len(sel_das), "tidak ada DAS lolos saringan bentuk"

# ── atribut dari gerbang 1 ───────────────────────────────────────────────
sel_das["kat_maks"] = 0
sel_das["kab_picu"] = ""
_prov_pdcht = pd.Series(dtype=object)
if len(warn):
    _sj = gpd.sjoin(sel_das[[DAS_NAMA, "geometry"]],
                    warn[[PD_KAB, PD_PROV, PD_INDEX, "geometry"]],
                    predicate="intersects", how="left")
    sel_das["kat_maks"] = (sel_das[DAS_NAMA]
        .map(_sj.groupby(DAS_NAMA)[PD_INDEX].max()).fillna(0).astype(int))
    sel_das["kab_picu"] = (sel_das[DAS_NAMA].map(
        _sj.groupby(DAS_NAMA)[PD_KAB].agg(
            lambda s: ", ".join(sorted(set(s.dropna().astype(str))))[:200]))
        .fillna(""))
    _prov_pdcht = _sj.groupby(DAS_NAMA)[PD_PROV].agg(
        lambda s: sorted(set(s.dropna().astype(str)))[0] if s.notna().any() else np.nan)

# ── atribut dari gerbang 2 & 3 ───────────────────────────────────────────
_kol_kec = ["picu_bnpb", "picu_hujan", "n_kec_picu", "bnpb_maks",
            "kec_picu", "kec_hujan_maks"]
for _c in _kol_kec:
    sel_das[_c] = (False if _c.startswith("picu") else
                   (0 if _c in ("n_kec_picu",) else
                    (0.0 if _c == "kec_hujan_maks" else "")))
sel_das["bnpb_maks"] = "AMAN"
_prov_kec = pd.Series(dtype=object)

if SJK is not None and len(SJK):
    _s = SJK.copy()
    _s["picu_bnpb"]  = _s.KEC_ID.map(KECP.set_index("KEC_ID").picu_bnpb)
    _s["picu_hujan"] = _s.KEC_ID.map(KECP.set_index("KEC_ID").picu_hujan)
    _g = _s.groupby(DAS_NAMA).agg(
        n_kec_picu=("KEC_ID", "nunique"),
        picu_bnpb=("picu_bnpb", "any"),
        picu_hujan=("picu_hujan", "any"),
        kec_hujan_maks=("hujan_mm", "max"),
        bnpb_maks=("S_BNPB", lambda s: max(s, key=lambda x: URUT_BNPB.get(x, 0))),
        kec_picu=("LABEL", lambda s: ", ".join(sorted(set(s.astype(str))))[:200]))
    for _c in _g.columns:
        _v = sel_das[DAS_NAMA].map(_g[_c])
        sel_das[_c] = _v.fillna(sel_das[_c])
    sel_das["n_kec_picu"] = sel_das.n_kec_picu.astype(int)
    sel_das["picu_bnpb"]  = sel_das.picu_bnpb.astype(bool)
    sel_das["picu_hujan"] = sel_das.picu_hujan.astype(bool)
    _prov_kec = _s.groupby(DAS_NAMA)[KEC_PROV].agg(
        lambda s: s.dropna().astype(str).mode().iloc[0] if s.notna().any() else np.nan)

sel_das["provinsi"] = (sel_das[DAS_NAMA].map(_prov_pdcht)
                       .fillna(sel_das[DAS_NAMA].map(_prov_kec)).fillna("—"))
sel_das["PICU"] = [
    "+".join([n for n, b in (("PDCHT", p), ("BNPB", bb), ("HUJAN", hh)) if b]) or "—"
    for p, bb, hh in zip(sel_das.picu_pdcht, sel_das.picu_bnpb, sel_das.picu_hujan)]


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
if SJK is not None and len(SJK):
    _pos  = {k: i for i, k in enumerate(kec.KEC_ID)}
    _hari = dict(zip(sel_das[DAS_NAMA], sel_das.hari_maks))
    _s2   = SJK[SJK[DAS_NAMA].isin(set(sel_das[DAS_NAMA]))].copy()
    _s2["_h"] = _s2[DAS_NAMA].map(_hari).astype(int)
    _s2["_p"] = _s2.KEC_ID.map(_pos).astype(int)
    _s2["kering"] = SELMAX_KEC[_s2._h.values - 1, _s2._p.values] < _s2.ambang.values
    sel_das["kec_beda_hari"] = (sel_das[DAS_NAMA]
        .map(_s2.groupby(DAS_NAMA).kering.sum()).fillna(0).astype(int))

atas_lantai = sel_das.sel_maks_mm >= LANTAI_HUJAN
print(f"\nlantai hujan {LANTAI_HUJAN:g} mm: {int(atas_lantai.sum()):,} lolos, "
      f"{int((~atas_lantai).sum()):,} dibuang")

pemicu = sel_das[atas_lantai].copy()
assert len(pemicu), (f"semua DAS terbuang lantai hujan "
                     f"{LANTAI_HUJAN:g} mm — turunkan LANTAI_HUJAN")
pemicu["detik"] = pemicu.luas_bbox_km2.apply(detik_das).round(0)
pemicu["prioritas"] = (pemicu.kat_maks * 10
                       + pemicu.bnpb_maks.map(URUT_BNPB).fillna(0).astype(int) * 2
                       + pemicu.picu_hujan.astype(int))
pemicu = pemicu.sort_values(["prioritas", "sel_maks_mm", "luas_km2"],
                            ascending=False).reset_index(drop=True)
pilihan  = pemicu.head(MAKS_DAS) if MAKS_DAS else pemicu
target   = DAS_TARGET or pilihan[DAS_NAMA].tolist()
GEOM_CAL = sel_das.set_index(DAS_NAMA)
PEMICU_KEC = KECP.drop(columns="geometry")         # dipakai Sel 8 untuk QC

# ── tabel QC kecamatan pemicu → CSV ──────────────────────────────────
_fcsv = f"{DIR_PRODUK}/pemicu_kecamatan_{SLUG_PERIODE}.csv"
(PEMICU_KEC[PEMICU_KEC.picu]
 .sort_values("hujan_mm", ascending=False)
 .to_csv(_fcsv, index=False))
print(f"tabel kecamatan pemicu → {_fcsv}")

_menit = pilihan.detik.sum() / 60
print(f"\n=== TARGET ({len(target)} DAS) ===")
print(pilihan[[DAS_NAMA, "provinsi", "PICU", "kat_maks", "bnpb_maks",
               "n_kec_picu", "luas_km2", "res", "msel", "hari_maks",
               "tgl_maks", "sel_maks_mm", "r24_mm", "rain_mmh",
               "kec_beda_hari"]].head(60).to_string(index=False))

print("\nsebaran pemicu:")
print(pilihan.PICU.value_counts().to_string())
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
