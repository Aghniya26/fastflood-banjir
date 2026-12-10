# ═══════════════════════════════════════════════════════════════════════
#  SEL 7 — Eksekusi FastFlood, MULTITHREAD        [16 Okt 2026, mandiri]
#
#  Sel ini mengimpor sendiri apa yang dipakainya dan memeriksa prasyarat,
#  jadi tidak bergantung versi Sel 2/6 mana yang ada di notebook.
#
#  Tiga penjaga mutu, masing-masing menangkap kegagalan senyap:
#   1. dimensi raster == dimensi whout → kalau tidak, hujan DIABAIKAN;
#      DEM dibuang dan percobaan berikutnya mencetak DEM segar
#   2. domain MENUTUPI poligon DAS     → kalau tidak, coba buffer lebih besar
#   3. infiltrasi aktual > 0 saat hujan > 0 → kalau nol, FastFlood
#      memodelkan hujan nol walau dimensinya cocok
#
#  Pagu FastFlood: domain maksimum 10.000 × 10.000 piksel (HTTP 400 di
#  atas itu). res_untuk_bbox() menurunkan resolusi sebelum request dikirim.
# ═══════════════════════════════════════════════════════════════════════
import os, json, glob, time, hashlib, random
import numpy as np, pandas as pd, geopandas as gpd, rasterio
from concurrent.futures import ThreadPoolExecutor, as_completed
from shapely.geometry import box as _box
from rasterio.warp import transform_bounds

_WAJIB = ["TGL_SIKLUS", "SIKLUS_JAM", "target", "GEOM_CAL", "kec", "KEC_EA", "TP24",
          "Pencatat", "BERHENTI", "_kunci_cetak", "SLUG", "bbox_aman",
          "pilih_resolusi", "msel_das", "tif_sah", "cache_sah",
          "berkas_cache", "buang_rusak", "payload_das", "jalankan",
          "infil_efektif", "raster_hujan_hari", "unggah", "hapus_unggahan",
          "bersihkan_unggahan", "status_kecamatan",
          "PREDICTOR_HUJAN", "BBOX_SPAN_MIN", "BUFFER_COBA", "MAKS_PX_SISI"]
_hilang = [n for n in _WAJIB if n not in globals()]
assert not _hilang, f"belum ada: {_hilang}\n  → jalankan ulang Sel 1–6"
assert globals().get("SEL1_OK"), "Sel 1 gagal di tengah — jalankan ulang Sel 1"
import inspect
assert "max(t, v)" in inspect.getsource(bbox_aman), \
       "bbox_aman masih versi LAMA (bisa memotong DAS) — perbarui Sel 2"
assert len(target), "target kosong — jalankan Sel 5 dulu"

FRAC_TUTUP_MIN = 0.995     # domain wajib menutupi ≥99,5% luas poligon DAS
SAMPEL_UJI     = None      # angka = uji sebagian dulu; None = batch penuh


def res_untuk_bbox(bbox, res_awal):
    """Turunkan resolusi sampai KEDUA sisi domain ≤ MAKS_PX_SISI piksel.

    Tangga resolusi biasa hanya melihat LUAS bbox; DAS yang sangat
    memanjang lolos pagu luas tapi melanggar pagu sisi, dan FastFlood
    menolaknya dengan HTTP 400 (kasus INDRAGIRI 10252×3884 pada 40 m).
    Perhitungan di EPSG:3857 — sumbu y memuai 1/cos(lintang).
    """
    lat = np.radians((bbox[1] + bbox[3]) / 2)
    lx  = (bbox[2]-bbox[0]) * 111319.49
    ly  = (bbox[3]-bbox[1]) * 111319.49 / max(np.cos(lat), 1e-6)
    i = next(j for j, (r, _) in enumerate(TANGGA_RES) if r == res_awal)
    while i < len(TANGGA_RES) - 1 and \
          max(lx, ly) / TANGGA_RES[i][1] > MAKS_PX_SISI:
        i += 1
    return TANGGA_RES[i]


