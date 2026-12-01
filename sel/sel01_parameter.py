# ═══════════════════════════════════════════════════════════════════════
#  SEL 1 — PARAMETER        [12 Nov 2026 · 3 pemicu · saklar kanal & resolusi]
#  Metodologi: pemicu PDCHT BMKG + kerawanan BNPB + hujan ekstrem
#              hari = sel terbasah di dalam DAS
#              hujan masukan = medan raster ECMWF
#              keluaran = 2 shapefile (status kecamatan + genangan)
#
#  URUTAN BARIS PENTING: sebuah parameter tidak boleh memakai parameter
#  yang didefinisikan di bawahnya. Sel ini diakhiri penanda SEL1_OK yang
#  diperiksa Sel 2 dan Sel 7 — kalau Sel 1 berhenti di tengah, sel lain
#  menolak jalan alih-alih diam-diam memakai nilai lama.
# ═══════════════════════════════════════════════════════════════════════

#  [VM] Enam nilai per-dasarian (TANGGAL, PERIODE_TEKS, SLUG_PERIODE,
#  TAG_PDCHT, GDB_PDCHT, LAYER_PDCHT) TIDAK lagi diketik di sini. Semuanya
#  diturunkan dari satu masukan --periode oleh banjir/periode.py dan
#  disuntikkan lewat _PERIODE oleh jalankan.py. Parameter lain tetap di sini.
assert "_PERIODE" in globals(), "jalankan lewat jalankan.py, bukan langsung"

# ── lokasi berkas ─────────────────────────────────────────────────────
AKAR     = _PERIODE["AKAR"]          # [VM] mount rclone, mis. /home/bhlkit/drive
DIR_GRIB = f"{AKAR}/ecmwf"
SHP_KEC  = f"{AKAR}/shp/kecamatan_data/Salinan 00 BASE MASUKAN FASFLOOD.shp"
SHP_DAS  = f"{AKAR}/shp/KEMENHUT_Hasil Update Januari 2025/HASIL_AKHIR_UPDATEING_JANUARI.shp"

#  PENTING — jangan samakan keduanya:
#  · GDB_PDCHT / LAYER_PDCHT dinamai menurut dasarian PENERBITAN
#    (202610_das2 = terbit dasarian II Oktober)
#  · TAG_PDCHT dinamai menurut dasarian yang DIPRAKIRAKAN (202610_dasIII),
#    dan itulah yang masuk ke tag cache supaya hasil antar-dasarian
#    tidak saling menimpa.
GDB_PDCHT   = _PERIODE["GDB_PDCHT"]      # [VM] otomatis dari --periode
LAYER_PDCHT = _PERIODE["LAYER_PDCHT"]    # None = ambil layer pertama
TAG_PDCHT   = _PERIODE["TAG_PDCHT"]      # [VM] otomatis dari --periode

OUTDIR     = f"{AKAR}/output"
DIR_CACHE  = f"{AKAR}/cache"
DIR_CKPT   = f"{AKAR}/cache/ckpt"
DIR_PRODUK = f"{OUTDIR}/produk"

# ── kotak Indonesia & panjang prakiraan ───────────────────────────────
BARAT, TIMUR, UTARA, SELATAN = 93.0, 142.5, 8.5, -12.0
N_HARI = 10                       # satu dasarian

# ── sumber hujan ECMWF ────────────────────────────────────────────────
SUMBER_ECMWF = "google"           # "google" | "aws" | "ecmwf"
MODEL_ECMWF  = "ifs"
SIKLUS_JAM   = 0                  # WAJIB 0 atau 12 (06/18 hanya 90 jam)
TANGGAL      = _PERIODE["TANGGAL"]       # siklus 00Z tgl d menutupi hari d … d+9
PERIODE_TEKS = _PERIODE["PERIODE_TEKS"]  # [VM] otomatis dari --periode
SLUG_PERIODE = _PERIODE["SLUG_PERIODE"]  # [VM] otomatis dari --periode

# ── FastFlood ─────────────────────────────────────────────────────────
import os as _os                         # [VM] kunci dari ~/fastflood/.env
API_KEY = _os.environ.get("FASTFLOOD_API_KEY", "")
assert API_KEY, "API_KEY kosong — isi FASTFLOOD_API_KEY di ~/fastflood/.env"

