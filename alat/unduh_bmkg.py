#!/usr/bin/env python3
"""Unduh prakiraan harian BMKG (DFTP1D) ke arsip lokal VM.

BMKG menghapus berkas dari server setelah ±2 hari, padahal Sel 3 merakit
dasarian dari terbitan LAMA (Dasarian III: R=20 + tambalan R=21). Arsip
yang bolong = dasarian yang tidak bisa dirakit. Karena itu skrip ini
dijalankan cron beberapa kali sehari dan mengambil setiap terbitan yang
masih ada di server tetapi belum ada di arsip.

Pola nama (base time 00Z, 10 hari, hari 1 = R+1):
    DFTP1D_R<YYYYMMDD>000000_T<YYYYMMDD+10>000000.nc

Setiap berkas DIVERIFIKASI sebelum masuk arsip: bisa dibuka, ada `tp`
(time, latitude, longitude), satuan mm, 10 langkah, dan hari terakhir = T.
Berkas yang gagal verifikasi tidak pernah menggantikan berkas yang ada.

Contoh:
  .venv/bin/python alat/unduh_bmkg.py                 # R hari ini & 2 hari ke belakang
  .venv/bin/python alat/unduh_bmkg.py --mundur 0      # hanya R hari ini
  .venv/bin/python alat/unduh_bmkg.py --cek-saja      # lihat apa yang kurang, tanpa unduh

cron (lihat docs/BMKG.md):
  35 9,12,19 * * *  cd ~/fastflood && .venv/bin/python alat/unduh_bmkg.py >> logs/unduh_bmkg.log 2>&1
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from datetime import date, datetime, timedelta, timezone

AKAR_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, AKAR_REPO)

URL_DASAR = os.environ.get("BMKG_URL_DASAR", "https://cuaca.bmkg.go.id/data/public/kemen-pu")
WIB = timezone(timedelta(hours=7))
JAM_TELAT = 12          # setelah jam ini (WIB) terbitan hari ini dianggap terlambat


def muat_env(path: str) -> None:
    if not os.path.exists(path):
        return
    for b in open(path, encoding="utf-8"):
        b = b.strip()
        if b and not b.startswith("#") and "=" in b:
            k, v = b.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def nama_berkas(r: date) -> str:
    t = r + timedelta(days=10)
    return f"DFTP1D_R{r:%Y%m%d}000000_T{t:%Y%m%d}000000.nc"


def verifikasi(path: str, r: date) -> str | None:
    """None bila sah; selain itu alasan penolakan."""
    try:
        import xarray as xr
        with xr.open_dataset(path) as ds:
            if "tp" not in ds.data_vars:
                return f"tidak ada peubah tp ({list(ds.data_vars)})"
            tp = ds["tp"]
            if set(tp.dims) != {"time", "latitude", "longitude"}:
                return f"dimensi tp {tp.dims}"
            if str(tp.attrs.get("units", "")).strip().lower() != "mm":
                return f"satuan tp {tp.attrs.get('units')!r}, bukan mm"
            n = ds.sizes.get("time", 0)
            if n != 10:
                return f"{n} langkah waktu, bukan 10"
            import numpy as np
            akhir = np.datetime64(ds["time"].values[-1], "D").astype(object)
            if akhir != r + timedelta(days=10):
                return f"hari terakhir {akhir}, seharusnya {r + timedelta(days=10)}"
    except Exception as e:
        return f"tidak bisa dibuka: {type(e).__name__}: {str(e)[:120]}"
    return None


def unduh(r: date, folder: str, cek_saja: bool) -> str:
    """'ada' | 'baru' | 'belum-terbit' | 'kurang' | 'gagal: …'"""
    import requests
    nm = nama_berkas(r)
    tujuan = os.path.join(folder, nm)
    if os.path.exists(tujuan) and verifikasi(tujuan, r) is None:
        return "ada"
    if cek_saja:
        return "kurang"
    tmp = tujuan + ".sebagian"
    try:
        with requests.get(f"{URL_DASAR}/{nm}", stream=True, timeout=(20, 300)) as resp:
            if resp.status_code == 404:
                return "belum-terbit"
            resp.raise_for_status()
            with open(tmp, "wb") as f:
                for blok in resp.iter_content(1 << 20):
                    f.write(blok)
                f.flush(); os.fsync(f.fileno())
    except Exception as e:
        if os.path.exists(tmp):
            os.remove(tmp)
        return f"gagal: {type(e).__name__}: {str(e)[:120]}"
    alasan = verifikasi(tmp, r)
    if alasan:
        os.replace(tmp, tujuan + ".ditolak")        # disimpan untuk diperiksa
        return f"gagal: verifikasi — {alasan}"
    os.replace(tmp, tujuan)
    return "baru"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mundur", type=int, default=2,
                    help="ambil juga R sampai N hari ke belakang (bawaan 2)")
    ap.add_argument("--cek-saja", action="store_true", help="tanpa unduh")
    ap.add_argument("--tanpa-notif", action="store_true")
    a = ap.parse_args()

    muat_env(os.path.join(AKAR_REPO, ".env"))
    if a.tanpa_notif:
        os.environ.pop("TELEGRAM_TOKEN", None)
    from banjir import notifikasi

    # BMKG_ARSIP di .env (mis. /data/fastflood/nc); bawaan <AKAR>/nc
    folder = os.path.expanduser(os.environ.get("BMKG_ARSIP") or
                                os.path.join(os.environ.get("AKAR", "~/drive"), "nc"))
    os.makedirs(folder, exist_ok=True)
    kini = datetime.now(WIB)
    hasil = {}
    for i in range(a.mundur, -1, -1):
        r = kini.date() - timedelta(days=i)
        hasil[r] = unduh(r, folder, a.cek_saja)
        print(f"{kini:%Y-%m-%d %H:%M} WIB | R {r} | {hasil[r]}", flush=True)
        time.sleep(1)

    masalah = [f"R {r}: {h}" for r, h in hasil.items() if h.startswith("gagal")]
    hari_ini = hasil.get(kini.date(), "")
    if hari_ini == "belum-terbit" and kini.hour >= JAM_TELAT:
        masalah.append(f"R {kini.date()} belum terbit pukul {kini:%H:%M} WIB")
    kemarin = kini.date() - timedelta(days=1)
    if a.mundur >= 1 and hasil.get(kemarin) == "belum-terbit":
        masalah.append(f"R {kemarin} TIDAK ADA di server — dihapus sebelum sempat diunduh?")
    if masalah and not a.cek_saja:
        notifikasi.kirim("⚠️ unduh BMKG\n" + "\n".join(masalah) + f"\narsip: {folder}")
    return 1 if masalah else 0


if __name__ == "__main__":
    sys.exit(main())
