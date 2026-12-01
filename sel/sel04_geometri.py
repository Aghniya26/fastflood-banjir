# ═══════════════════════════════════════════════════════════════════════
#  SEL 4 — Geometri: kecamatan (+ kerawanan BNPB), DAS, dan PDCHT
#
#  Profil shapefile kecamatan DIDETEKSI, tidak ditebak: dua berkas yang
#  Anda pakai memberi ARTI BERBEDA pada WADMKK.
#  Sel ini juga MENGHANGATKAN spatial index sebelum multithread dimulai,
#  dan memasang kolom kec['S_BNPB'] yang dipakai gerbang pemicu Sel 5.
# ═══════════════════════════════════════════════════════════════════════
with fiona.open(SHP_KEC) as _src:
    KOL_ADA = set(_src.schema["properties"].keys())

PROFIL = {
    "wadmkc": {"tanda": "WADMKC", "id": "OBJECTID", "nama": "WADMKC",
               "kab": "WADMKK",   "prov": "WADMPR"},
    "base":   {"tanda": "FIDZ",   "id": "FIDZ",     "nama": "WADMKK",
               "kab": "KABUPATEN","prov": "PROVINSI"},
}
PROFIL_KEC = next((n for n, p in PROFIL.items() if p["tanda"] in KOL_ADA), None)
assert PROFIL_KEC, (f"skema shapefile tidak dikenali.\n  kolom ada: "
                    f"{sorted(KOL_ADA)}\n  tambahkan profil baru di dict PROFIL")
_p = PROFIL[PROFIL_KEC]
KEC_ID_SRC, KEC_NAMA, KEC_KAB, KEC_PROV = _p["id"], _p["nama"], _p["kab"], _p["prov"]
_kurang = [c for c in (KEC_ID_SRC, KEC_NAMA, KEC_KAB, KEC_PROV) if c not in KOL_ADA]
assert not _kurang, f"profil '{PROFIL_KEC}' tapi kolom {_kurang} tidak ada"
print(f"profil kecamatan: '{PROFIL_KEC}' | id={KEC_ID_SRC} nama={KEC_NAMA} "
      f"kab={KEC_KAB} prov={KEC_PROV}")


def _ke_id(s):
    """ID → teks stabil. OBJECTID/FIDZ bisa float; astype(str) langsung
    menghasilkan '1.0' dan merusak join antar-sel."""
    v = pd.to_numeric(s, errors="coerce")
    if v.notna().all():
        return v.astype("int64").astype(str)
    return s.astype(str).str.strip()


def _muat_kec():
    g = gpd.read_file(SHP_KEC).to_crs(4326)
    g = g[[KEC_ID_SRC, KEC_NAMA, KEC_KAB, KEC_PROV, "geometry"]].copy()
    g["KEC_ID"] = _ke_id(g[KEC_ID_SRC])
    g["LABEL"]  = g[KEC_NAMA].astype(str) + ", " + g[KEC_KAB].astype(str)
    g = g[g.geometry.notna() & ~g.geometry.is_empty]
    return g.reset_index(drop=True)

kec = ckpt(f"kec_{PROFIL_KEC}_4326", _muat_kec)
assert kec["KEC_ID"].is_unique, f"KEC_ID tidak unik — periksa kolom {KEC_ID_SRC}"
print(f"kecamatan: {len(kec):,} | kab/kota {kec[KEC_KAB].nunique()} "
      f"| provinsi {kec[KEC_PROV].nunique()}")
print(f"contoh   : {kec['LABEL'].iloc[0]}      ← harus '<kecamatan>, <kabupaten>'")

KEC_EA = kec.to_crs(EA)
KEC_EA["_luas"] = KEC_EA.geometry.area
_ = kec.sindex, KEC_EA.sindex                 # hangatkan sebelum multithread


# ── status kerawanan banjir BNPB per kecamatan ────────────────────────
#  Hasil akhir: kolom kec["S_BNPB"] berisi salah satu dari STATUS_BNPB.
#  Kecamatan tanpa data mana pun → "AMAN" (tidak memicu lewat jalur BNPB,
#  tapi tetap bisa terpicu oleh hujan ≥ AMBANG_HUJAN_PAKSA).
def _norm_bnpb(s):
    v = (s.astype(str).str.upper().str.strip()
          .str.replace(r"\s+", " ", regex=True)
          .str.replace(r"^SGT\b", "SANGAT", regex=True)
          .str.replace("SANGATRENTAN", "SANGAT RENTAN"))
    return v.where(v.isin(STATUS_BNPB), "AMAN")