API_BASE = "https://webapp-prod-fastflood.azurewebsites.net"
HEADER   = {"accept": "application/json",        # header yang TERBUKTI jalan
            "api-key": API_KEY,
            "Cache-Control": "max-age=86400",
            "Content-Type": "application/json"}
TIMEOUT  = 3600

# ── konversi hujan ────────────────────────────────────────────────────
#  intensitas (mm/jam) = R24 / BAGI_DUR, dikirim selama DUR_JAM jam.
#  Total air = (DUR_JAM / BAGI_DUR) × R24. Dengan 3/3 maupun 6/6 totalnya
#  SAMA = R24; yang berubah KONSENTRASINYA. Durasi lebih pendek memberi
#  infiltrasi lebih sedikit waktu, jadi limpasannya lebih besar.
METODE   = "r24bagi6"             # label historis, biarkan demi nama folder
BAGI_DUR = 3.0                    # intensitas = R24 / 3
DUR_JAM  = 3.0                    # durasi yang dikirim ke API
PAKAI_RASTER   = True             # medan hujan hari terpilih sebagai GeoTIFF
RESAMPLE_HUJAN = "bilinear"       # "bilinear" | "nearest"

# ── infiltrasi ────────────────────────────────────────────────────────
PAKAI_DINF = True                 # d_inf: FastFlood ambil peta infiltrasinya
MULT_INF   = 0.05                 # pengali kapasitas (hasil kalibrasi)
INF_SKALAR = None                 # alternatif inf tetap (m/jam); None = mati
PAKAI_ATLAS_INF = False           # cadangan, belum aktif

# ── DEM: tangga resolusi ──────────────────────────────────────────────
#  FastFlood mengunci grid ke zoom Web Mercator; 20m=z13, 40m=z12, 80m=z11.
#  Tidak ada batas luas DAS: DAS besar diturunkan resolusinya, bukan dibuang.
DEM_MODEL  = "cop30"
TANGGA_RES = [("20m", 19.109), ("40m", 38.219), ("80m", 76.437)]
BATAS_RES  = (35000.0, 75000.0)   # km²: <35rb→20m | 35–75rb→40m | >75rb→80m

#  RES_TETAP — satu resolusi untuk SEMUA DAS.
#  Dipakai saat peta genangan dilihat zoom-out: tiap resolusi menempel ke
#  kisi Web Mercator yang berbeda (20m=z13, 40m=z12, 80m=z11), sehingga
#  tepi poligon dua DAS bertetangga bisa tampak saling bergeser puluhan
#  meter padahal georeferensinya benar.
#
#    None    → tangga menurut luas bbox (perilaku lama)
#    "20m"   → seragam hanya sampai bbox 21.909 km²; DAS lebih besar
#              TETAP turun ke 40/80 m (batas keras API, bukan pilihan kita)
#    "40m"   → seragam sampai bbox 87.642 km²; hanya DAS raksasa yang turun
#    "80m"   → seragam untuk SELURUH Indonesia (batas 350.557 km² tidak
#              pernah tercapai), sekaligus paling cepat dijalankan
#
#  Caranya memang mengubah BATAS_RES, bukan menambah cabang di Sel 2/Sel 7:
#  pilih_resolusi() sudah memakai BATAS_RES, jadi menggeser ambangnya ke
#  luar jangkauan membuat satu anak tangga selalu terpilih. Pagu MAKS_MSEL
#  dan MAKS_PX_SISI tetap berlaku — itu yang menjaga request tidak ditolak
#  HTTP 400.
#
#  PERHATIAN BIAYA: mengubah resolusi mengubah isi request, jadi SELURUH
#  cache FastFlood meleset dan semua DAS dijalankan ulang.
RES_TETAP = "80m"                  # None | "20m" | "40m" | "80m"
if RES_TETAP is not None:
    BATAS_RES = {"20m": (1e12, 1e12),
                 "40m": (0.0,  1e12),
                 "80m": (0.0,  0.0)}[RES_TETAP]

MAKS_MSEL  = 60.0                 # pagu JUMLAH SEL (menurut luas bbox)
MAKS_PX_SISI = 9500               # pagu PANJANG SISI. FastFlood menolak
                                  # domain >10000×10000 px dengan HTTP 400;
                                  # DAS memanjang lolos pagu luas tapi
                                  # melanggar pagu sisi (INDRAGIRI
                                  # 10252×3884 pada 40 m). Sel 7 menurunkan
                                  # resolusi sebelum request dikirim.
