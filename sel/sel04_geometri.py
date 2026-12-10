# ═══════════════════════════════════════════════════════════════════════
#  SEL 4 — Geometri: kecamatan dan DAS (dissolve + explode)
#                                            [10 Des 2026 · tanpa PDCHT/BNPB]
#  Profil shapefile kecamatan DIDETEKSI, tidak ditebak: dua berkas yang
#  Anda pakai memberi ARTI BERBEDA pada WADMKK.
#  Sel ini juga MENGHANGATKAN spatial index sebelum multithread dimulai.
#
#  DIBUANG dari versi sebelumnya: _muat_pdcht() dan _muat_bnpb(). Pemicu
#  kini hanya hujan, jadi tidak ada lagi status kerawanan atau poligon
#  peringatan yang perlu dipasang ke kecamatan.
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

#  Pemicu tunggal berarti setiap kecamatan HARUS kejatuhan grid hujan.
#  Grid BMKG (lon 93,000–141,975 | lat −11,975–8,000) lebih sempit dari
#  grid ECMWF lama, jadi kecamatan di luar jangkauan akan dianggap tidak
#  hujan dan TIDAK PERNAH terpicu — tanpa satu pun pesan galat. Diperiksa
#  di sini, bukan di Sel 5, supaya terlihat sebelum ada yang dijalankan.
if {"LONV", "LATV"} <= set(globals()):
    _bk = kec.total_bounds                    # minx, miny, maxx, maxy
    _hx = max(LONV[0] - DLON/2 - _bk[0], 0) + max(_bk[2] - (LONV[-1] + DLON/2), 0)
    _hy = max(LATV[0] - DLAT/2 - _bk[1], 0) + max(_bk[3] - (LATV[-1] + DLAT/2), 0)
    if _hx > 1e-6 or _hy > 1e-6:
        _lr = kec[~kec.geometry.apply(
            lambda g: (g.bounds[0] >= LONV[0]  - DLON/2) and
                      (g.bounds[2] <= LONV[-1] + DLON/2) and
                      (g.bounds[1] >= LATV[0]  - DLAT/2) and
                      (g.bounds[3] <= LATV[-1] + DLAT/2))]
        print(f"⚠️  {len(_lr):,} kecamatan menyentuh/melampaui tepi grid hujan "
              f"(bujur {_hx:.3f}° · lintang {_hy:.3f}° di luar)")
        if len(_lr):
            print("    contoh: " + "; ".join(_lr.LABEL.head(5).astype(str)))
            print("    kecamatan yang SEPENUHNYA di luar grid akan jatuh ke "
                  "sel terdekat (lihat hitungan di Sel 5) dan hujannya "
                  "mungkin tidak mewakili.")
    else:
        print("cakupan grid hujan: seluruh kecamatan di dalam grid ✅")
else:
    print("  (lewati cek cakupan grid — jalankan Sel 3 dulu)")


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
