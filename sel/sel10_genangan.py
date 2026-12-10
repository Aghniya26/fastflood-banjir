# ═══════════════════════════════════════════════════════════════════════
#  SEL 10 — KELUARAN 2: shapefile GENANGAN per kelas kedalaman
#
#  Kenapa dibuat vektor, bukan memberikan whout.tif: whout.tif berada di
#  EPSG:3857 (pseudomercator) dan bbox-nya melar ke batas ubin DEM. Dibuka
#  langsung di ArcGIS tanpa memperhatikan CRS, hasilnya tampak bergeser —
#  itulah masalah yang dilaporkan rekan Anda. Di sini raster dipotong ke
#  poligon DAS, diklasifikasikan, divektorkan, lalu diproyeksikan dengan
#  benar ke EPSG:4326.
#
#  Langkah tiap DAS:
#   1. topeng_lengkap() → kedalaman + mask sah + mask kanal, TERPISAH
#      BENTUK poligon memakai `sah` saja → genangan TIDAK terbelah alur
#      sungai, di peta tampak menyambung seperti banjir sungguhan.
#      LUAS dikoreksi memakai `kanal` → LUAS_KM2 tetap tidak memuat air
#      di badan sungai. Bentuk dan luas sengaja dipisah.
#   2. klasifikasi 3 kelas, SAMA dengan matriks status:
#         dangkal 5–20 cm | sedang 20–50 cm | dalam >50 cm
#   3. sieve     → buang bercak < SIEVE_SEL sel (derau piksel tunggal)
#   4. shapes()  → poligonisasi
#   5. simplify di CRS meter, lalu to_crs(4326)
#   6. dissolve per (DAS, kelas) → berkas ringan, tabel atribut bersih
# ═══════════════════════════════════════════════════════════════════════
assert HASIL, "tidak ada hasil — jalankan Sel 7 dulu"
assert "GEOM_CAL" in globals(), "GEOM_CAL hilang — jalankan Sel 5 dulu"

# GEOM_DAS dan INFO_DAS hanya terisi untuk DAS yang DIJALANKAN di sesi ini.
# Setelah batch dipulihkan dari checkpoint keduanya praktis kosong, jadi
# keduanya DIBANGUN ULANG dari HASIL + GEOM_CAL. Dengan begini Sel 8–11 bisa
# dijalankan kapan saja tanpa menjalankan ulang FastFlood.
def ringkas_das():
    """Ringkasan per DAS dari checkpoint (HASIL) digabung atribut geometri
    (GEOM_CAL). Menggantikan INFO_DAS yang hanya berisi sesi berjalan."""
    baris = []
    for nd, st in HASIL.items():
        amb = lambda k, d=None: (st[k].iloc[0] if k in st.columns and len(st) else d)
        g = GEOM_CAL.loc[nd] if nd in GEOM_CAL.index else None
        baris.append({
            "NAMA_DAS":      nd,
            "provinsi":      (str(g.provinsi) if g is not None else "—"),
            "kat_pdcht":     int(amb("kat_pdcht", 0) or 0),
            "luas_km2":      (round(float(g.luas_km2), 1) if g is not None else np.nan),
            "luas_bbox_km2": (float(g.luas_bbox_km2) if g is not None else np.nan),
            "msel":          (float(g.msel) if g is not None else np.nan),
            "res":           str(amb("res", "")),
            "n_kec":         int(len(st)),
            "hari_maks":     int(amb("hari_maks", 0) or 0),
            "tgl_maks":      str(amb("tgl_maks", "")),
            "sel_maks_mm":   float(amb("sel_maks_mm", 0.0) or 0.0),
            "r24_mm":        float(amb("r24_mm", 0.0) or 0.0),
            "rain_mmh":      float(amb("rain_mmh", 0.0) or 0.0),
            "inf_aktual":    amb("inf_aktual"),
            "genangan_km2":  round(float(st["genangan_km2"].sum()), 3)
                             if "genangan_km2" in st.columns else np.nan,
            "irisan_km2":    (float(g.irisan_km2) if g is not None else np.nan),
            "frac_warn":     (float(g.frac_warn) if g is not None else np.nan),
            "tag":           amb("tag"),
        })
    return pd.DataFrame(baris).set_index("NAMA_DAS")