LUAS_MAKS = LUAS_BBOX_MAKS = None # None = tanpa batas atas
PREDICTOR_HUJAN = 3               # 3 = floating-point predictor: raster
                                  # 39–49× lebih kecil, LOSSLESS. Set 1 bila
                                  # FastFlood menolak rasternya.
FRAC_TUTUP_TERIMA = 0.50   # cakupan minimum yang MASIH diterima, dengan
                           # catatan di atribut F_TERMODEL. Di bawah ini
                           # DAS ditolak. Layanan DEM FastFlood memotong
                           # lintang (selatan = 2 × utara) untuk wilayah
                           # dekat khatulistiwa; menolak DAS yang 93%
                           # tercakup lebih merugikan daripada memakainya.

# ── gerbang pemicu: PDCHT BMKG ────────────────────────────────────────
PD_INDEX  = "KATEGORI_INDEX"      # 1=Tidak ada peringatan, 2=Waspada, 3=Siaga
PD_KAT    = "KATEGORI"
PD_KAB    = "KABUPATEN"
PD_PROV   = "PROVINSI"
AMBANG_KATEGORI = 2               # ≥2 → ikut dijalankan
IRISAN_MIN_KM2  = 1.0             # saringan anti-serpihan, bukan hidrologis
FRAC_WARN_MIN   = 0.01

# ── gerbang pemicu 2: kerawanan banjir BNPB ───────────────────────────
#  Alasan ditambahkan: ada kecamatan yang TIDAK masuk peringatan PDCHT
#  tapi aktualnya banjir. Kerawanan BNPB menangkap kerentanan FISIK
#  (dataran rendah, kapasitas drainase) yang tidak terlihat dari hujan.
#
#  Sumber status: kolom S_BNPB berisi "Aman" / "Rentan" / "Sangat Rentan".
#  · Kalau kolom itu SUDAH ada di dalam SHP_KEC → biarkan SHP_BNPB = None,
#    Sel 4 membacanya langsung tanpa join (paling aman, tanpa risiko salah
#    pasang).
#  · Kalau terpisah → isi SHP_BNPB; Sel 4 mencari kunci join sendiri
#    (OBJECTID → FIDZ → join spasial lewat titik wakil kecamatan).
SHP_BNPB   = f"{AKAR}/bnpb/KEJADIAN_BNPB.shp"          # mis. f"{AKAR}/shp/bnpb/rawan_banjir_kec.shp"
BNPB_KOL   = "S_BNPB"    # kolom status di sumbernya
BNPB_KUNCI = None        # kolom join; None = deteksi otomatis

STATUS_BNPB = ("AMAN", "RENTAN", "SANGAT RENTAN")
URUT_BNPB   = {"AMAN": 0, "RENTAN": 1, "SANGAT RENTAN": 2}

#  Ambang hujan 24 jam (mm) yang membuat sebuah KECAMATAN jadi pemicu.
#  Diukur pada SEL GRID TERBASAH di dalam kecamatan itu, pada hari
#  terbasahnya dalam dasarian — ukuran yang sama dengan pemilihan hari DAS.
#  None = status itu tidak pernah memicu lewat jalur BNPB.
AMBANG_BNPB        = {"SANGAT RENTAN": 10.0, "RENTAN": 20.0, "AMAN": None}

# ── gerbang pemicu 3: hujan ekstrem, lepas dari status apa pun ────────
#  Berlaku untuk SELURUH kecamatan Indonesia, termasuk yang berstatus
#  Aman dan yang tidak terdaftar di shapefile BNPB.
AMBANG_HUJAN_PAKSA = 50.0

PAKAI_PEMICU_BNPB  = True
PAKAI_PEMICU_HUJAN = True
#  Kecamatan pemicu menarik SEMUA DAS yang beririsan dengannya, tanpa
#  pagu luas irisan: lebih baik menjalankan DAS berlebih daripada
#  kehilangan kecamatan yang terbelah di perbatasan DAS.
IRISAN_MIN_KEC_KM2 = 0.0

# ── pemilihan hari & lantai hujan ─────────────────────────────────────
HARI_CARA    = "sel_maks"         # hari dengan SEL TERBASAH di dalam DAS
LANTAI_HUJAN = 4.0                # mm/24j, diukur pada sel terbasah DAS.
                                  # Turun dari 20 → 4 setelah atlas
                                  # infiltrasi menunjukkan kapasitas
                                  # terendah 0,55 mm/jam.