# ═══ TAG CACHE ═══════════════════════════════════════════════════════
_MI  = "na" if MULT_INF   is None else f"{MULT_INF:g}".replace(".", "")
_IFS = "na" if INF_SKALAR is None else f"{INF_SKALAR:g}".replace(".", "")
_BD  = f"{BAGI_DUR:g}".replace(".", "")
_DJ  = f"{DUR_JAM:g}".replace(".", "")
_PARAM_RUN = dict(bagi_dur=BAGI_DUR, dur=DUR_JAM, mult_inf=MULT_INF,
                  inf=INF_SKALAR, d_inf=PAKAI_DINF, resample=RESAMPLE_HUJAN,
                  dem=DEM_MODEL, buffer=BUFFER_DEG, span=BBOX_SPAN_MIN,
                  raster=PAKAI_RASTER, pdcht=TAG_PDCHT,
                  siklus=f"{TGL_SIKLUS}{SIKLUS_JAM:02d}")
_HSH = hashlib.md5(json.dumps(_PARAM_RUN, sort_keys=True,
                              default=str).encode()).hexdigest()[:8]
_SUF = f"bd{_BD}_dj{_DJ}_mi{_MI}_if{_IFS}_{RESAMPLE_HUJAN[:3]}_{TAG_PDCHT}_{_HSH}"
PRE  = f"pdcht_{METODE}_"
json.dump(_PARAM_RUN, open(f"{DIR_CKPT}/param_{_SUF}.json", "w"),
          indent=2, default=str)
print(f"varian cache: {_SUF}")
print(f"  rain = R24/{BAGI_DUR:g} mm/jam × {DUR_JAM:g} jam "
      f"= {DUR_JAM/BAGI_DUR:.2f} × R24 mm")

HASIL, INFO_DAS, GEOM_DAS, KEC_DAS, GAGAL = {}, [], {}, {}, []
_gagal_beruntun = [0]

CKPT_GAGAL = []          # [VM] (berkas, sebab) — dibaca jalankan.py untuk notifikasi
if CKPT_HASIL and not ULANG_GAGAL:
    _ckpt = glob.glob(f"{DIR_CKPT}/hp_*_{_SUF}.pkl")
    for _f in _ckpt:
        # [VM] Baca lewat rclone bisa gagal sesaat. Dulu dilewati diam-diam
        #      (except: pass) — Das III: hp_SUNGAI_PETUNG_* ada sejak 24 Nov tapi
        #      tidak termuat. Kini dicoba 3×, lalu dicatat bila tetap gagal.
        for _ke in range(3):
            try:
                _d = pd.read_pickle(_f); HASIL[str(_d["NAMA_DAS"].iloc[0])] = _d
                break
            except Exception as _e:
                if _ke < 2:
                    time.sleep(5 * (_ke + 1))
                else:
                    CKPT_GAGAL.append((os.path.basename(_f),
                                       f"{type(_e).__name__}: {str(_e)[:80]}"))
    if HASIL:
        print(f"memulihkan {len(HASIL)} DAS dari checkpoint Drive")
    print(f"checkpoint: {len(_ckpt)} berkas | termuat {len(_ckpt) - len(CKPT_GAGAL)} "
          f"| gagal dibaca {len(CKPT_GAGAL)}")
    for _n, _s in CKPT_GAGAL:
        print(f"   ⚠️  checkpoint gagal dibaca (DAS akan dijalankan ulang): {_n} — {_s}")

# [VM] DAS yang PASTI gagal di sesi sebelumnya (cakupan domain < ambang, tak ada
#      kecamatan pelapor) dicatat di hg_*.json dan TIDAK diulang saat runtime
#      dimulai ulang. Dulu tidak dicatat: tiap restart mengulang 3 percobaan
#      (±4 panggilan API) per DAS dan hasilnya tetap gagal. Berkas berakhiran
#      _SUF, jadi dasarian berikutnya mencoba lagi. ULANG_GAGAL = True = coba lagi.
GAGAL_TETAP = {}
if CKPT_HASIL and not ULANG_GAGAL:
    _hg = glob.glob(f"{DIR_CKPT}/hg_*_{_SUF}.json")
    for _f in _hg:
        try:
            _j = json.load(open(_f)); GAGAL_TETAP[_j["NAMA_DAS"]] = _j["sebab"]
        except Exception:
            pass                       # tak terbaca → DAS dicoba lagi (aman, hanya lebih lama)
    GAGAL.extend({"NAMA_DAS": _n, "sebab": f"{_s} [sesi sebelumnya]"}
                 for _n, _s in GAGAL_TETAP.items() if _n in target)
    if _hg:
        print(f"gagal tetap: {len(_hg)} berkas | {len(GAGAL_TETAP)} DAS dilewati "
              f"(ULANG_GAGAL = True untuk mencoba lagi)")