INFO_IDX = ringkas_das()
GEOM_DAS = {nd: GEOM_CAL.loc[nd].geometry for nd in HASIL if nd in GEOM_CAL.index}

_tanpa_geom = [nd for nd in HASIL if nd not in GEOM_DAS]
_tanpa_tag  = INFO_IDX.index[INFO_IDX["tag"].isna()].tolist()
print(f"{len(HASIL)} DAS berhasil | geometri {len(GEOM_DAS)} | "
      f"tag lengkap {int(INFO_IDX['tag'].notna().sum())}")
if _tanpa_geom: print(f"⚠️  tanpa geometri (nama berubah di Sel 5?): {_tanpa_geom}")
if _tanpa_tag:  print(f"⚠️  tanpa tag (checkpoint versi lama): {_tanpa_tag}")
assert len(GEOM_DAS), "tidak ada geometri yang cocok — periksa GABUNG_NOMOR/PECAH_MULTIPART di Sel 1"
def poligon_genangan(nd, cat=print):
    """Vektorkan genangan satu DAS → GeoDataFrame EPSG:4326, atau None."""
    inf = INFO_IDX.loc[nd] if nd in INFO_IDX.index else None
    tag = inf["tag"] if inf is not None else None
    if tag is None:
        cat(f"   {nd}: tag tidak diketahui — dilewati"); return None
    run_dir = f"{OUTDIR}/{tag}"
    if not os.path.exists(f"{run_dir}/whout.tif"):
        cat(f"   {nd}: whout.tif tidak ada"); return None

    d, tr, crs, sah, kanal = topeng_lengkap(run_dir, GEOM_DAS[nd], cat=cat)
    if not BUANG_KANAL:
        kanal = np.zeros(d.shape, bool)       # alur sungai diabaikan penuh

    # 2) klasifikasi. Kanal memotong BENTUK hanya bila diminta di Sel 1.
    #  Kalau bentuk sudah dipotong, pembilang dan penyebut fraksi di
    #  langkah 3b menjadi sama → F_KANAL = 0 dan LUAS_KM2 = LUAS_BRT,
    #  tanpa perlu cabang terpisah. Luas tidak pernah dikurangi dua kali.
    bentuk = (sah & ~kanal) if KANAL_POTONG_BENTUK else sah
    kls = np.zeros(d.shape, "uint8")
    for i, (_, lo, hi) in enumerate(KELAS_GENANG, start=1):
        kls[bentuk & (d >= lo) & (d < hi)] = i
    if kls.max() == 0:
        cat(f"   {nd}: tidak ada genangan ≥ {D_MIN_TAMPIL*100:.0f} cm"); return None

    # 3) buang bercak kecil
    if SIEVE_SEL > 0:
        kls = sieve(kls, size=SIEVE_SEL, connectivity=8)
        if kls.max() == 0:
            cat(f"   {nd}: semua bercak < {SIEVE_SEL} sel"); return None

    # 3b) fraksi piksel BUKAN kanal per kelas → pengoreksi luas.
    #  Dihitung dari raster yang SUDAH disieve agar konsisten dengan poligon
    #  yang terbit. Distorsi luas piksel EPSG:3857 saling hapus karena
    #  pembilang dan penyebut berada di raster yang sama.
    _nk  = len(KELAS_GENANG)
    _tot = np.bincount(kls.ravel(), minlength=_nk + 1).astype(float)
    _bkn = np.bincount(kls[~kanal].ravel(), minlength=_nk + 1).astype(float)
    frak = np.divide(_bkn, _tot, out=np.ones(_nk + 1), where=_tot > 0)

    # 4) poligonisasi
    rec = [(_shape(g), int(v)) for g, v in
           shapes(kls, mask=kls > 0, transform=tr, connectivity=8)]
    if not rec:
        return None
    g = gpd.GeoDataFrame({"KELAS_N": [v for _, v in rec]},
                         geometry=[s for s, _ in rec], crs=crs)

    # 5) sederhanakan di CRS meter lalu ke 4326
    if SIMPL_M > 0:
        g["geometry"] = g.geometry.simplify(SIMPL_M, preserve_topology=True)
    g = g[g.geometry.notna() & ~g.geometry.is_empty]
    if not len(g):
        return None

    # 6) satukan per kelas
    g = g.dissolve(by="KELAS_N").reset_index()
    if PECAH_GENANG:
        g = g.explode(index_parts=False).reset_index(drop=True)
    g = g.to_crs(4326)

    nama = {i: n for i, (n, _, _) in enumerate(KELAS_GENANG, start=1)}
    batas = {i: (lo, hi) for i, (_, lo, hi) in enumerate(KELAS_GENANG, start=1)}
    g["KELAS"]     = g.KELAS_N.map(nama).str.upper()
    g["D_MIN_CM"]  = g.KELAS_N.map(lambda i: round(batas[i][0]*100, 1))
    g["D_MAKS_CM"] = g.KELAS_N.map(lambda i: -1 if batas[i][1] > 1e8
                                   else round(batas[i][1]*100, 1))   # -1 = tanpa batas
    g["DAS"]       = str(nd)[:254]
    #  LUAS_BRT = luas poligon apa adanya (termasuk permukaan sungai).
    #  LUAS_KM2 = sesudah dikurangi alur sungai — angka inilah yang dipakai
    #  untuk pelaporan, dan nilainya sama dengan cara lama yang memotong
    #  bentuk (terverifikasi selisih 0,00% pada uji sintetis).
    g["LUAS_BRT"]  = (g.to_crs(EA).area / 1e6).round(5)
    g["F_KANAL"]   = g.KELAS_N.map(lambda i: round(1 - frak[i], 4))
    g["LUAS_KM2"]  = (g.LUAS_BRT * g.KELAS_N.map(lambda i: frak[i])).round(5)
    g["HARI"]      = int(inf["hari_maks"]); g["TANGGAL"] = str(inf["tgl_maks"])
    g["R24_MM"]    = round(float(inf["r24_mm"]), 1)
    g["RES"]       = str(inf["res"])
    cat(f"   {nd}: {len(g)} poligon | " +
        " ".join(f"{r.KELAS[:3]}={r.LUAS_KM2:.2f}km²"
                 + (f"(-{r.F_KANAL:.0%})" if r.F_KANAL > 0 else "")
                 for _, r in g.iterrows()))
    return g