F_BOBOT      = 12                 # subpiksel per sel grid untuk matriks bobot

# ── bentuk DAS & bbox ─────────────────────────────────────────────────
GABUNG_NOMOR    = True            # "BULU HADIK 2..9" → "BULU HADIK"
PECAH_MULTIPART = True            # pecah hasil dissolve jadi bagian terpisah
LUAS_MIN_DAS    = 1.0             # km²; cuma buang serpihan topologi
RASIO_BBOX_MIN  = 0.0             # 0 = tidak menyaring bentuk memanjang
BUFFER_DEG      = 0.02            # ← HARUS sebelum BUFFER_COBA
BBOX_SPAN_MIN   = 0.10            # bentang bbox minimum per sisi, derajat.
                                  # DAS kecil perlu ruang; tanpa ini layanan
                                  # DEM mengirim strip yang memotong poligon.
BUFFER_COBA     = [BUFFER_DEG, 0.10]   # buffer yang dicoba berurutan bila
                                       # domain tidak menutupi DAS
MAKS_DAS        = None            # None = semua yang lolos
DAS_TARGET      = []              # isi nama DAS untuk memaksa daftar tertentu

# ── eksekusi & multithread ────────────────────────────────────────────
N_UTAS       = 4                  # utas paralel untuk request API
JEDA_LUNCUR  = 2.0                # detik minimum antar peluncuran request
MAKS_GAGAL_BERUNTUN, JEDA_GAGAL = 6, 15
CKPT_HASIL   = True               # simpan hasil per DAS ke Drive
ULANG_GAGAL  = False              # True = abaikan checkpoint, jalankan ulang
DETIK_TETAP, DETIK_PER_MSEL, JEDA_API, DETIK_RASTER = 20.0, 14.0, 18.0, 45.0

# ── klasifikasi status ────────────────────────────────────────────────
URUT_STATUS = {"NORMAL": 0, "WASPADA": 1, "SIAGA": 2, "AWAS": 3}
WARNA = {"AWAS": "#e02020", "SIAGA": "#f5a623",
         "WASPADA": "#f8e71c", "NORMAL": "#7ed321"}
WARNA_KOSONG = "#d8d8d8"

#  AMBANG_STATUS["dangkal"]=0.00 hanyalah LABEL kelas, TIDAK PERNAH dipakai
#  sebagai pembanding. Lantai "basah" yang sebenarnya adalah D_MIN_TAMPIL.
AMBANG_STATUS = {"dangkal": 0.00, "sedang": 0.20, "dalam": 0.50}   # meter
CAKUPAN = [("besar", 0.25), ("sedang", 0.10), ("kecil", 0.02)]     # fraksi kec.
MATRIKS_STATUS = {
    "dalam":   {"besar": "AWAS",  "sedang": "AWAS",    "kecil": "SIAGA"},
    "sedang":  {"besar": "AWAS",  "sedang": "SIAGA",   "kecil": "WASPADA"},
    "dangkal": {"besar": "SIAGA", "sedang": "WASPADA", "kecil": "WASPADA"},
}

#  Kelas genangan DITURUNKAN dari ambang status supaya tidak bisa
#  menyimpang. Batas bawah WAJIB D_MIN_TAMPIL: kalau 0, setiap sel dengan
#  air 0,1 mm ikut terhitung dan seluruh DAS tampak tergenang dangkal
#  (pernah terjadi: 99,41% vs seharusnya 0,68%).
D_MIN_TAMPIL = 0.05              # m
KELAS_GENANG = [("dangkal", D_MIN_TAMPIL,           AMBANG_STATUS["sedang"]),
                ("sedang",  AMBANG_STATUS["sedang"], AMBANG_STATUS["dalam"]),
                ("dalam",   AMBANG_STATUS["dalam"],  1e9)]
SIEVE_SEL     = 4                # buang bercak < 4 sel (±1.460 m² di 20 m).
                                 # Turun dari 8 karena pada 8 sel, sieve
                                 # menghapus ±22% luas kelas sedang & dalam.
SIMPL_M       = 10.0             # sederhanakan garis, meter
PECAH_GENANG  = False            # False = multipart per (DAS, kelas)