sisa = [nd for nd in target if nd not in HASIL and nd not in GAGAL_TETAP]

if SAMPEL_UJI:
    _s = GEOM_CAL.loc[[n for n in target if n in GEOM_CAL.index]].copy()
    _s["_h"] = pd.qcut(_s.sel_maks_mm, 3, labels=False, duplicates="drop")
    _s["_l"] = pd.qcut(_s.luas_km2,    4, labels=False, duplicates="drop")
    _pilih = (_s.sort_values("sel_maks_mm", ascending=False)
                .groupby(["_h", "_l"], dropna=False).head(1)
                .head(SAMPEL_UJI).index.tolist())
    sisa = [nd for nd in _pilih if nd not in HASIL]
    print(f"MODE SAMPEL: {len(sisa)} dari {len(target)} DAS")

# ── rencana biaya sebelum satu pun panggilan API ─────────────────────
_ada = lambda p: os.path.exists(p) and os.path.getsize(p) > 1000
_pl, _dt = [], 0.0
for nd in sisa:
    _g = GEOM_CAL.loc[nd]
    _r0, _ = pilih_resolusi(float(_g.luas_bbox_km2))
    _bx = bbox_aman(*_g.geometry.bounds, buf=BUFFER_COBA[0])
    _r, _px = res_untuk_bbox(_bx, _r0)
    _bt = hashlib.md5(json.dumps([round(float(v), 4) for v in _bx])
                      .encode()).hexdigest()[:6]
    _dem = _ada(f"{OUTDIR}/dem_{SLUG(nd)}_{_r}_{_bt}/dem.tif")
    _lx = (_bx[2]-_bx[0]) * 111319.49
    _ly = (_bx[3]-_bx[1]) * 111319.49 / max(np.cos(np.radians((_bx[1]+_bx[3])/2)), 1e-6)
    _ms = _lx * _ly / _px**2 / 1e6
    _d  = DETIK_TETAP + DETIK_PER_MSEL*_ms + JEDA_API
    _d  = _d + DETIK_RASTER if _dem else _d*2 + DETIK_RASTER
    _pl.append({"dem_cache": _dem, "res": _r, "turun": _r != _r0}); _dt += _d
if _pl:
    _p = pd.DataFrame(_pl)
    print(f"rencana   : {len(_p)} DAS | DEM dari cache "
          f"{int(_p.dem_cache.sum())}/{len(_p)} "
          f"({int((~_p.dem_cache).sum())} perlu cetakan baru)")
    if int(_p.turun.sum()):
        print(f"            {int(_p.turun.sum())} DAS diturunkan resolusinya "
              f"karena pagu {MAKS_PX_SISI:,} px/sisi")
    print(f"perkiraan : {_dt/60:.0f} menit seri → ~{_dt/60/N_UTAS:.0f} menit "
          f"dengan {N_UTAS} utas")

print(f"\n{len(sisa)} DAS akan dijalankan ({len(HASIL)} sudah ada) "
      f"| {N_UTAS} utas | mult_inf={MULT_INF} | predictor={PREDICTOR_HUJAN}\n")