print(f"vektorisasi genangan untuk {len(HASIL)} DAS…\n")
_bag = []
for nd in HASIL:
    try:
        gg = poligon_genangan(nd)
        if gg is not None and len(gg):
            _bag.append(gg)
    except Exception as e:
        print(f"   {nd}: 💥 {type(e).__name__}: {e}")

assert _bag, "tidak ada genangan terbentuk — periksa whout.tif dan D_MIN_TAMPIL"

GEN = gpd.GeoDataFrame(pd.concat(_bag, ignore_index=True), crs=4326)
GEN["PERIODE"] = PERIODE_TEKS[:254]
GEN["SUMBER"]  = SUMBER_TEKS[:254]
GEN["DIBUAT"]  = DIBUAT
GEN = GEN[["KELAS", "KELAS_N", "D_MIN_CM", "D_MAKS_CM", "DAS", "LUAS_KM2",
           "LUAS_BRT", "F_KANAL", "HARI", "TANGGAL", "R24_MM", "RES",
           "PERIODE", "SUMBER", "DIBUAT", "geometry"]]
assert all(len(c) <= 10 for c in GEN.columns if c != "geometry"), \
       [c for c in GEN.columns if len(c) > 10]

f_shp2 = f"{DIR_SHP}/genangan_{SLUG_PERIODE}.shp"
GEN.to_file(f_shp2, driver="ESRI Shapefile", encoding="utf-8")
GEN.to_file(f"{DIR_SHP}/peringatan_banjir_{SLUG_PERIODE}.gpkg",
            layer="genangan", driver="GPKG")

print(f"\n✅ KELUARAN 2: {f_shp2}")
print(f"   {len(GEN):,} poligon dari {GEN.DAS.nunique()} DAS")
print(GEN.groupby(["KELAS_N", "KELAS"]).agg(
      n=("DAS", "size"), luas_km2=("LUAS_KM2", "sum"),
      luas_brt=("LUAS_BRT", "sum")).round(3).to_string())
