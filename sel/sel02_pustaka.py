# ═══════════════════════════════════════════════════════════════════════
#  SEL 2 — Pustaka, Drive, dan utilitas dasar              [16 Okt 2026]
# ═══════════════════════════════════════════════════════════════════════
# [VM] `!pip install` dihapus — pustaka dipasang sekali lewat requirements.txt

import os, re, io, json, glob, time, base64, random, pickle, threading, hashlib
import numpy as np, pandas as pd, geopandas as gpd, xarray as xr
import requests, rasterio, fiona
import matplotlib.pyplot as plt, matplotlib.colors as mcolors
from datetime import datetime
from scipy import sparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from rasterio.features import rasterize, shapes, sieve
from rasterio.transform import from_origin
from rasterio.warp import reproject, Resampling, transform_bounds
from shapely.geometry import shape as _shape, box as _box
from shapely.ops import unary_union

assert globals().get("SEL1_OK"), "Sel 1 gagal di tengah — jalankan ulang Sel 1"

# [VM] drive.mount() dihapus — Drive sudah di-mount rclone oleh mulai_run.sh,
#      dan jalankan.py menolak jalan bila AKAR bukan titik mount.

DIR_SHP = f"{DIR_PRODUK}/shp_{SLUG_PERIODE}"
for d in (OUTDIR, DIR_CACHE, DIR_CKPT, DIR_PRODUK, DIR_SHP,
          DIR_GRIB, f"{DIR_GRIB}/arsip"):
    os.makedirs(d, exist_ok=True)

DIBUAT = datetime.now().strftime("%Y-%m-%d %H:%M")
SLUG   = lambda s: re.sub(r"[^0-9A-Za-z]+", "_", str(s)).strip("_").upper()
BULAN_ID = ["Januari","Februari","Maret","April","Mei","Juni","Juli",
            "Agustus","September","Oktober","November","Desember"]
_tgl_id = lambda t: f"{t.day} {BULAN_ID[t.month-1]} {t.year}"


def ckpt(nama, bangun, paksa=False):
    """Bangun objek sekali, simpan ke Drive, pakai ulang setelah runtime mati.
    Kalau Anda mengganti shapefile sumber, ganti juga NAMA-nya (atau
    paksa=True) — kalau tidak Anda memakai versi lama tanpa sadar."""
    f_nc, f_gpkg, f_pkl = (f"{DIR_CKPT}/{nama}.nc", f"{DIR_CKPT}/{nama}.gpkg",
                           f"{DIR_CKPT}/{nama}.pkl")
    if not paksa:
        if os.path.exists(f_nc):
            print(f"  ckpt {nama}: dari Drive")
            return xr.open_dataarray(f_nc).load()
        if os.path.exists(f_gpkg):
            print(f"  ckpt {nama}: dari Drive"); return gpd.read_file(f_gpkg)
        if os.path.exists(f_pkl):
            print(f"  ckpt {nama}: dari Drive")
            return pickle.load(open(f_pkl, "rb"))
    print(f"  ckpt {nama}: membangun…")
    o = bangun()
    if   isinstance(o, xr.DataArray):     o.to_netcdf(f_nc)
    elif isinstance(o, gpd.GeoDataFrame): o.to_file(f_gpkg, driver="GPKG")
    else:                                 pickle.dump(o, open(f_pkl, "wb"))
    return o


