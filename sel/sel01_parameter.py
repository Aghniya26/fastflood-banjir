# ═══════════════════════════════════════════════════════════════════════
#  SEL 1 — PARAMETER    [10 Des 2026 · SATU pemicu · hujan BMKG rakitan]
#  Metodologi: pemicu TUNGGAL = prakiraan harian BMKG ≥ AMBANG_HUJAN
#              hari = sel terbasah di dalam DAS
#              hujan masukan = medan raster BMKG 0,025°
#              keluaran = 2 shapefile (status kecamatan + genangan)
#
#  BEDA DARI VERSI SEBELUMNYA (3 pemicu, ECMWF):
#    · masukan hujan ECMWF 0,25° → prakiraan BMKG 0,025° (10× lebih halus)
#    · gerbang PDCHT BMKG      → DIBUANG
#    · gerbang kerawanan BNPB  → DIBUANG
#    · gerbang hujan ekstrem   → satu-satunya yang tersisa
#    · satu berkas GRIB        → RAKITAN dari arsip terbitan harian BMKG
#    · label & tag cache       → tidak lagi di sini, diturunkan Sel 3
#
#  URUTAN BARIS PENTING: sebuah parameter tidak boleh memakai parameter
#  yang didefinisikan di bawahnya. Sel ini diakhiri penanda SEL1_OK yang
#  diperiksa Sel 2 dan Sel 7 — kalau Sel 1 berhenti di tengah, sel lain
#  menolak jalan alih-alih diam-diam memakai nilai lama.
# ═══════════════════════════════════════════════════════════════════════

#  [VM] Periode sasaran (TAHUN_BULAN + DASARIAN), AKAR, dan DIR_BMKG TIDAK
#  diketik di sini: diturunkan dari --periode dan .env oleh jalankan.py, lalu
#  disuntikkan lewat _PERIODE. Label & tag cache tetap lahir di Sel 3.
assert "_PERIODE" in globals(), "jalankan lewat jalankan.py, bukan langsung"

# ── lokasi berkas ─────────────────────────────────────────────────────
AKAR     = _PERIODE["AKAR"]          # [VM] data lokal VM, mis. /data/fastflood
SHP_KEC  = f"{AKAR}/shp/kecamatan_data/Salinan 00 BASE MASUKAN FASFLOOD.shp"
SHP_DAS  = f"{AKAR}/shp/KEMENHUT_Hasil Update Januari 2025/HASIL_AKHIR_UPDATEING_JANUARI.shp"

#  Arsip prakiraan harian BMKG, 10 hari per berkas NetCDF:
#     DFTP1D_R<YYYYMMDD>hhmmss_T<YYYYMMDD+10hari>hhmmss.nc
#  Berkas DILETAKKAN SENDIRI di DIR_BMKG (tidak ada unduhan otomatis).
#  Isi folder ini SEBANYAK-BANYAKNYA: Sel 3 memilih sendiri terbitan yang
#  dibutuhkan periode sasaran, dan arsip yang lengkap itulah yang membuat
#  dasarian 11 hari dan penyusunan ulang periode lampau mungkin.
#  Nama berkas hanya dipakai MENYARING kandidat; seluruh informasi waktu
#  diambil dari metadata di dalam berkas.
DIR_BMKG    = _PERIODE["DIR_BMKG"]   # [VM] arsip lokal (BMKG_ARSIP di .env)
BERKAS_BMKG = None       # [VM] Sel 3 memilih sendiri dari arsip; jangan dipaksa
                         # Atau isi satu path / daftar path untuk membatasi
                         # kandidat ke berkas tertentu saja.

OUTDIR     = f"{AKAR}/output"
DIR_CACHE  = f"{AKAR}/cache"
DIR_CKPT   = f"{AKAR}/cache/ckpt"
DIR_PRODUK = f"{OUTDIR}/produk"