_br, _nt = GEN.LUAS_BRT.sum(), GEN.LUAS_KM2.sum()
print(f"\n   total genangan: {_nt:.2f} km² (bruto {_br:.2f} km², "
      f"alur sungai {_br - _nt:.2f} km² = {(1 - _nt/_br) if _br else 0:.1%})")
print("   bentuk poligon " + ("DIPOTONG" if KANAL_POTONG_BENTUK else "TIDAK dipotong")
      + " alur sungai   (saklar KANAL_POTONG_BENTUK di Sel 1)")

# ── kamus data + README, supaya rekan Anda tidak perlu bertanya ──────
kamus = pd.DataFrame([
 ("status_kecamatan","KEC_ID","teks","ID kecamatan (kolom FIDZ shapefile sumber)"),
 ("status_kecamatan","STATUS","teks","NORMAL / WASPADA / SIAGA / AWAS"),
 ("status_kecamatan","STATUS_N","bulat","0=NORMAL 1=WASPADA 2=SIAGA 3=AWAS — untuk simbologi"),
 ("status_kecamatan","DIMODEL","bulat","1 = kecamatan ini masuk pemodelan FastFlood; 0 = di luar wilayah pemicu, otomatis NORMAL"),
 ("status_kecamatan","DAS","teks","nama DAS yang menyentuh kecamatan ini"),
 ("status_kecamatan","HARI","bulat","hari ke-n dasarian yang dimodelkan"),
 ("status_kecamatan","R24_MM","desimal","hujan wilayah DAS hari terpilih, mm/24 jam"),
 ("status_kecamatan","SEL_MAX_MM","desimal","sel grid BMKG 0,025 derajat terbasah di dalam DAS, mm/24 jam"),
 ("status_kecamatan","INF_AKT","desimal","infiltrasi aktual FastFlood, mm/jam"),
 ("status_kecamatan","RES","teks","resolusi DEM yang dipakai (20m/40m/80m)"),
 ("status_kecamatan","D_P95_M","desimal","kedalaman persentil-95 di kecamatan, meter"),
 ("status_kecamatan","D_MAKS_M","desimal","kedalaman maksimum, meter"),
 ("status_kecamatan","GENANG_KM2","desimal",f"luas tergenang >{D_MIN_TAMPIL*100:.0f} cm, km²"),
 ("status_kecamatan","L_*","desimal","luas per kelas kedalaman, km²"),
 ("status_kecamatan","F_*","desimal","fraksi luas terpetakan per kelas kedalaman (dasar matriks status)"),
 ("status_kecamatan","PCT_GENANG","desimal","persen luas kecamatan yang tergenang"),
 ("genangan","KELAS","teks","DANGKAL 5–20 cm | SEDANG 20–50 cm | DALAM >50 cm"),
 ("genangan","D_MIN_CM","desimal","batas bawah kelas, cm"),
 ("genangan","D_MAKS_CM","desimal","batas atas kelas, cm (−1 = tanpa batas)"),
 ("genangan","LUAS_KM2","desimal","luas TERGENANG km², SUDAH dikurangi alur sungai — pakai kolom ini untuk pelaporan"),
 ("genangan","LUAS_BRT","desimal","luas poligon apa adanya km², masih memuat permukaan sungai"),
 ("genangan","F_KANAL","desimal","fraksi luas yang dibuang karena alur sungai (0 = tidak ada alur OSM)"),
], columns=["lapisan","kolom","tipe","keterangan"])
kamus.to_csv(f"{DIR_SHP}/kamus_data.csv", index=False)

#  RES_TETAP (Sel 1) mengubah makna baris resolusi di README, jadi
#  teksnya dirakit dulu di sini agar tidak menyesatkan pembaca.
_res_tetap = globals().get("RES_TETAP")
_teks_res = (f"DIPAKSA {_res_tetap} untuk semua DAS; yang terlalu besar\n"
             f"     tetap turun resolusi karena batas keras API"
             if _res_tetap else
             f"menurut luas bbox: <{BATAS_RES[0]:,.0f} km2 = 20 m | "
             f"{BATAS_RES[0]:,.0f}-{BATAS_RES[1]:,.0f} = 40 m | "
             f">{BATAS_RES[1]:,.0f} = 80 m")