# ── aturan pelaporan kecamatan ────────────────────────────────────────
FRAC_DAS        = 0.05           # ≥5% luas kecamatan ada di dalam DAS
FRAC_DAS_DI_KEC = 0.10           # ATAU ≥10% luas DAS ada di kecamatan itu
FRAC_MIN        = 0.02
D_MAKS_SAH = 10.0                # kedalaman di atas ini dianggap artefak
BUF_KANAL  = 1.5                 # lebar buffer alur sungai, dalam PIKSEL

# ── perlakuan alur sungai OSM ────────────────────────────────────────
#  Dua keputusan yang berbeda, dan sengaja dipisah:
#
#  BUANG_KANAL         air di alur sungai bukan genangan, jadi dibuang
#                      dari LUAS dan dari STATISTIK status kecamatan.
#  KANAL_POTONG_BENTUK alur sungai ikut MEMOTONG poligon genangan.
#
#  Kombinasi yang berlaku:
#    True  + False  → poligon menyambung melintasi sungai (tampak wajar
#                     sebagai satu hamparan banjir), LUAS_KM2 tetap
#                     dikurangi, besarnya tercatat di kolom F_KANAL.
#                     ← anjuran
#    True  + True   → perilaku lama: poligon terbelah sungai. Luas sudah
#                     otomatis benar karena bentuknya memang terpotong,
#                     jadi F_KANAL = 0 dan LUAS_KM2 = LUAS_BRT.
#    False + False  → alur sungai diabaikan sepenuhnya; luas genangan
#                     MEMUAT permukaan sungai. Untuk pembanding saja,
#                     jangan dipakai melapor.
BUANG_KANAL         = True
KANAL_POTONG_BENTUK = False

# ── nama kolom shapefile (CADANGAN — Sel 4 mendeteksi & menimpa) ──────
KEC_ID_SRC, KEC_NAMA, KEC_KAB, KEC_PROV = "OBJECTID", "WADMKC", "WADMKK", "WADMPR"
DAS_NAMA  = "NAMA_DAS"
EA        = "EPSG:6933"          # CRS luas-sama untuk SEMUA hitungan luas
SUMBER_TEKS = ("ECMWF IFS + FastFlood | pemicu: PDCHT BMKG, "
               "kerawanan banjir BNPB, hujan ekstrem")

# ── pemeriksaan konsistensi ───────────────────────────────────────────
import os as _os2
_os2_ada = _os2.path.exists
assert SIKLUS_JAM in (0, 12), "ECMWF open-data: 06/18Z hanya sampai 90 jam"
assert TANGGAL is None or (isinstance(TANGGAL, str) and len(TANGGAL) == 8)
assert RESAMPLE_HUJAN in ("bilinear", "nearest")
assert HARI_CARA in ("sel_maks", "wilayah")
assert AMBANG_KATEGORI in (2, 3)
assert 0.0 < FRAC_TUTUP_TERIMA <= 1.0
assert RES_TETAP is None or RES_TETAP in dict(TANGGA_RES), \
       f"RES_TETAP harus None atau salah satu dari {[r for r, _ in TANGGA_RES]}"
assert not (KANAL_POTONG_BENTUK and not BUANG_KANAL), \
       ("KANAL_POTONG_BENTUK=True butuh BUANG_KANAL=True — tidak masuk akal "
        "memotong bentuk memakai alur yang tidak sedang dibuang")
assert set(AMBANG_BNPB) == set(STATUS_BNPB), \
       f"AMBANG_BNPB harus memuat tepat {STATUS_BNPB}"
assert AMBANG_BNPB["AMAN"] is None, "status Aman tidak boleh memicu lewat jalur BNPB"
assert all(v is None or v > 0 for v in AMBANG_BNPB.values())
assert AMBANG_BNPB["SANGAT RENTAN"] <= AMBANG_BNPB["RENTAN"] <= AMBANG_HUJAN_PAKSA, \
       "ambang harus makin longgar untuk status makin rawan"
assert set(URUT_BNPB) == set(STATUS_BNPB)
assert SHP_BNPB is None or _os2_ada(SHP_BNPB), f"SHP_BNPB tidak ditemukan: {SHP_BNPB}"
assert PREDICTOR_HUJAN in (1, 2, 3)
assert BUFFER_COBA[0] == BUFFER_DEG, "BUFFER_COBA tidak sinkron dengan BUFFER_DEG"
assert 1000 <= MAKS_PX_SISI <= 10000
_st = {s for d in MATRIKS_STATUS.values() for s in d.values()} | {"NORMAL"}
assert not (_st - set(URUT_STATUS)) and set(WARNA) >= _st
assert abs(KELAS_GENANG[0][1] - D_MIN_TAMPIL) < 1e-9, \
       "batas BAWAH kelas genangan harus = D_MIN_TAMPIL, bukan 0"
