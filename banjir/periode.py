"""Turunan parameter per-dasarian dari SATU masukan.

Sebelumnya enam nilai di Sel 1 diubah tangan tiap dasarian:
TANGGAL, PERIODE_TEKS, SLUG_PERIODE, TAG_PDCHT, GDB_PDCHT, LAYER_PDCHT.
Keenamnya saling terkait, jadi satu yang terlewat membuat run salah tanpa
galat. Di sini semuanya diturunkan dari satu periode, misalnya "2026-12-I".

Aturan yang dibaca dari Sel 1 (versi 12 Nov 2026):
  · TANGGAL       = hari pertama dasarian yang DIPRAKIRAKAN (siklus 00Z hari itu)
  · TAG_PDCHT     = dasarian yang DIPRAKIRAKAN       → "202611_dasII"
  · GDB/LAYER     = dasarian PENERBITAN = satu sebelumnya → "202611das1"
  · PERIODE_TEKS  = "Dasarian II November 2026 (11–20 November 2026)"
  · SLUG_PERIODE  = "20261111_20261120"
"""
from __future__ import annotations

import calendar
import os
import re
from dataclasses import dataclass, asdict
from datetime import date

ROMAWI = {1: "I", 2: "II", 3: "III"}
DARI_ROMAWI = {v: k for k, v in ROMAWI.items()}
BULAN_ID = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli",
            "Agustus", "September", "Oktober", "November", "Desember"]
HARI_AWAL = {1: 1, 2: 11, 3: 21}


@dataclass(frozen=True)
class Periode:
    tahun: int
    bulan: int
    das: int                      # 1, 2, 3

    # ── tanggal ────────────────────────────────────────────────────────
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

    # ── nilai Sel 1 ────────────────────────────────────────────────────
    @property
    def TANGGAL(self) -> str:
        return self.awal.strftime("%Y%m%d")

    @property
    def PERIODE_TEKS(self) -> str:
        b = BULAN_ID[self.bulan - 1]
        return (f"Dasarian {ROMAWI[self.das]} {b} {self.tahun} "
                f"({self.awal.day}–{self.akhir.day} {b} {self.tahun})")

    @property
    def SLUG_PERIODE(self) -> str:
        return f"{self.awal:%Y%m%d}_{self.akhir:%Y%m%d}"

    @property
    def TAG_PDCHT(self) -> str:
        return f"{self.tahun}{self.bulan:02d}_das{ROMAWI[self.das]}"

    @property
    def kode_terbit(self) -> str:
        """Kode dasarian PENERBITAN PDCHT, gaya nama berkas BMKG: 202611das1."""
        p = self.sebelumnya
        return f"{p.tahun}{p.bulan:02d}das{p.das}"

    def gdb_pdcht(self, akar: str) -> str:
        return f"{akar}/shp/pdcht/PDCHT_Kab_{self.kode_terbit}_final.gdb"

    def layer_pdcht(self) -> str:
        return f"shp_pdcht_kab_{self.kode_terbit}_final"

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


def nilai_sel1(p: Periode, akar: str) -> dict:
    """Keenam nilai per-dasarian untuk Sel 1."""
    return {"TANGGAL": p.TANGGAL,
            "PERIODE_TEKS": p.PERIODE_TEKS,
            "SLUG_PERIODE": p.SLUG_PERIODE,
            "TAG_PDCHT": p.TAG_PDCHT,
            "GDB_PDCHT": p.gdb_pdcht(akar),
            "LAYER_PDCHT": p.layer_pdcht()}


def cari_pdcht(p: Periode, akar: str) -> list[str]:
    """Kandidat berkas PDCHT dasarian penerbitan, kalau nama bakunya tidak ada.
    Mencari *.gdb dan *.gpkg di shp/pdcht yang namanya memuat kode terbit."""
    folder = f"{akar}/shp/pdcht"
    if not os.path.isdir(folder):
        return []
    kode = p.kode_terbit.lower()
    return sorted(f"{folder}/{n}" for n in os.listdir(folder)
                  if kode in n.lower() and n.lower().endswith((".gdb", ".gpkg")))


__all__ = ["Periode", "urai", "dari_tanggal", "nilai_sel1", "cari_pdcht",
           "BULAN_ID", "ROMAWI", "asdict"]