# ── kotak Indonesia & panjang prakiraan ───────────────────────────────
#  Disetel PAS ke jangkauan grid BMKG (lon 93,000–141,975 | lat
#  −11,975–8,000). Seluruh daratan Indonesia masuk: titik terluar adalah
#  Pulau Rondo 6,08°N, Pulau Ndana 11,0°S, batas Papua 141,02°E.
#  Kotak ini HANYA dipakai Sel 3 untuk memotong berkas.
BARAT, TIMUR, UTARA, SELATAN = 93.0, 142.0, 8.0, -12.0
N_HARI = 10      # panjang jendela SATU berkas BMKG. BUKAN panjang periode
                 # sasaran: itu ditentukan dasarian dan bisa 8–11 hari.
                 # Sel 3 memakai N_HARI_NYATA hasil perakitan.

# ── PERIODE SASARAN & perakitan berkas ────────────────────────────────
#  TIDAK ADA LABEL DI SINI. SLUG_PERIODE, PERIODE_TEKS, dan TAG_PERIODE
#  diturunkan Sel 3 dari hari-hari yang benar-benar dirakit. Alasannya
#  bukan kenyamanan — tangan manusia sudah dua kali gagal di titik ini:
#    (a) label dasarian salah pada produk yang sudah dibagikan;
#    (b) TAG lupa diganti → Sel 7 memakai cache periode SEBELUMNYA dan
#        menghasilkan peta banjir lama dengan label baru, tanpa pesan.
#
#  Prakiraan BMKG terbit TIAP HARI, 10 hari ke depan, mulai R+1:
#      DFTP1D_R20261209…_T20261219… → hari 1 = 10 Des … hari 10 = 19 Des
#  Karena arsipnya disimpan, satu dasarian bisa dirakit dari terbitan mana
#  pun yang memuat hari-harinya. Itu yang membuat Dasarian III bulan 31
#  hari (21–31 = 11 HARI) tetap bisa ditutup, meski satu berkas cuma 10.
#
#  Pilih SATU cara menentukan sasaran:
#    · TAHUN_BULAN + DASARIAN   → dasarian penuh, panjangnya ikut bulan
#                                 (das III: 11 hari di bulan 31 hari,
#                                  8–9 hari di Februari)
#    · TGL_MULAI + TGL_SELESAI  → rentang bebas, mengalahkan yang di atas
#    · keduanya None            → ikuti berkas dengan R TERBARU apa adanya
TAHUN_BULAN = _PERIODE["TAHUN_BULAN"]  # [VM] dari --periode
DASARIAN    = _PERIODE["DASARIAN"]    # [VM] dari --periode
TGL_MULAI   = None                    # [VM] dari --periode
TGL_SELESAI = None                    # [VM] dari --periode

#  CARA_RAKIT — bagaimana hari sasaran diambil dari terbitan yang ada:
#    "tambal" (anjuran) → pakai SESEDIKIT MUNGKIN berkas, utamakan
#        terbitan paling AWAL yang menutupi paling banyak hari. Untuk
#        21–31 Des: 21–30 dari R=20, lalu tanggal 31 ditambal dari R=21.
#        Setara satu terbitan operasional di awal dasarian → bisa
#        dibandingkan antar-dasarian, dan TAG CACHE-nya stabil: menambah
#        berkas ke DIR_BMKG tidak mengubah rakitan maupun tag.
#    "segar" → tiap hari dari terbitan TERSEGAR (lead terkecil). Perkiraan
#        terbaik per hari, TAPI: (a) medannya tidak pernah bisa ada pada
#        saat peringatan diterbitkan, jadi ini rekonstruksi bukan
#        peringatan; (b) tagnya TIDAK stabil — satu berkas baru di folder
#        mengubah pilihan hari, mengubah tag, dan memaksa run ulang penuh.
#        Untuk menyusun ulang kejadian lampau, bukan untuk operasional.
CARA_RAKIT = "tambal"             # "tambal" | "segar"

#  False = berhenti kalau ada hari sasaran yang tidak ada di berkas mana
#  pun, dan sebutkan tanggalnya. Lebih baik berhenti daripada menerbitkan
#  dasarian yang bolong tanpa ada yang sadar.
IZINKAN_HARI_KURANG = False