def kerja_das(nd):
    """Pipeline lengkap satu DAS di dalam utas. Tidak pernah melempar
    exception ke pool; semua hasil lewat nilai kembalian."""
    cat = Pencatat()
    try:
        if BERHENTI.is_set():
            return {"nd": nd, "ok": False, "sebab": "dihentikan", "cat": cat}

        baris = GEOM_CAL.loc[nd]; geom = baris.geometry
        res_awal, _ = pilih_resolusi(float(baris.luas_bbox_km2))
        cat(f"   {baris.luas_km2:,.1f} km² | bbox {baris.luas_bbox_km2:,.0f} km² "
            f"| {res_awal} | PDCHT kat {int(baris.kat_maks)}")

        # ── kecamatan pelapor: uji DUA ARAH di CRS luas-sama ─────────
        #  Ikut dilaporkan bila ≥5% luas kecamatan ada di dalam DAS, ATAU
        #  ≥10% luas DAS ada di kecamatan itu. Arah kedua menyelamatkan DAS
        #  kecil yang seluruhnya berada di dalam satu kecamatan besar.
        ii = np.asarray(kec.sindex.query(geom, predicate="intersects"))
        if ii.size == 0:
            return {"nd": nd, "ok": False, "sebab": "tak ada kecamatan", "cat": cat}
        gm  = gpd.GeoSeries([geom], crs=4326).to_crs(EA).iloc[0]
        sub = KEC_EA.iloc[np.sort(ii)]
        a   = sub.geometry.intersection(gm).area
        k   = kec.iloc[np.sort(ii)].copy()
        k["frac_das"]      = (a / sub["_luas"]).values
        k["frac_dari_das"] = (a / max(gm.area, 1e-9)).values
        k = k[(k.frac_das >= FRAC_DAS) | (k.frac_dari_das >= FRAC_DAS_DI_KEC)]
        if not len(k):
            return {"nd": nd, "ok": False, "sebab": "tak ada kecamatan pelapor",
                    "cat": cat}

        hari = int(baris.hari_maks); r24 = float(baris.r24_mm)
        cat(f"   hari {hari} ({baris.tgl_maks}) | sel terbasah "
            f"{baris.sel_maks_mm:.1f} mm | hujan wilayah {r24:.1f} mm "
            f"| {len(k)} kecamatan")

                # Percobaan TERBAIK disimpan, bukan hanya yang sempurna.
        # (frac, f, run_dir, tag, bbox, tif, res, dim)
        terbaik = (0.0, None, None, None, None, None, res_awal, None)
        _xd, _yd, _xu, _yu = geom.bounds

        #  gaya "utara_pas": tepi utara diletakkan PERSIS di batas utara DAS,
        #  tanpa buffer. Layanan DEM mengembalikan domain [2×utara, utara]
        #  untuk wilayah dekat khatulistiwa (terukur eksak pada 7 pengamatan),
        #  jadi jangkauan ke selatan maksimal justru saat tepi utara ditaruh
        #  sejauh mungkin dari khatulistiwa.
        RENCANA = [
            (BUFFER_COBA[0],  False, "normal"),
            (BUFFER_COBA[0],  True,  "utara_pas"),
            (BUFFER_COBA[-1], True,  "normal"),
        ]

        for i_c, (_buf, paksa_dem, gaya) in enumerate(RENCANA):
            bbox = bbox_aman(_xd, _yd, _xu, _yu, buf=_buf)
            if gaya == "utara_pas":
                bbox[3] = float(round(_yu, 6))       # tanpa buffer di utara
            res, px = res_untuk_bbox(bbox, res_awal)
            if res != res_awal:
                cat(f"   ⬇️  resolusi {res_awal} → {res} "
                    f"(pagu {MAKS_PX_SISI:,} px/sisi)")
            bb_tag   = hashlib.md5(json.dumps([round(float(v), 4) for v in bbox])
                                   .encode()).hexdigest()[:6]
            suf      = f"_{bb_tag}"
            tag      = f"{PRE}{SLUG(nd)}_h{hari}_{res}{suf}_{_SUF}"
            run_dir  = f"{OUTDIR}/{tag}"
            # [VM] Nama raster hujan WAJIB memuat sidik medan hujan. Versi ECMWF
            #      memakai siklus (B1); versi BMKG mengisi TGL_SIKLUS dengan hari
            #      pertama periode, jadi rakitan ulang periode yang sama dari
            #      terbitan lain akan memakai raster LAMA. _HSH memuat TAG_PDCHT
            #      (= TAG_PERIODE, berisi sidik rakitan) dan RESAMPLE_HUJAN.
            tif      = (f"{OUTDIR}/rain_{PRE}{SLUG(nd)}_h{hari}_{res}"
                        f"_bd{_BD}_p{PREDICTOR_HUJAN}{suf}_{_HSH}.tif")
            tag_dem  = f"dem_{SLUG(nd)}_{res}{suf}"
            dem_path = f"{OUTDIR}/{tag_dem}/dem.tif"
            if i_c:
                cat(f"   ↻ percobaan {i_c+1}/{len(RENCANA)}: buffer {_buf:g}°"
                    + (", tepi utara pas" if gaya == "utara_pas" else "")
                    + (" + DEM baru" if paksa_dem else ""))

            if cache_sah(run_dir) and not paksa_dem:
                cat("   ⏭️  cache run"); f = berkas_cache(run_dir)
            else:
                if paksa_dem or (os.path.exists(dem_path) and not tif_sah(dem_path)):
                    buang_rusak(dem_path, cat); buang_rusak(tif, cat)
                if not tif_sah(dem_path):
                    cat("   cetakan DEM…")
                    fd = jalankan(payload_das(bbox, 10.0, 6.0, res), tag_dem,
                                  pakai_cache=False, cat=cat)
                    dem_path = fd.get("dem.tif", dem_path)
                    if not tif_sah(dem_path):
                        _adaf = bool(dem_path) and os.path.exists(dem_path)
                        if _adaf: buang_rusak(dem_path, cat)
                        if i_c < len(RENCANA) - 1:
                            cat("   ⚠️  cetakan DEM gagal — coba strategi berikutnya")
                            continue
                        return {"nd": nd, "ok": False, "hitung_gagal": not _adaf,
                                "sebab": f"cetakan DEM gagal "
                                         f"({sorted(fd) if fd else '-'})",
                                "cat": cat}
                if os.path.exists(tif) and not tif_sah(tif):
                    buang_rusak(tif, cat)
                if tif_sah(tif):
                    cat(f"   ⏭️  raster hujan dari cache "
                        f"({os.path.getsize(tif)/1e6:.1f} MB)")
                else:
                    raster_hujan_hari(hari, dem_path, tif, cat=cat)
                url = unggah(tif, cat=cat)
                if not url:
                    return {"nd": nd, "ok": False, "hitung_gagal": True,
                            "sebab": "unggahan gagal", "cat": cat}
                f = jalankan(payload_das(bbox, {"url": url}, DUR_JAM, res,
                                         inf=INF_SKALAR, d_inf=PAKAI_DINF,
                                         mult_inf=MULT_INF), tag,
                             pakai_cache=False, cat=cat)
                hapus_unggahan(url, cat)

            _p_who = f.get("whout.tif", "")
            if not tif_sah(_p_who):
                _adaf = bool(_p_who) and os.path.exists(_p_who)
                if _adaf: buang_rusak(_p_who, cat)
                if i_c < len(RENCANA) - 1:
                    cat("   ⚠️  whout tidak ada/terpotong — coba lagi"); continue
                return {"nd": nd, "ok": False, "hitung_gagal": not _adaf,
                        "sebab": "whout.tif tidak ada/terpotong", "cat": cat}

            # penjaga 1: raster hujan benar-benar dipakai?
            if tif_sah(tif):
                with rasterio.open(_p_who) as s1, rasterio.open(tif) as s2:
                    dw, dr = (s1.width, s1.height), (s2.width, s2.height)
                if dw != dr:
                    cat(f"   ⚠️  dimensi tidak cocok whout {dw} vs raster {dr} "
                        f"— grid DEM basi, dibuang")
                    buang_rusak(dem_path, cat); buang_rusak(tif, cat); continue
                cat(f"   ✓ raster dipakai ({dr[0]}×{dr[1]})")

            # penjaga 2: seberapa besar domain MENUTUPI poligon DAS?
            with rasterio.open(_p_who) as s:
                b4 = transform_bounds(s.crs, "EPSG:4326", *s.bounds)
                dim_who = (s.width, s.height)
            frac_tutup = geom.intersection(_box(*b4)).area / max(geom.area, 1e-12)
            _melar = ((b4[2]-b4[0]) * (b4[3]-b4[1])) / \
                     max((bbox[2]-bbox[0]) * (bbox[3]-bbox[1]), 1e-12)
            if frac_tutup > terbaik[0]:
                terbaik = (frac_tutup, f, run_dir, tag, bbox, tif, res, dim_who)
            if frac_tutup >= FRAC_TUTUP_MIN:
                cat(f"   ✓ domain menutupi {frac_tutup:.1%} DAS "
                    f"| melar {_melar:.1f}× dari bbox" +
                    ("  ← pemborosan besar" if _melar > 4 else ""))
                break
            cat(f"   ⚠️  domain menutupi {frac_tutup:.1%} DAS "
                f"(whout {dim_who}; minta lat {bbox[1]:.4f}…{bbox[3]:.4f}, "
                f"kembali {b4[1]:.4f}…{b4[3]:.4f})")

        # ── putuskan: sempurna, sebagian, atau gagal ─────────────────
        if terbaik[1] is None:
            return {"nd": nd, "ok": False,
                    "sebab": f"tidak ada percobaan yang menghasilkan whout",
                    "cat": cat}
        if terbaik[0] < FRAC_TUTUP_TERIMA:
            return {"nd": nd, "ok": False,
                    "sebab": f"cakupan terbaik hanya {terbaik[0]:.1%} "
                             f"(< {FRAC_TUTUP_TERIMA:.0%})", "cat": cat}
        if terbaik[0] < FRAC_TUTUP_MIN:
            cat(f"   ⚠️  DITERIMA SEBAGIAN: {terbaik[0]:.1%} DAS termodel; "
                f"genangan di {1-terbaik[0]:.1%} sisanya TIDAK dihitung")
        frac_pakai, f, run_dir, tag, bbox, tif, res, _ = terbaik
        # ── infiltrasi aktual (penanda, bukan penyaring) ─────────────
        ie   = infil_efektif(run_dir)
        rmid = r24 / BAGI_DUR
        sisa_mmh = rmid - (ie or 0)
        cat(f"   infiltrasi aktual {ie} mm/jam"
            + ("  ← ≥ rata-rata wilayah; limpasan hanya di sel terbasah"
               if sisa_mmh <= 0 else f"  ← limpasan rata-rata {sisa_mmh:.2f} mm/jam"))
        # penjaga 3: raster diterima tapi tidak terbaca?
        if (ie or 0) <= 0.001 and rmid > 0.1:
            cat(f"   🚨 infiltrasi aktual 0 padahal hujan {rmid:.2f} mm/jam — "
                f"raster kemungkinan tidak terbaca FastFlood. Periksa "
                f"{run_dir}/stdout.txt; bila berulang set PREDICTOR_HUJAN = 1")

        # ── status per kecamatan ─────────────────────────────────────
        st = status_kecamatan(run_dir, geom, k, cat=cat)
        st["frac_termodel"] = round(float(frac_pakai), 4)
        st["NAMA_DAS"], st["hari_maks"], st["tgl_maks"] = nd, hari, baris.tgl_maks
        st["r24_mm"], st["sel_maks_mm"] = r24, float(baris.sel_maks_mm)
        st["rain_mmh"], st["dur_jam"]   = rmid, DUR_JAM
        st["inf_aktual"], st["tag"], st["res"] = ie, tag, res
        st["kat_pdcht"] = int(baris.kat_maks)
        hasil_st = st.join(k.set_index("KEC_ID")[["geometry"]])
        cat(f"   {st.status.value_counts().to_dict()}")
        if CKPT_HASIL:
            hasil_st.to_pickle(f"{DIR_CKPT}/hp_{SLUG(nd)}_{_SUF}.pkl")

        return {"nd": nd, "ok": True, "cat": cat, "st": hasil_st, "geom": geom,
                "kec": k, "tag": tag,
                "info": {"NAMA_DAS": nd, "provinsi": baris.provinsi,
                         "kat_pdcht": int(baris.kat_maks),
                         "luas_km2": round(float(baris.luas_km2), 1),
                         "luas_bbox_km2": float(baris.luas_bbox_km2), "res": res,
                         "msel": float(baris.msel), "n_kec": len(k),
                         "hari_maks": hari, "tgl_maks": baris.tgl_maks,
                         "sel_maks_mm": float(baris.sel_maks_mm), "r24_mm": r24,
                         "rain_mmh": round(rmid, 2), "inf_aktual": ie,
                         "limpasan_mmh": round(float(sisa_mmh), 2),
                         "irisan_km2": float(baris.irisan_km2),
                         "frac_termodel": round(float(frac_pakai), 4),
                         "frac_warn": float(baris.frac_warn), "tag": tag}}

    except Exception as e:
        import traceback
        cat(f"   💥 {type(e).__name__}: {e}")
        cat("   " + traceback.format_exc()[-600:])
        return {"nd": nd, "ok": False, "sebab": f"exception {type(e).__name__}",
                "cat": cat}