def _ringkas_bnpb(df, kunci):
    """Satu kunci bisa muncul beberapa kali (poligon terpecah, join spasial
    di perbatasan). Ambil status TERPARAH, jangan yang kebetulan pertama."""
    d = df.copy()
    d["_u"] = d["S_BNPB"].map(URUT_BNPB).fillna(0)
    d = d.sort_values("_u").drop_duplicates(kunci, keep="last")
    return d[[kunci, "S_BNPB"]].reset_index(drop=True)


def _muat_bnpb():
    # (a) kolom sudah menyatu di SHP_KEC → tanpa join sama sekali
    if BNPB_KOL in KOL_ADA:
        a = gpd.read_file(SHP_KEC, ignore_geometry=True)
        print(f"    '{BNPB_KOL}' ada di SHP_KEC → dibaca langsung, tanpa join")
        return _ringkas_bnpb(pd.DataFrame({"KEC_ID": _ke_id(a[KEC_ID_SRC]),
                                           "S_BNPB": _norm_bnpb(a[BNPB_KOL])}),
                             "KEC_ID")

    g = gpd.read_file(SHP_BNPB)
    assert BNPB_KOL in g.columns, (f"'{BNPB_KOL}' tidak ada di SHP_BNPB.\n"
                                   f"  kolom tersedia: {sorted(g.columns)}")
    g["S_BNPB"] = _norm_bnpb(g[BNPB_KOL])
    atr = gpd.read_file(SHP_KEC, ignore_geometry=True)

    # (b) join atribut lewat kunci yang ada di KEDUA berkas
    kunci = BNPB_KUNCI or next(
        (k for k in (KEC_ID_SRC, "FIDZ", "OBJECTID", "IDKEC", "KODE_KEC")
         if k in g.columns and k in KOL_ADA), None)
    if kunci:
        kiri  = pd.DataFrame({"KEC_ID": _ke_id(atr[KEC_ID_SRC]),
                              "_k": _ke_id(atr[kunci])})
        kanan = _ringkas_bnpb(pd.DataFrame({"_k": _ke_id(g[kunci]),
                                            "S_BNPB": g["S_BNPB"]}), "_k")
        o = kiri.merge(kanan, on="_k", how="left")
        tutup = o.S_BNPB.notna().mean()
        print(f"    join atribut lewat '{kunci}': {tutup:.1%} kecamatan dapat status")
        if tutup >= 0.5:
            return _ringkas_bnpb(o.fillna({"S_BNPB": "AMAN"}), "KEC_ID")
        print("    cakupan terlalu rendah → beralih ke join spasial")

    # (c) join spasial: titik wakil kecamatan di dalam poligon BNPB
    ttk = gpd.GeoDataFrame(kec[["KEC_ID"]].copy(),
                           geometry=kec.representative_point(), crs=4326)
    sj = gpd.sjoin(ttk, g[["S_BNPB", "geometry"]].to_crs(4326),
                   predicate="within", how="left")
    print(f"    join spasial: {sj.S_BNPB.notna().mean():.1%} kecamatan dapat status")
    return _ringkas_bnpb(sj[["KEC_ID", "S_BNPB"]].fillna({"S_BNPB": "AMAN"}),
                         "KEC_ID")


if (BNPB_KOL in KOL_ADA) or SHP_BNPB:
    _tag_bnpb = hashlib.md5(
        f"{SHP_BNPB}|{BNPB_KOL}|{BNPB_KUNCI}|{SHP_KEC}".encode()).hexdigest()[:8]
    BNPB_TBL = ckpt(f"bnpb_{PROFIL_KEC}_{_tag_bnpb}", _muat_bnpb)
    kec["S_BNPB"] = (kec["KEC_ID"].map(BNPB_TBL.set_index("KEC_ID")["S_BNPB"])
                     .fillna("AMAN"))
else:
    kec["S_BNPB"] = "AMAN"
    print("  BNPB: tidak ada sumber status (SHP_BNPB=None dan kolom tidak ada "
          "di SHP_KEC)\n        → semua kecamatan 'AMAN'; hanya pemicu PDCHT "
          "dan hujan ekstrem yang aktif")

KEC_EA["S_BNPB"] = kec["S_BNPB"].values
_vc = kec["S_BNPB"].value_counts().reindex(STATUS_BNPB).fillna(0).astype(int)
print("kerawanan BNPB: " + " | ".join(f"{s} {int(n):,}" for s, n in _vc.items()))
assert _vc.sum() == len(kec)
if _vc[["RENTAN", "SANGAT RENTAN"]].sum() == 0:
    print("  PERINGATAN: tidak ada satu pun kecamatan Rentan/Sangat Rentan. "
          "Periksa nama kolom BNPB_KOL atau kunci join.")