#  Offset nama berkas → hari 1. R+1 sesuai konvensi BMKG saat ini. Sel 3
#  MEMVERIFIKASI ini dari time_bnds dan mengoreksi sendiri kalau berbeda,
#  jadi nilai di sini hanya mempercepat penyaringan nama berkas.
OFFSET_HARI = 1

#  Pemaksa label, untuk kasus luar biasa saja. Isi hanya kalau Anda sengaja
#  ingin label BERBEDA dari isi data; Sel 3 membandingkan dan berteriak.
SLUG_PERIODE_MANUAL = None        # mis. "20261221_20261231"
PERIODE_TEKS_MANUAL = None        # mis. "Dasarian III Desember 2026"

SIKLUS_JAM = 0   # ⚠️ tidak lagi bermakna (BMKG bukan siklus jam-an), tapi
                 # masih masuk tag cache Sel 7. Biarkan 0.

# ── FastFlood ─────────────────────────────────────────────────────────────────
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

# ── infiltrasi ────────────────────────────────────────────────────────────────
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

# ── GERBANG PEMICU TUNGGAL: hujan prakiraan BMKG ──────────────────────
#  Diukur pada SEL GRID TERBASAH di dalam kecamatan, pada hari terbasahnya
#  dalam periode sasaran — ukuran yang sama dengan cara DAS memilih
#  harinya. Berlaku untuk SELURUH kecamatan, tanpa syarat status apa pun.
AMBANG_HUJAN = 50.0               # mm/24 jam

#  ⚠️ ANGKANYA SAMA, ARTINYA TIDAK. Pada grid ECMWF 0,25° (±770 km²)
#  sebagian besar kecamatan LEBIH KECIL dari satu sel, jadi "sel terbasah"
#  praktis = rata-rata wilayah sel itu. Pada grid BMKG 0,025° (±7,7 km²)
#  satu kecamatan rata-rata memuat ±44 sel, jadi "sel terbasah" adalah
#  PUNCAK lokal — nilai yang jauh lebih tinggi dari rata-ratanya.
#  Akibatnya ambang 50 mm kini JAUH LEBIH SENSITIF daripada sebelumnya.
#  UKURAN_PICU menyediakan pembanding tanpa mengubah kode:
#     "sel_maks" → sel terbasah di dalam kecamatan   (pilihan Anda)
#     "wilayah"  → rata-rata berbobot luas kecamatan (setara arti lama)
#  Sel 5 selalu MENCETAK jumlah terpicu menurut KEDUANYA, jadi selisihnya
#  terlihat dalam satu kali jalan.
UKURAN_PICU = "sel_maks"          # "sel_maks" | "wilayah"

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
#  F_BOBOT = subpiksel per sisi sel grid untuk matriks bobot.
#  Pada grid 0,25° nilai 12 memberi subpiksel ±2,3 km. Pada grid BMKG
#  0,025° nilai 4 sudah memberi ±0,7 km — LEBIH HALUS dari sebelumnya —
#  dengan kerja rasterisasi ±9× lebih ringan. Jangan naikkan tanpa alasan:
#  biayanya kuadratik.
F_BOBOT      = 4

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
SUMBER_TEKS = ("Prakiraan harian BMKG 0,025° + FastFlood | pemicu: "
               f"hujan ≥ {AMBANG_HUJAN:g} mm/24 jam")

# ── pemeriksaan konsistensi ───────────────────────────────────────────
import os as _os2, glob as _glob2
_os2_ada = _os2.path.exists
assert CARA_RAKIT in ("tambal", "segar")
assert DASARIAN in (None, 1, 2, 3), "DASARIAN harus None, 1, 2, atau 3"
assert TAHUN_BULAN is None or (isinstance(TAHUN_BULAN, str)
       and len(TAHUN_BULAN) == 6 and TAHUN_BULAN.isdigit()
       and 1 <= int(TAHUN_BULAN[4:6]) <= 12), "TAHUN_BULAN harus 'YYYYMM'"
assert bool(TAHUN_BULAN) == bool(DASARIAN), \
       "TAHUN_BULAN dan DASARIAN harus diisi berdua atau dikosongkan berdua"