_t0 = time.time()
BERHENTI.clear()

with ThreadPoolExecutor(max_workers=N_UTAS) as ex:
    futur = {ex.submit(kerja_das, nd): nd for nd in sisa}
    for n_sel, fu in enumerate(as_completed(futur), 1):
        nd = futur[fu]          # [VM] salah ketik di notebook 19 Nov: "futur[fu]." (SyntaxError)
        try:
            h = fu.result()
        except Exception as e:
            h = {"nd": nd, "ok": False, "sebab": f"future {type(e).__name__}: {e}",
                 "cat": Pencatat()}
        with _kunci_cetak:
            print(f"\n[{n_sel}/{len(sisa)}] {nd}")
            print(h["cat"].teks())
            if h["ok"]:
                HASIL[nd] = h["st"]; GEOM_DAS[nd] = h["geom"]
                KEC_DAS[nd] = h["kec"]; INFO_DAS.append(h["info"])
                _gagal_beruntun[0] = 0
            else:
                print(f"   ❌ {h.get('sebab','?')}")
                GAGAL.append({"NAMA_DAS": nd, "sebab": h.get("sebab", "?")})
                # [VM] gagal yang PASTI berulang → catat, supaya restart tidak mengulangnya
                if CKPT_HASIL and str(h.get("sebab", "")).startswith(
                        ("cakupan terbaik", "tak ada kecamatan")):
                    json.dump({"NAMA_DAS": nd, "sebab": h["sebab"]},
                              open(f"{DIR_CKPT}/hg_{SLUG(nd)}_{_SUF}.json", "w"))
                if h.get("hitung_gagal"):          # hanya kegagalan API
                    _gagal_beruntun[0] += 1
                    if _gagal_beruntun[0] >= MAKS_GAGAL_BERUNTUN and not BERHENTI.is_set():
                        BERHENTI.set()
                        print(f"\n⛔ {_gagal_beruntun[0]} kegagalan API beruntun — "
                              f"pemutus arus menyala. Checkpoint aman; "
                              f"jalankan ulang sel ini nanti.")
            _l = time.time() - _t0
            print(f"   [{len(HASIL)} selesai | {_l/60:.1f} menit | "
                  f"sisa ~{max(_l/n_sel*(len(sisa)-n_sel)/60, 0):.1f} menit]")

bersihkan_unggahan()      # sapu sisa berkas publik, termasuk dari sesi lama

print(f"\n\n═══ selesai: {len(HASIL)} dari {len(target)} DAS dalam "
      f"{(time.time()-_t0)/60:.1f} menit ═══")
if GAGAL:
    print(f"\ngagal ({len(GAGAL)}):")
    print(pd.DataFrame(GAGAL).to_string(index=False))
if INFO_DAS:
    print("\n" + pd.DataFrame(INFO_DAS)[
        ["NAMA_DAS", "provinsi", "kat_pdcht", "res", "n_kec", "hari_maks",
         "sel_maks_mm", "r24_mm", "inf_aktual", "limpasan_mmh"]
    ].to_string(index=False))
