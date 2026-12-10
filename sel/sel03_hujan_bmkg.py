# ═══════════════════════════════════════════════════════════════════════
#  SEL 3 — Rakit hujan prakiraan BMKG → tp24 (hari, lat, lon) mm/24 jam
#          dari SATU ATAU BEBERAPA berkas, + label periode & tag cache
#                                            [10 Des 2026 · BMKG · rakitan]
#  BEDA POKOK DARI VERSI ECMWF — jangan dicampur:
#    ECMWF : tp KUMULATIF dalam METER → ×1000 lalu np.diff antar-langkah
#    BMKG  : tp SUDAH akumulasi 24 jam dalam MILIMETER per langkah
#            (units='mm', cell_methods='time: sum')
#            → TIDAK ADA np.diff, TIDAK ADA ×1000
#  Kalau np.diff tetap dipakai, hari 1 benar dan hari 2–10 jadi sampah
#  tanpa satu pun pesan galat. Sel ini memasang penjaga untuk itu.
#
#  KENAPA BISA LEBIH DARI SATU BERKAS
#  Prakiraan BMKG terbit tiap hari dan memuat 10 hari, mulai R+1:
#      DFTP1D_R20261130…_T20261210… →  hari 1 = 1 Des … hari 10 = 10 Des
#  Dasarian III bulan 31 hari panjangnya 11 HARI (21–31), jadi MUSTAHIL
#  ditutup satu berkas. Sel ini merakitnya: 21–30 dari terbitan R=20,
#  lalu tanggal 31 ditambal dari terbitan R=21. Februari sebaliknya
#  (21–28 = 8 hari) cukup satu berkas dan kelebihannya dipotong.
#
#  Lintang di berkas MENURUN (8,0 → −11,975) → WAJIB sortby menaik, sama
#  seperti GRIB ECMWF. Sel 6 membalik lagi ([::-1]) saat menulis raster.
#
#  SEL INI PEMILIK TUNGGAL label periode: SLUG_PERIODE, PERIODE_TEKS,
#  TAG_PERIODE, TAG_PDCHT, TGL_HARI, ASAL_HARI, dan DIR_SHP lahir di sini.
# ═══════════════════════════════════════════════════════════════════════
assert globals().get("SEL1_OK"), "Sel 1 gagal di tengah — jalankan ulang Sel 1"

_POLA_BMKG = re.compile(r"DFTP1D_R(\d{8})\d{6}_T(\d{8})\d{6}")

# ── A. PERIODE SASARAN: daftar hari yang harus ada ────────────────────
_AWAL_DAS = {1: 1, 2: 11, 3: 21}

def _rentang_dasarian(thbl, das):
    """(hari pertama, hari terakhir) satu dasarian. Dasarian III ikut
    panjang bulannya: 11 hari di bulan 31 hari, 8–9 hari di Februari."""
    b  = pd.Timestamp(f"{thbl[:4]}-{thbl[4:6]}-01")
    d0 = _AWAL_DAS[int(das)]
    d1 = {1: 10, 2: 20, 3: b.days_in_month}[int(das)]
    return b + pd.Timedelta(days=d0 - 1), b + pd.Timedelta(days=d1 - 1)

if TGL_MULAI and TGL_SELESAI:
    _s0, _s1 = pd.Timestamp(TGL_MULAI), pd.Timestamp(TGL_SELESAI)
    _asal_sasaran = "TGL_MULAI/TGL_SELESAI"
elif TAHUN_BULAN and DASARIAN:
    _s0, _s1 = _rentang_dasarian(str(TAHUN_BULAN), DASARIAN)
    _asal_sasaran = f"TAHUN_BULAN={TAHUN_BULAN} DASARIAN={DASARIAN}"
else:
    _s0 = _s1 = None
    _asal_sasaran = "mengikuti berkas (tanpa periode sasaran)"