assert abs(KELAS_GENANG[1][1] - AMBANG_STATUS["sedang"]) < 1e-9
assert abs(KELAS_GENANG[2][1] - AMBANG_STATUS["dalam"])  < 1e-9
for _i in range(len(KELAS_GENANG) - 1):
    assert abs(KELAS_GENANG[_i][2] - KELAS_GENANG[_i+1][1]) < 1e-9, \
           "kelas genangan harus bersambung tanpa celah/tumpang tindih"
assert _os2.path.exists(GDB_PDCHT), f"GDB PDCHT tidak ditemukan: {GDB_PDCHT}"

print(f"periode   : {PERIODE_TEKS}")
print(f"siklus    : {TANGGAL} {SIKLUS_JAM:02d}Z ({N_HARI} hari) via {SUMBER_ECMWF}")
print(f"PDCHT     : {_os2.path.basename(GDB_PDCHT)} → tag '{TAG_PDCHT}'")
print(f"pemicu    : {PD_INDEX} ≥ {AMBANG_KATEGORI} "
      f"(irisan ≥ {IRISAN_MIN_KM2:g} km² ATAU ≥ {FRAC_WARN_MIN:.0%} luas DAS)")
print(f"pemicu 2  : BNPB Sangat Rentan ≥ {AMBANG_BNPB['SANGAT RENTAN']:g} mm | "
      f"Rentan ≥ {AMBANG_BNPB['RENTAN']:g} mm"
      + ("" if PAKAI_PEMICU_BNPB else "   [NONAKTIF]"))
print(f"pemicu 3  : hujan ≥ {AMBANG_HUJAN_PAKSA:g} mm di kecamatan mana pun"
      + ("" if PAKAI_PEMICU_HUJAN else "   [NONAKTIF]"))
print(f"sumber BNPB: " + ("kolom '" + BNPB_KOL + "' di dalam SHP_KEC"
      if SHP_BNPB is None else _os2.path.basename(SHP_BNPB)))
print(f"hari      : {HARI_CARA} | lantai {LANTAI_HUJAN:g} mm/24j")
print(f"hujan     : R24/{BAGI_DUR:g} mm/jam × {DUR_JAM:g} jam "
      f"= {DUR_JAM/BAGI_DUR:.2f} × R24 mm | raster {RESAMPLE_HUJAN} "
      f"predictor {PREDICTOR_HUJAN}")
print(f"DEM       : {DEM_MODEL} | " + (
      f"TETAP {RES_TETAP} untuk semua DAS" if RES_TETAP else
      f"<{BATAS_RES[0]:,.0f}→20m | {BATAS_RES[0]:,.0f}–{BATAS_RES[1]:,.0f}→40m | >→80m")
      + f" | pagu {MAKS_MSEL:.0f} Msel & {MAKS_PX_SISI:,} px/sisi")
if RES_TETAP:
    _px = dict(TANGGA_RES)[RES_TETAP]
    print(f"            tetap TURUN resolusi bila bbox > {MAKS_MSEL*_px**2:,.0f} km² "
          f"atau sisi > {MAKS_PX_SISI*_px/1000:,.0f} km — periksa sebaran "
          f"resolusi di Sel 4 & Sel 5")
print(f"infiltrasi: d_inf={PAKAI_DINF} mult_inf={MULT_INF}")
print("kelas gnng: " + " | ".join(
    f"{n} {a*100:.0f}–{'∞' if b > 1e8 else f'{b*100:.0f}'} cm"
    for n, a, b in KELAS_GENANG) + f" | sieve {SIEVE_SEL} sel")
print("kanal     : "
      + ("dibuang dari luas" if BUANG_KANAL else "DIABAIKAN — luas memuat sungai")
      + (" + memotong bentuk poligon" if KANAL_POTONG_BENTUK
         else (" , bentuk poligon utuh" if BUANG_KANAL else "")))
print(f"utas      : {N_UTAS} | jeda luncur {JEDA_LUNCUR:g} s")

SEL1_OK = True      # penanda: Sel 1 selesai sampai habis
