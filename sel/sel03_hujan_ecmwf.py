# ═══════════════════════════════════════════════════════════════════════
#  SEL 3 — Unduh & muat hujan ECMWF → tp24 (hari, lat, lon) mm/24 jam
#
#  tp ECMWF KUMULATIF dalam METER sejak awal prakiraan → ×1000 lalu
#  diselisihkan antar-langkah. Lintang GRIB menurun → WAJIB di-sortby naik.
#  Konvensi hari: siklus 00Z tanggal d, langkah 24 jam mencakup d 00Z→d+1
#  00Z dan DILABELI hari d. Jadi siklus d menutupi hari d … d+9.
# ═══════════════════════════════════════════════════════════════════════
from ecmwf.opendata import Client

LANGKAH = [24 * n for n in range(1, N_HARI + 1)]
klien   = Client(source=SUMBER_ECMWF, model=MODEL_ECMWF,
                 maximum_retries=20, retry_after=30)
terbaru = klien.latest(stream="oper", type="fc", param="tp", time=SIKLUS_JAM)

TGL_SIKLUS = TANGGAL or terbaru.strftime("%Y%m%d")
arsip      = TANGGAL is not None and TGL_SIKLUS != terbaru.strftime("%Y%m%d")
DIR_TUJUAN = f"{DIR_GRIB}/arsip" if arsip else DIR_GRIB
f_grib     = f"{DIR_TUJUAN}/{TGL_SIKLUS}{SIKLUS_JAM:02d}0000-harian-oper-fc.grib2"

print(f"siklus  : {TGL_SIKLUS} {SIKLUS_JAM:02d}Z  ({'arsip' if arsip else 'operasional'})")
print(f"terbaru : {terbaru}")

_lewat = (pd.Timestamp.today().normalize() - pd.Timestamp(TGL_SIKLUS)).days
if _lewat > 0:
    print(f"ℹ️  siklus ini {_lewat} hari lalu — hari 1–{min(_lewat, N_HARI)} "
          f"sudah terlewat. Benar untuk mencocokkan dasarian PDCHT, tapi "
          f"bukan prakiraan operasional.")

if os.path.exists(f_grib) and os.path.getsize(f_grib) > 1e5:
    print(f"sudah ada ({os.path.getsize(f_grib)/1e6:.1f} MB)")
else:
    t0 = time.time()
    klien.retrieve(date=TGL_SIKLUS, time=SIKLUS_JAM, stream="oper", type="fc",
                   param="tp", step=LANGKAH, target=f_grib)
    assert os.path.exists(f_grib) and os.path.getsize(f_grib) > 1e5, \
           f"berkas tidak tertulis: {f_grib}"
    print(f"✅ {os.path.getsize(f_grib)/1e6:.1f} MB, {time.time()-t0:.0f} s")


def _muat_tp24():
    ds = xr.open_dataset(f_grib, engine="cfgrib", backend_kwargs={"indexpath": ""})
    tp = ds["tp"]
    if "step" not in tp.dims:
        tp = tp.expand_dims("step")
    tp = tp.sortby("latitude")                                  # WAJIB menaik
    tp = tp.sel(latitude=slice(SELATAN, UTARA),
                longitude=slice(BARAT, TIMUR))
    v = np.asarray(tp.values, "float64") * 1000.0               # m → mm
    h = np.empty_like(v); h[0] = v[0]; h[1:] = np.diff(v, axis=0)
    h = np.clip(h, 0.0, None)                                   # galat numerik
    return xr.DataArray(h.astype("float32"),
                        dims=("hari", "latitude", "longitude"),
                        coords={"hari": np.arange(1, h.shape[0] + 1),
                                "latitude":  tp.latitude.values,
                                "longitude": tp.longitude.values},
                        name="tp24")

tp24 = ckpt(f"tp24_{TGL_SIKLUS}_{SIKLUS_JAM:02d}", _muat_tp24)

# Salinan numpy biasa: xarray bisa lazy dan tidak dijamin aman-utas.
TP24 = np.asarray(tp24.values, "float32")
LONV = np.asarray(tp24.longitude.values, float)
LATV = np.asarray(tp24.latitude.values, float)
DLON = float(np.median(np.diff(LONV)))
DLAT = float(np.median(np.diff(LATV)))
N_HARI_NYATA = TP24.shape[0]

TGL_AWAL  = pd.Timestamp(TGL_SIKLUS)
TGL_AKHIR = TGL_AWAL + pd.Timedelta(days=N_HARI_NYATA - 1)

print(f"\ntp24 : {TP24.shape} | lon {LONV[0]:.2f}–{LONV[-1]:.2f} "
      f"| lat {LATV[0]:.2f}–{LATV[-1]:.2f} | d {DLON:.3f}°")
print(f"nilai: 0 – {TP24.max():.1f} mm")
print(f"hari : {_tgl_id(TGL_AWAL)} … {_tgl_id(TGL_AKHIR)}")
print("maks harian:", [f"{TP24[i].max():.0f}" for i in range(N_HARI_NYATA)])
assert TP24.max() > 0, "semua nilai 0 — periksa slice lintang/bujur"