TAG_DAS = f"{'gab' if GABUNG_NOMOR else 'asli'}{'_pch' if PECAH_MULTIPART else ''}"

def _muat_dasg():
    """Dissolve per nama lalu EXPLODE.

    Kenapa explode: dissolve menghasilkan MultiPolygon yang tersebar (mis.
    pulau-pulau), dan bbox dari MultiPolygon seperti itu bisa 10× lebih besar
    dari DAS-nya — domain FastFlood meledak. Tiap bagian diberi akhiran " #n".
    """
    das = gpd.read_file(SHP_DAS).to_crs(4326)
    tmp = das.copy()
    tmp["_nama"] = (tmp[DAS_NAMA].astype(str).str.strip()
                      .str.replace(r"\s+\d+$", "", regex=True)
                    if GABUNG_NOMOR else tmp[DAS_NAMA].astype(str))
    d  = tmp.dissolve(by="_nama").reset_index()[["_nama", "geometry"]]
    d  = d.rename(columns={"_nama": DAS_NAMA})
    n0 = len(d)
    if PECAH_MULTIPART:
        d = d.explode(index_parts=False).reset_index(drop=True)
        n = d.groupby(DAS_NAMA)[DAS_NAMA].transform("size")
        k = d.groupby(DAS_NAMA).cumcount() + 1
        d[DAS_NAMA] = np.where(n > 1, d[DAS_NAMA] + " #" + k.astype(str), d[DAS_NAMA])
        print(f"    pecah multipart: {n0:,} → {len(d):,} bagian")
    d = d[d.geometry.notna() & ~d.geometry.is_empty].reset_index(drop=True)
    d["luas_km2"] = (d.to_crs(EA).area / 1e6).round(3)
    return d

dasg = ckpt(f"dasg_{TAG_DAS}", _muat_dasg)
assert dasg[DAS_NAMA].is_unique, "nama DAS tidak unik"

# Luas bbox yang AKAN dikirim — penentu biaya dan resolusi.
_bb = dasg.geometry.bounds
_x0, _y0 = _bb.minx - BUFFER_DEG, _bb.miny - BUFFER_DEG
_x1, _y1 = _bb.maxx + BUFFER_DEG, _bb.maxy + BUFFER_DEG
_mx = (_x1 - _x0) * 111320 * np.cos(np.radians((_y0 + _y1) / 2))
_my = (_y1 - _y0) * 110570
dasg["luas_bbox_km2"] = (_mx * _my / 1e6).round(1)
dasg["rasio_bbox"]    = (dasg.luas_km2 / dasg.luas_bbox_km2.clip(lower=1e-6)).round(4)
dasg["res"]  = dasg.luas_bbox_km2.apply(lambda a: pilih_resolusi(a)[0])
dasg["msel"] = dasg.luas_bbox_km2.apply(msel_das).round(2)
_ = dasg.sindex

print(f"DAS      : {len(dasg):,} bagian | luas {dasg.luas_km2.min():.2f}–"
      f"{dasg.luas_km2.max():,.0f} km² | bbox s/d {dasg.luas_bbox_km2.max():,.0f} km²")
print(dasg.res.value_counts().reindex([r for r, _ in TANGGA_RES]).to_string())


def _muat_pdcht():
    lay = LAYER_PDCHT or fiona.listlayers(GDB_PDCHT)[0]
    g = gpd.read_file(GDB_PDCHT, layer=lay).to_crs(4326)
    assert PD_INDEX in g.columns, f"{PD_INDEX} tidak ada; kolom: {list(g.columns)}"
    g[PD_INDEX] = pd.to_numeric(g[PD_INDEX], errors="coerce").fillna(0)
    g = g[g.geometry.notna() & ~g.geometry.is_empty].copy()
    rusak = ~g.geometry.is_valid
    if rusak.any():
        g.loc[rusak, "geometry"] = g.loc[rusak, "geometry"].buffer(0)
        print(f"    {int(rusak.sum())} poligon diperbaiki (buffer 0)")
    return g.reset_index(drop=True)

pdcht = ckpt(f"pdcht_{TAG_PDCHT}", _muat_pdcht)
print(f"\nPDCHT    : {len(pdcht):,} poligon | layer {LAYER_PDCHT}")
print(pdcht.groupby([PD_INDEX, PD_KAT]).size().to_string())