print(f"sasaran : {_asal_sasaran}")
if _s0 is not None:
    assert _s1 >= _s0, "TGL_SELESAI lebih awal dari TGL_MULAI"
    SASARAN = pd.date_range(_s0, _s1, freq="D")
    assert len(SASARAN) <= 31, f"sasaran {len(SASARAN)} hari — terlalu panjang"
    print(f"          {_s0.date()} … {_s1.date()}  ({len(SASARAN)} hari)")

# ── B. INDEKS berkas tersedia (dari NAMA, bukan isi) ──────────────────
def _indeks(paths, offset):
    """{path: (R, hari_awal, n_hari)} dari nama berkas."""
    out = {}
    for p in sorted(paths):
        m = _POLA_BMKG.search(os.path.basename(p))
        if not m:
            print(f"⚠️  lewati '{os.path.basename(p)}': nama tidak sesuai pola")
            continue
        R, T = pd.Timestamp(m.group(1)), pd.Timestamp(m.group(2))
        n = int((T - R).days)
        if n <= 0:
            print(f"⚠️  lewati '{os.path.basename(p)}': T tidak setelah R")
            continue
        out[p] = (R, R + pd.Timedelta(days=offset), n)
    return out

if BERKAS_BMKG:
    _kand = [BERKAS_BMKG] if isinstance(BERKAS_BMKG, str) else list(BERKAS_BMKG)
    for _p in _kand:
        assert os.path.exists(_p), f"BERKAS_BMKG tidak ditemukan: {_p}"
    print(f"berkas  : DIPAKSA {[os.path.basename(p) for p in _kand]}")
else:
    assert os.path.isdir(DIR_BMKG), \
           (f"DIR_BMKG bukan folder: {DIR_BMKG}\n  buat foldernya dan "
            f"letakkan berkas DFTP1D_R*_T*.nc dari BMKG di sana")
    _kand = glob.glob(f"{DIR_BMKG}/DFTP1D_R*_T*.nc")
    assert _kand, (f"tidak ada berkas DFTP1D_R*_T*.nc di {DIR_BMKG}\n"
                   f"  isi folder: {sorted(os.listdir(DIR_BMKG))[:10]}")

_IDX = _indeks(_kand, OFFSET_HARI)
assert _IDX, f"tidak ada nama berkas yang terbaca dari {len(_kand)} kandidat"
print(f"          {len(_IDX)} berkas | R "
      f"{min(v[0] for v in _IDX.values()).date()} … "
      f"{max(v[0] for v in _IDX.values()).date()}")

