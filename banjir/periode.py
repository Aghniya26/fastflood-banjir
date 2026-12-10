"""Periode sasaran dan cakupan arsip BMKG dari SATU masukan --periode.

Versi BMKG (10 Des 2026): label periode dan tag cache LAHIR DI SEL 3 dari hari
yang benar-benar dirakit. Yang perlu disuntikkan ke Sel 1 tinggal sasarannya:

  · TAHUN_BULAN = "202612"
  · DASARIAN    = 1 | 2 | 3
  · DIR_BMKG    = folder arsip DFTP1D (BMKG_ARSIP di .env)

Modul ini juga memeriksa — dari NAMA berkas saja, dalam hitungan milidetik —
apakah arsip memuat setiap hari sasaran, supaya run tidak berhenti di Sel 3
setelah Sel 1–2 sempat berjalan. Pemeriksaan isi tetap di Sel 3.

Konvensi BMKG: DFTP1D_R<R>000000_T<T>000000.nc memuat hari R+1 … R+10
(hari dinamai menurut UJUNG jendela 24 jam 00Z).
"""
from __future__ import annotations

import calendar
import glob
import os
import re
from dataclasses import dataclass
from datetime import date, timedelta

ROMAWI = {1: "I", 2: "II", 3: "III"}
DARI_ROMAWI = {v: k for k, v in ROMAWI.items()}
BULAN_ID = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli",
            "Agustus", "September", "Oktober", "November", "Desember"]
HARI_AWAL = {1: 1, 2: 11, 3: 21}
POLA_BMKG = re.compile(r"DFTP1D_R(\d{8})\d{6}_T(\d{8})\d{6}\.nc$")
OFFSET_HARI = 1                     # hari 1 = R + 1 (diverifikasi ulang di Sel 3)
UKURAN_MIN = 1_000_000              # byte; halaman galat Cloudflare = 39 byte


@dataclass(frozen=True)
class Periode:
    tahun: int
    bulan: int
    das: int                      # 1, 2, 3

    @property
    def awal(self) -> date:
        return date(self.tahun, self.bulan, HARI_AWAL[self.das])

    @property
    def akhir(self) -> date:
        if self.das < 3:
            return date(self.tahun, self.bulan, HARI_AWAL[self.das] + 9)
        return date(self.tahun, self.bulan,
                    calendar.monthrange(self.tahun, self.bulan)[1])

    @property
    def hari(self) -> list[date]:
        return [self.awal + timedelta(days=i)
                for i in range((self.akhir - self.awal).days + 1)]

    @property
    def sebelumnya(self) -> "Periode":
        if self.das > 1:
            return Periode(self.tahun, self.bulan, self.das - 1)
        if self.bulan > 1:
            return Periode(self.tahun, self.bulan - 1, 3)
        return Periode(self.tahun - 1, 12, 3)

    @property
    def berikutnya(self) -> "Periode":
        if self.das < 3:
            return Periode(self.tahun, self.bulan, self.das + 1)
        if self.bulan < 12:
            return Periode(self.tahun, self.bulan + 1, 1)
        return Periode(self.tahun + 1, 1, 1)

    @property
    def TAHUN_BULAN(self) -> str:
        return f"{self.tahun}{self.bulan:02d}"

    @property
    def PERIODE_TEKS(self) -> str:
        b = BULAN_ID[self.bulan - 1]
        return (f"Dasarian {ROMAWI[self.das]} {b} {self.tahun} "
                f"({self.awal.day}–{self.akhir.day} {b} {self.tahun})")

    @property
    def SLUG_PERIODE(self) -> str:
        return f"{self.awal:%Y%m%d}_{self.akhir:%Y%m%d}"

    @property
    def nama(self) -> str:
        return f"{self.tahun}-{self.bulan:02d}-{ROMAWI[self.das]}"

    def __str__(self) -> str:
        return self.nama


def urai(teks: str) -> Periode:
    """Terima "2026-12-I", "2026-12-1", "202612_dasI", "2026/12/III"."""
    t = teks.strip().upper().replace("/", "-").replace("_", "-")
    m = (re.fullmatch(r"(\d{4})-?(\d{1,2})-(?:DAS)?(III|II|I|[123])", t)
         or re.fullmatch(r"(\d{4})(\d{2})-?DAS(III|II|I|[123])", t))
    if not m:
        raise ValueError(
            f"periode tidak dikenali: {teks!r} — contoh yang benar: 2026-12-I")
    th, bl, ds = int(m.group(1)), int(m.group(2)), m.group(3)
    ds = int(ds) if ds.isdigit() else DARI_ROMAWI[ds]
    if not 1 <= bl <= 12:
        raise ValueError(f"bulan tidak sah: {bl}")
    return Periode(th, bl, ds)


def dari_tanggal(t: date) -> Periode:
    """Dasarian yang memuat tanggal t."""
    return Periode(t.year, t.month, 1 if t.day <= 10 else (2 if t.day <= 20 else 3))


def nilai_sel1(p: Periode, akar: str, dir_bmkg: str) -> dict:
    """Nilai yang disuntikkan ke Sel 1 lewat _PERIODE."""
    return {"AKAR": akar, "DIR_BMKG": dir_bmkg,
            "TAHUN_BULAN": p.TAHUN_BULAN, "DASARIAN": p.das}


def arsip_bmkg(dir_bmkg: str) -> tuple[dict[str, date], list[str]]:
    """({path: R}, [berkas ditolak]) dari NAMA berkas di arsip.
    Ditolak: nama tak sesuai pola, T ≠ R+10, atau ukuran < 1 MB."""
    sah, tolak = {}, []
    for f in sorted(glob.glob(os.path.join(dir_bmkg, "DFTP1D_R*_T*.nc"))):
        m = POLA_BMKG.search(os.path.basename(f))
        if not m:
            tolak.append(f"{os.path.basename(f)} (nama)"); continue
        r = date(int(m[1][:4]), int(m[1][4:6]), int(m[1][6:]))
        t = date(int(m[2][:4]), int(m[2][4:6]), int(m[2][6:]))
        if t != r + timedelta(days=10):
            tolak.append(f"{os.path.basename(f)} (T ≠ R+10)"); continue
        if os.path.getsize(f) < UKURAN_MIN:
            tolak.append(f"{os.path.basename(f)} ({os.path.getsize(f)} byte — bukan NetCDF?)")
            continue
        sah[f] = r
    return sah, tolak


def cakupan_bmkg(p: Periode, dir_bmkg: str) -> tuple[list[date], dict[date, list[str]], list[str]]:
    """(hari tak tertutup, {hari: [berkas]}, berkas ditolak)."""
    sah, tolak = arsip_bmkg(dir_bmkg)
    peta = {h: [] for h in p.hari}
    for f, r in sah.items():
        for i in range(10):
            h = r + timedelta(days=OFFSET_HARI + i)
            if h in peta:
                peta[h].append(os.path.basename(f))
    return [h for h, fs in peta.items() if not fs], peta, tolak


__all__ = ["Periode", "urai", "dari_tanggal", "nilai_sel1", "arsip_bmkg",
           "cakupan_bmkg", "BULAN_ID", "ROMAWI"]