def bbox_aman(x0, y0, x1, y1, buf=None, eps=0.02, span_min=None):
    """Bbox dengan buffer, aman terhadap TIGA kegagalan yang pernah terjadi.

    (a) Bentang minimum: DAS 1–20 km² mendapat domain strip yang memotong
        poligonnya (KUALA BAKAU kehilangan 24%). Bbox diperlebar simetris.
    (b) Jangan menyeberang garis derajat utuh hanya gara-gara buffer —
        layanan DEM gagal menjahit antar-ubin 1° (BAYANG #1: DEM 439×2 px).
    (c) Penahan (b) TIDAK BOLEH menarik tepi MASUK ke dalam extent asli.
        Versi lama melakukan itu dan menghasilkan domain setinggi 0,01° —
        persis nilai eps×0,5, muncul sebagai 58 piksel pada resolusi 20 m
        di 48 DAS Sumatera. Paling buruk sekarang: buffer nol di sisi itu,
        tapi DAS tetap utuh.

    Pembulatan 4 desimal selalu ke ARAH LUAR supaya tidak menggerus tepi.
    """
    buf      = BUFFER_DEG    if buf      is None else buf
    span_min = BBOX_SPAN_MIN if span_min is None else span_min
    if span_min > 0:
        if (x1 - x0) < span_min:
            c = (x0 + x1) / 2; x0, x1 = c - span_min/2, c + span_min/2
        if (y1 - y0) < span_min:
            c = (y0 + y1) / 2; y0, y1 = c - span_min/2, c + span_min/2

    def tahan(v, arah):
        w = v + arah * buf
        batas = np.ceil(v) if arah > 0 else np.floor(v)
        if (arah > 0 and v < batas <= w) or (arah < 0 and w <= batas < v):
            t = batas - arah * eps * 0.5
            return float(max(t, v)) if arah > 0 else float(min(t, v))
        return float(w)

    luar = lambda v, arah: (np.ceil(v*1e4)/1e4) if arah > 0 else (np.floor(v*1e4)/1e4)
    return [float(luar(tahan(x0, -1), -1)), float(luar(tahan(y0, -1), -1)),
            float(luar(tahan(x1,  1),  1)), float(luar(tahan(y1,  1),  1))]


def pilih_resolusi(bbox_km2):
    """Tangga resolusi menurut LUAS bbox, diturunkan bila sel melampaui pagu.
    Pagu PANJANG SISI ditangani terpisah oleh res_untuk_bbox() di Sel 7."""
    i = 0 if bbox_km2 < BATAS_RES[0] else (1 if bbox_km2 < BATAS_RES[1] else 2)
    while i < len(TANGGA_RES) - 1 and \
          bbox_km2 * 1e6 / TANGGA_RES[i][1] ** 2 / 1e6 > MAKS_MSEL:
        i += 1
    return TANGGA_RES[i]

def msel_das(bbox_km2):
    _, px = pilih_resolusi(bbox_km2)
    return bbox_km2 * 1e6 / px ** 2 / 1e6

def detik_das(bbox_km2):
    """Dugaan waktu satu DAS. Kalibrasi: 20 s tetap + 14 s per juta sel.
    Mode raster butuh DUA panggilan API (cetakan DEM + run) plus unggahan."""
    d = DETIK_TETAP + DETIK_PER_MSEL * msel_das(bbox_km2) + JEDA_API
    return d * 2 + DETIK_RASTER if PAKAI_RASTER else d


class Pencatat:
    """Penampung log satu DAS. Di dalam utas kita TIDAK boleh print langsung —
    keluaran empat utas akan teracak. Dicetak utuh oleh utas utama."""
    def __init__(self):    self.baris = []
    def __call__(self, s): self.baris.append(str(s))
    def teks(self):        return "\n".join(self.baris)


# ── HTTP aman-utas & pembatas laju ────────────────────────────────────
_lokal = threading.local()

def sesi():
    """requests.Session PER UTAS — Session tidak aman dibagi antar-utas."""
    if not hasattr(_lokal, "api"):
        s = requests.Session(); s.headers.update(HEADER); _lokal.api = s
    return _lokal.api

def sesi_unduh():
    """Sesi TANPA header api-key — untuk mengunduh hasil dari Azure blob dan
    layanan pihak ketiga. Jangan kirim kunci ke sana."""
    if not hasattr(_lokal, "unduh"):
        _lokal.unduh = requests.Session()
    return _lokal.unduh

_kunci_cetak  = threading.Lock()
_kunci_luncur = threading.Lock()
_waktu_luncur = [0.0]
BERHENTI      = threading.Event()   # dinyalakan saat kegagalan API beruntun

def antre_luncur(jeda=None):
    """Jamin jarak minimal antar-request ke FastFlood, berapa pun jumlah utas."""
    jeda = JEDA_LUNCUR if jeda is None else jeda
    with _kunci_luncur:
        dt = time.time() - _waktu_luncur[0]
        if dt < jeda:
            time.sleep(jeda - dt)
        _waktu_luncur[0] = time.time()

print(f"siap. produk → {DIR_PRODUK}")
print("bbox_aman: versi anti-potong (max(t,v))")