# ── C. BACA & VERIFIKASI tanggal hari dari isi berkas ─────────────────
#  KONVENSI BMKG — ini yang pernah saya salah baca, dan salahnya tidak
#  terlihat karena menggeser SELURUH dasarian satu hari secara rapi:
#    satu langkah = akumulasi 24 jam yang DINAMAI menurut UJUNG jendelanya.
#    Contoh berkas nyata DFTP1D_R20261130…_T20261210…:
#       time          = 1 Des … 10 Des      ← NAMA harinya
#       time_bnds[0]  = [30 Nov 00Z, 1 Des 00Z]
#    Jadi hari diambil dari koordinat `time`, BUKAN dari batas BAWAH
#    time_bnds. Memakai batas bawah membuat hari 1 terbaca 30 November.
#
#  Nama berkas adalah pemeriksa silang yang berdiri sendiri: hari pertama
#  harus = R + OFFSET_HARI dan hari terakhir harus = T. Kalau `time` tidak
#  memenuhinya tapi batas ATAS time_bnds memenuhi, yang dipakai batas atas
#  dan selisihnya diteriakkan. Kalau tidak ada yang cocok, ketiga sumber
#  dicetak supaya Anda bisa memutuskan, bukan ditebak diam-diam.
def _hari_berkas(ds, R=None, T=None, n=None):
    """(hari, sumber) label tanggal tiap langkah akumulasi 24 jam."""
    t  = pd.DatetimeIndex(np.asarray(ds["time"].values)).normalize()
    hi = lo = None
    if "time_bnds" in ds.variables:
        b  = np.asarray(ds["time_bnds"].values)
        lo = pd.DatetimeIndex(b[:, 0]); hi = pd.DatetimeIndex(b[:, 1])
        _dj = (hi - lo).total_seconds() / 3600.0
        assert np.allclose(_dj, 24.0, atol=1.0), \
               (f"jendela akumulasi bukan 24 jam: {sorted(set(_dj.round(1)))} "
                f"jam. Sel ini menganggap satu langkah = satu hari.")
    def _cocok(h):
        return (R is None or (h[0] == R + pd.Timedelta(days=OFFSET_HARI)
                              and h[-1] == T))
    if _cocok(t):
        return t, "time"
    if hi is not None and _cocok(hi.normalize()):
        print(f"⚠️  koordinat `time` tidak cocok nama berkas, tapi batas ATAS "
              f"time_bnds cocok → batas atas yang dipakai. time[0]="
              f"{t[0].date()} vs bnds_atas[0]={hi.normalize()[0].date()}")
        return hi.normalize(), "time_bnds batas atas"
    print(f"🚨 TANGGAL HARI TIDAK BISA DIPASTIKAN untuk "
          f"{os.path.basename(getattr(ds, 'encoding', {}).get('source', '?'))}")
    print(f"   nama berkas  : R={None if R is None else R.date()} "
          f"T={None if T is None else T.date()} → harap hari "
          f"{None if R is None else (R + pd.Timedelta(days=OFFSET_HARI)).date()}"
          f" … {None if T is None else T.date()}")
    print(f"   time         : {t[0].date()} … {t[-1].date()}")
    if hi is not None:
        print(f"   bnds bawah   : {lo.normalize()[0].date()} … "
              f"{lo.normalize()[-1].date()}")
        print(f"   bnds atas    : {hi.normalize()[0].date()} … "
              f"{hi.normalize()[-1].date()}")
    print(f"   → `time` yang dipakai. PERIKSA periode produk sebelum "
          f"dibagikan, dan sesuaikan OFFSET_HARI di Sel 1 kalau perlu.")
    return t, "time (TIDAK terverifikasi)"

_p_uji = max(_IDX, key=lambda p: _IDX[p][0])
_R_uji, _, _n_uji = _IDX[_p_uji]
with xr.open_dataset(_p_uji, decode_timedelta=False) as _d:
    _hr, _sj = _hari_berkas(_d, _R_uji,
                            _R_uji + pd.Timedelta(days=_n_uji), _n_uji)
    _ofs = int((_hr[0] - _R_uji).days)
print(f"hari    : hari 1 = R + {_ofs} hari, dari {_sj} pada "
      f"{os.path.basename(_p_uji)} ({_hr[0].date()} … {_hr[-1].date()})")
if _ofs != OFFSET_HARI:
    print(f"🚨 OFFSET_HARI={OFFSET_HARI} di Sel 1 TIDAK cocok isi berkas "
          f"({_ofs}). Indeks dibangun ulang dengan {_ofs}. Perbaiki "
          f"OFFSET_HARI di Sel 1 — kalau konvensi BMKG berubah, SELURUH "
          f"pemetaan tanggal bergeser dan produk salah periode.")
    _IDX = _indeks(_kand, _ofs)

#  tanggal → daftar (berkas, lead)
_PUNYA = {}
for _p, (_R, _h0, _n) in _IDX.items():
    for _k in range(_n):
        _PUNYA.setdefault(_h0 + pd.Timedelta(days=_k), []).append(
            (_p, int((_h0 + pd.Timedelta(days=_k) - _R).days)))

# ── D. PILIH berkas per hari ──────────────────────────────────────────────
if _s0 is None:                      # tanpa sasaran → ikuti berkas R terbaru
    _p0 = max(_IDX, key=lambda p: _IDX[p][0])
    SASARAN = pd.date_range(_IDX[_p0][1], periods=_IDX[_p0][2], freq="D")
    print(f"\ntanpa sasaran → berkas R terbaru {os.path.basename(_p0)}: "
          f"{SASARAN[0].date()} … {SASARAN[-1].date()}")