open(f"{DIR_SHP}/README.txt","w").write(f"""PERINGATAN DINI POTENSI BANJIR PER KECAMATAN
{PERIODE_TEKS}
Dibuat {DIBUAT}

BERKAS
  status_kecamatan_{SLUG_PERIODE}.shp  status banjir seluruh kecamatan Indonesia
  genangan_{SLUG_PERIODE}.shp          poligon genangan per kelas kedalaman
  peringatan_banjir_{SLUG_PERIODE}.gpkg  kedua lapisan dalam satu GeoPackage
  kamus_data.csv                       penjelasan tiap kolom

SISTEM KOORDINAT
  EPSG:4326 (WGS 84 geografis). Proyeksikan sendiri di ArcGIS bila perlu.
  Jangan memakai whout.tif langsung: berkas itu EPSG:3857 dan domainnya
  melar ke batas ubin DEM, sehingga tampak bergeser bila CRS diabaikan.

METODOLOGI
  1. DAS dipilih dari PRAKIRAAN HARIAN BMKG (grid 0,025 derajat, 10 hari):
     kecamatan dengan hujan >= {AMBANG_HUJAN:g} mm/24 jam memicu, dan SETIAP
     DAS yang beririsan dengan kecamatan itu dijalankan. Hujan kecamatan
     diukur pada {'sel grid TERBASAH' if UKURAN_PICU=='sel_maks' else 'RATA-RATA berbobot luas'}
     di dalam kecamatan, pada hari terbasahnya.
  2. Dari 10 hari dipilih hari dengan sel grid BMKG TERBASAH di dalam DAS.
     Lantai {LANTAI_HUJAN:g} mm/24 jam.
  3. Hujan masuk FastFlood sebagai medan raster hari itu,
     intensitas = R24 / {BAGI_DUR:g} mm/jam, durasi {DUR_JAM:.0f} jam.
  4. DEM {DEM_MODEL}; resolusi {_teks_res}
     Tidak ada batas luas: DAS besar diturunkan resolusinya, tidak dibuang.
     Kolom RES mencatat resolusi yang BENAR-BENAR dipakai tiap DAS.
  5. Infiltrasi: d_inf FastFlood, mult_inf={MULT_INF}.
  6. Alur sungai OSM — BUANG_KANAL={BUANG_KANAL}, KANAL_POTONG_BENTUK={KANAL_POTONG_BENTUK}.
     Pada setelan anjuran kanal dibuang dari LUAS, bukan dari BENTUK. Poligon
     genangan sengaja dibiarkan menyambung melintasi sungai supaya
     terbaca sebagai satu hamparan banjir; yang dikurangi hanya
     angkanya. Pakai LUAS_KM2 untuk pelaporan, bukan LUAS_BRT, dan
     jangan menghitung ulang luas dari geometri - hasilnya LUAS_BRT.
     Yang dibuang baru ALUR sungai (garis OSM dibuffer 1,5 piksel);
     danau, waduk, dan badan sungai lebar BELUM dibuang.

STATUS = matriks kedalaman x cakupan luas kecamatan
            cakupan >=25%   10-25%     2-10%
  >50 cm      AWAS          AWAS       SIAGA
  20-50 cm    AWAS          SIAGA      WASPADA
  5-20 cm     SIAGA         WASPADA    WASPADA

CATATAN KETERBATASAN
  - Ambang kedalaman 20/50 cm adalah kesepakatan kerja, belum merujuk
    standar resmi BNPB/PU.
  - Belum divalidasi terhadap kejadian historis (DIBI/BNPB).
  - Kecamatan dengan DIMODEL=0 BUKAN berarti aman: wilayahnya berada di
    luar kabupaten peringatan PDCHT sehingga tidak dihitung.
""")

import shutil
f_zip = shutil.make_archive(f"{DIR_PRODUK}/peringatan_banjir_{SLUG_PERIODE}",
                            "zip", DIR_SHP)
print(f"\n📦 {f_zip} ({os.path.getsize(f_zip)/1e6:.1f} MB)")
print(f"   isi: {sorted(os.listdir(DIR_SHP))}")