assert bool(TGL_MULAI) == bool(TGL_SELESAI), \
       "TGL_MULAI dan TGL_SELESAI harus diisi berdua atau dikosongkan berdua"
assert isinstance(OFFSET_HARI, int) and -2 <= OFFSET_HARI <= 2
assert RESAMPLE_HUJAN in ("bilinear", "nearest")
assert HARI_CARA in ("sel_maks", "wilayah")
assert UKURAN_PICU in ("sel_maks", "wilayah")
assert AMBANG_HUJAN > 0, "AMBANG_HUJAN adalah SATU-SATUNYA pemicu — tidak boleh ≤ 0"
assert 1 <= F_BOBOT <= 12, "F_BOBOT di luar 1–12; biayanya kuadratik"
assert 0.0 < FRAC_TUTUP_TERIMA <= 1.0
assert RES_TETAP is None or RES_TETAP in dict(TANGGA_RES), \
       f"RES_TETAP harus None atau salah satu dari {[r for r, _ in TANGGA_RES]}"
assert not (KANAL_POTONG_BENTUK and not BUANG_KANAL), \
       ("KANAL_POTONG_BENTUK=True butuh BUANG_KANAL=True — tidak masuk akal "
        "memotong bentuk memakai alur yang tidak sedang dibuang")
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

#  Berkas hujan WAJIB ada sebelum apa pun dijalankan — tanpa itu seluruh
#  sel berikutnya tidak ada gunanya. Berkas MANA yang dipakai ditentukan
#  Sel 3 menurut periode sasaran; di sini cuma dipastikan ada isinya.
if BERKAS_BMKG:
    _bl = [BERKAS_BMKG] if isinstance(BERKAS_BMKG, str) else list(BERKAS_BMKG)
    _hil = [p for p in _bl if not _os2_ada(p)]
    assert not _hil, f"BERKAS_BMKG tidak ditemukan: {_hil}"
    _n_nc = len(_bl)
else:
    assert _os2.path.isdir(DIR_BMKG), \
           (f"DIR_BMKG bukan folder: {DIR_BMKG}\n  buat foldernya dan "
            f"letakkan berkas DFTP1D_R*_T*.nc dari BMKG di sana")
    _nc = sorted(_glob2.glob(f"{DIR_BMKG}/DFTP1D_R*_T*.nc"))
    assert _nc, (f"tidak ada berkas DFTP1D_R*_T*.nc di {DIR_BMKG}\n"
                 f"  isi folder: {sorted(_os2.listdir(DIR_BMKG))[:10]}")
    _n_nc = len(_nc)

print(f"hujan     : BMKG — {_n_nc} berkas kandidat"
      + ("" if not BERKAS_BMKG else "  (DIPAKSA lewat BERKAS_BMKG)"))
print("sasaran   : " + (f"{TAHUN_BULAN} dasarian {DASARIAN}" if DASARIAN else
      (f"{TGL_MULAI} … {TGL_SELESAI}" if TGL_MULAI else
       "mengikuti berkas R terbaru"))
      + f" | rakit '{CARA_RAKIT}'"
      + ("" if not IZINKAN_HARI_KURANG else " | hari kurang DIIZINKAN"))
print(f"periode   : label & tag diturunkan Sel 3 dari rakitan"
      + ("" if not (SLUG_PERIODE_MANUAL or PERIODE_TEKS_MANUAL)
         else f"   [ADA PEMAKSA: {SLUG_PERIODE_MANUAL} / {PERIODE_TEKS_MANUAL}]"))
print(f"pemicu    : TUNGGAL — hujan ≥ {AMBANG_HUJAN:g} mm/24j di kecamatan "
      f"mana pun ({UKURAN_PICU})")
print(f"            PDCHT & kerawanan BNPB sudah DIBUANG dari metodologi")
print(f"hari      : {HARI_CARA} | lantai {LANTAI_HUJAN:g} mm/24j | F_BOBOT {F_BOBOT}")
print(f"hujan→API : R24/{BAGI_DUR:g} mm/jam × {DUR_JAM:g} jam "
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