_kurang = [d for d in SASARAN if d not in _PUNYA]
if _kurang:
    _msg = (f"{len(_kurang)} hari sasaran tidak ada di berkas mana pun: "
            f"{[str(d.date()) for d in _kurang]}\n"
            f"  hari tersedia: {min(_PUNYA).date()} … {max(_PUNYA).date()}\n"
            f"  untuk tanggal X, unggah terbitan R antara X−{_ofs+9} dan X−{_ofs}")
    assert IZINKAN_HARI_KURANG, _msg + "\n  atau set IZINKAN_HARI_KURANG=True"
    print(f"⚠️  {_msg}\n  → DILANJUTKAN tanpa hari itu (IZINKAN_HARI_KURANG=True)")
    SASARAN = pd.DatetimeIndex([d for d in SASARAN if d in _PUNYA])
    assert len(SASARAN), "tidak ada satu pun hari sasaran yang tersedia"

if CARA_RAKIT == "segar":
    #  Tiap hari dari terbitan TERSEGAR (lead terkecil): perkiraan terbaik,
    #  tapi satu medan jadi gabungan banyak terbitan.
    _PETA = {d: min(_PUNYA[d], key=lambda t: (t[1], -_IDX[t[0]][0].value))
             for d in SASARAN}
else:
    #  "tambal" (anjuran): tutup sasaran dengan SESEDIKIT MUNGKIN berkas,
    #  utamakan terbitan paling AWAL yang menutupi paling banyak hari.
    #  Setara satu terbitan operasional di awal dasarian, hari sisa
    #  ditambal terbitan berikutnya.
    _PETA, _sisa = {}, list(SASARAN)
    while _sisa:
        _skor = {}
        for _d in _sisa:
            for _p, _ld in _PUNYA[_d]:
                _skor.setdefault(_p, []).append((_d, _ld))
        _pil = max(_skor, key=lambda p: (len(_skor[p]), -_IDX[p][0].value))
        for _d, _ld in _skor[_pil]:
            _PETA[_d] = (_pil, _ld)
        _sisa = [d for d in _sisa if d not in _PETA]

_urut = sorted({p for p, _ in _PETA.values()}, key=lambda p: _IDX[p][0])
ASAL_HARI = pd.DataFrame([
    {"hari": i + 1, "tanggal": d.strftime("%Y-%m-%d"),
     "R": _IDX[_PETA[d][0]][0].strftime("%Y-%m-%d"), "lead": _PETA[d][1],
     "berkas": os.path.basename(_PETA[d][0])}
    for i, d in enumerate(SASARAN)])
print(f"\nrakitan ({CARA_RAKIT}): {len(SASARAN)} hari dari {len(_urut)} berkas")
print(ASAL_HARI.to_string(index=False))
if len(_urut) > 1:
    print(f"  CATATAN: medan hujan ini GABUNGAN {len(_urut)} terbitan, bukan "
          f"satu prakiraan tunggal. Lead berbeda berarti keterampilan "
          f"berbeda; kolom 'lead' mencatatnya per hari.")

# ── E. RAKIT tp24 ───────────────────────────────────────────────────────
_lapis, _ref = {}, None
for _p in _urut:
    with xr.open_dataset(_p, decode_timedelta=False) as _ds:
        _nm   = os.path.basename(_p)
        _abai = {"time_bnds", "crs", "time_bounds", "lat_bnds", "lon_bnds"}
        _cal  = [c for c in _ds.data_vars if c not in _abai
                 and {"latitude", "longitude"} <= set(_ds[c].dims)]
        assert _cal, f"{_nm}: tidak ada peubah (lat,lon); {list(_ds.data_vars)}"
        VAR_HUJAN = "tp" if "tp" in _cal else _cal[0]
        _da = _ds[VAR_HUJAN]
        _hw = _hari_berkas(_ds, _IDX[_p][0],
                           _IDX[_p][0] + pd.Timedelta(days=_IDX[_p][2]),
                           _IDX[_p][2])[0]

        _la = np.asarray(_ds["latitude"].values, float)
        _lo = np.asarray(_ds["longitude"].values, float)
        if _ref is None:
            print(f"\njangkauan: lon {_lo.min():.3f}–{_lo.max():.3f} | lat "
                  f"{_la.min():.3f}–{_la.max():.3f} | "
                  f"d={abs(np.median(np.diff(_lo))):.4f}° | {VAR_HUJAN} "
                  f"units={_da.attrs.get('units','?')!r} "
                  f"cell_methods={_da.attrs.get('cell_methods','?')!r}")
            #  Selisih ≤ TOL_TEPI° diabaikan: itu penjajaran tepi kisi dan
            #  tidak memuat daratan (titik terluar: Rondo 6,08°N, Ndana
            #  11,0°S, batas Papua 141,02°E). Di atasnya ada yang HILANG.
            TOL_TEPI = 0.5
            for _n2, _mn, _mx, _b0, _b1 in (
                    ("bujur", _lo.min(), _lo.max(), BARAT, TIMUR),
                    ("lintang", _la.min(), _la.max(), SELATAN, UTARA)):
                _ku = max(_mn - _b0, 0.0) + max(_b1 - _mx, 0.0)
                if _ku > TOL_TEPI:
                    print(f"🚨 {_n2} diminta {_b0:g}…{_b1:g} tapi berkas hanya "
                          f"{_mn:.3f}…{_mx:.3f} — {_ku:.2f}° HILANG. Kecamatan "
                          f"di luar jangkauan dianggap tidak hujan dan tidak "
                          f"pernah terpicu.")
                elif _ku > 1e-9:
                    print(f"   {_n2} dipotong ke jangkauan berkas ({_ku:.3f}° "
                          f"— penjajaran tepi kisi, tanpa daratan)")

        _da = _da.sortby("latitude")                      # WAJIB menaik
        _da = _da.sel(
            latitude=slice(max(SELATAN, _la.min()), min(UTARA, _la.max())),
            longitude=slice(max(BARAT, _lo.min()), min(TIMUR, _lo.max())))
        assert _da.sizes["latitude"] > 1 and _da.sizes["longitude"] > 1, \
               f"{_nm}: potongan kosong — periksa BARAT/TIMUR/UTARA/SELATAN"
        _LA = np.asarray(_da.latitude.values, float)
        _LO = np.asarray(_da.longitude.values, float)
        if _ref is None:
            _ref = (_LA, _LO)
        else:
            assert (_LA.shape == _ref[0].shape and _LO.shape == _ref[1].shape
                    and np.allclose(_LA, _ref[0]) and np.allclose(_LO, _ref[1])), \
                   (f"{_nm}: grid BERBEDA dari berkas pertama "
                    f"({_LO.size}×{_LA.size} vs {_ref[1].size}×{_ref[0].size}) "
                    f"— berkas dengan grid berbeda tidak bisa dirakit menjadi "
                    f"satu medan. Pakai CARA_RAKIT yang hanya butuh 1 berkas, "
                    f"atau sediakan terbitan dengan grid sama.")

        #  satuan — diperiksa PER BERKAS, bukan sekali saja
        _u = str(_da.attrs.get("units", "")).strip().lower()
        if _u in ("mm", "kg m-2", "kg/m2", "kg m**-2", "kg m^-2"):
            _sk = 1.0
        elif _u == "m":
            _sk = 1000.0
            print(f"⚠️  {_nm}: satuan 'm' → dikali 1000 menjadi mm")
        else:
            _sk = 1.0
            print(f"⚠️  {_nm}: satuan {_u!r} tidak dikenali — DIANGGAP mm")

        _pos = {pd.Timestamp(h): i for i, h in enumerate(_hw)}
        _amb = [d for d in SASARAN if _PETA[d][0] == _p]
        _iv  = [_pos[d] for d in _amb]
        _vv  = np.asarray(_da.isel({_da.dims[0]: _iv}).values, "float32")
        if _sk != 1.0:
            _vv = _vv * np.float32(_sk)
        _vv = np.clip(np.nan_to_num(_vv, nan=0.0, posinf=0.0, neginf=0.0),
                      0.0, None)

        #  PENJAGA kumulatif, per berkas: medan harian naik-turun, medan
        #  kumulatif hampir selalu naik. Hanya berlaku bila berkas ini
        #  menyumbang ≥3 langkah BERURUTAN.
        if len(_iv) > 2 and _iv == list(range(_iv[0], _iv[0] + len(_iv))):
            _nk = float((np.diff(_vv[:, ::17, ::23], axis=0) >= -1e-4).mean())
            print(f"   penjaga {_nm}: {_nk:.1%} langkah tidak menurun "
                  f"(harian ±50%, kumulatif ≈100%)")
            assert _nk < 0.95, (
                f"{_nm}: {_nk:.1%} nilai tidak pernah menurun antar-langkah — "
                f"berkas ini tampak KUMULATIF, bukan akumulasi 24 jam per "
                f"langkah. Selisihkan dulu dengan np.diff seperti versi ECMWF.")
        for _d, _lay in zip(_amb, _vv):
            _lapis[_d] = _lay

TP24         = np.stack([_lapis[d] for d in SASARAN]).astype("float32")
LATV, LONV   = _ref
DLON         = float(np.median(np.diff(LONV)))
DLAT         = float(np.median(np.diff(LATV)))
N_HARI_NYATA = TP24.shape[0]
TGL_HARI     = list(SASARAN)                 # hari ke-i (1-basis) → tanggal
TGL_AWAL     = pd.Timestamp(SASARAN[0])
TGL_AKHIR    = pd.Timestamp(SASARAN[-1])
TGL_SIKLUS   = TGL_AWAL.strftime("%Y%m%d")   # dipakai tag cache Sel 7
assert DLON > 0 and DLAT > 0, "grid harus menaik di kedua sumbu"
assert len(SASARAN) == 1 or (np.diff(SASARAN.values)
       .astype("timedelta64[D]").astype(int) == 1).all(), \
       "hari sasaran harus berurutan tanpa celah"
assert TP24.max() < 2000.0, (f"hujan maksimum {TP24.max():,.0f} mm/24j tidak "
                             f"masuk akal — periksa satuan & akumulasi")

tp24 = xr.DataArray(TP24, dims=("hari", "latitude", "longitude"),
                    coords={"hari": np.arange(1, N_HARI_NYATA + 1),
                            "latitude": LATV, "longitude": LONV}, name="tp24")

print(f"\ntp24 : {TP24.shape} | lon {LONV[0]:.3f}–{LONV[-1]:.3f} "
      f"| lat {LATV[0]:.3f}–{LATV[-1]:.3f} | d {DLON:.4f}°")
print(f"nilai: 0 – {TP24.max():.1f} mm | rata2 {TP24.mean():.1f} mm/hari")
print(f"hari : {_tgl_id(TGL_AWAL)} … {_tgl_id(TGL_AKHIR)} ({N_HARI_NYATA} hari)")
print("maks harian:", [f"{TP24[i].max():.0f}" for i in range(N_HARI_NYATA)])
assert TP24.max() > 0, "semua nilai 0 — periksa slice lintang/bujur"

# ── F. TURUNKAN label periode & tag cache dari RAKITAN ────────────────
#  Sel 1 sengaja tidak memuat label apa pun. Semuanya lahir di sini, dari
#  hari-hari yang BENAR-BENAR dirakit, sehingga label produk dan tag cache
#  mustahil menyimpang dari medan hujan yang dipakai.
_ROMAWI = {1: "I", 11: "II", 21: "III"}

def _label_periode(a, b):
    """(teks, catatan) label dasarian dari rentang hari yang dirakit."""
    r = _ROMAWI.get(a.day)
    if r is None:
        return (f"{_tgl_id(a)} – {_tgl_id(b)}",
                f"hari 1 jatuh tanggal {a.day}, bukan 1/11/21 — rentang ini "
                f"TIDAK sejajar dengan batas dasarian mana pun")
    _habis = {1: 10, 11: 20, 21: a.days_in_month}[a.day]
    _teks  = (f"Dasarian {r} {BULAN_ID[a.month-1]} {a.year} "
              f"({a.day}–{b.day} {BULAN_ID[b.month-1]} {b.year})")
    if b.month == a.month and b.day == _habis:
        return _teks, None
    return (_teks, f"Dasarian {r} {BULAN_ID[a.month-1]} seharusnya "
                   f"{a.day}–{_habis} ({_habis - a.day + 1} hari), tapi yang "
                   f"dirakit {N_HARI_NYATA} hari dan berakhir {b.day} "
                   f"{BULAN_ID[b.month-1]} — ADA HARI YANG TIDAK TERMODELKAN")

_slug_otomatis = f"{TGL_AWAL:%Y%m%d}_{TGL_AKHIR:%Y%m%d}"
_teks_otomatis, _catatan = _label_periode(TGL_AWAL, TGL_AKHIR)

SLUG_PERIODE = SLUG_PERIODE_MANUAL or _slug_otomatis
PERIODE_TEKS = PERIODE_TEKS_MANUAL or _teks_otomatis
#  Tag cache memuat SIDIK JARI RAKITAN: dua rakitan periode sama yang
#  memakai terbitan berbeda (atau CARA_RAKIT berbeda) adalah medan hujan
#  BERBEDA, jadi tidak boleh berbagi cache FastFlood.
_SIDIK = hashlib.md5("|".join(
    f"{r.tanggal}:{r.berkas}" for r in ASAL_HARI.itertuples()).encode()
).hexdigest()[:6]
TAG_PERIODE = f"bmkg{TGL_AWAL:%y%m%d}_{N_HARI_NYATA}h_{_SIDIK}"
TAG_PDCHT   = TAG_PERIODE   # ⚠️ nama lama, masih dipakai tag cache Sel 7

print(f"\nperiode : {PERIODE_TEKS}")
print(f"slug    : {SLUG_PERIODE}  |  tag cache: {TAG_PERIODE}")
assert "bmkg" in TAG_PERIODE.lower()
if _catatan:
    print(f"⚠️  {_catatan}")
if SLUG_PERIODE_MANUAL and SLUG_PERIODE_MANUAL != _slug_otomatis:
    print(f"🚨 SLUG_PERIODE_MANUAL ({SLUG_PERIODE_MANUAL}) BERBEDA dari "
          f"rentang rakitan ({_slug_otomatis}). Nilai Anda yang dipakai, jadi "
          f"produk akan berlabel periode yang bukan periode datanya.")
if PERIODE_TEKS_MANUAL and PERIODE_TEKS_MANUAL != _teks_otomatis:
    print(f"⚠️  PERIODE_TEKS_MANUAL dipakai; dari data: '{_teks_otomatis}'")

#  Folder keluaran per periode baru bisa dibuat SEKARANG, karena namanya
#  baru diketahui di sel ini (Sel 2 tidak lagi membuatnya).
DIR_SHP = f"{DIR_PRODUK}/shp_{SLUG_PERIODE}"
os.makedirs(DIR_SHP, exist_ok=True)
ASAL_HARI.to_csv(f"{DIR_SHP}/asal_hari_{SLUG_PERIODE}.csv", index=False)
print(f"asal hari → asal_hari_{SLUG_PERIODE}.csv")

_lewat = (pd.Timestamp.today().normalize() - TGL_AWAL).days
if _lewat > 0:
    print(f"ℹ️  hari 1 rakitan ini {_lewat} hari lalu — hari "
          f"1–{min(_lewat, N_HARI_NYATA)} sudah terlewat. Benar untuk "
          f"menyusun ulang periode lampau, bukan prakiraan operasional.")
