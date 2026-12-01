"""Uji turunan periode terhadap nilai yang ditulis tangan di Sel 1 (12 Nov 2026).

Jalankan:  python -m pytest tests  (atau: python tests/test_periode.py)
"""
import os
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from banjir.periode import urai, dari_tanggal, nilai_sel1  # noqa: E402

AKAR = "/content/drive/My Drive/Peringatan_Dini_Banjir_Data"


def test_sama_dengan_sel1_dasarian_II_november():
    """Nilai persis dari notebook 19 Nov 2026 — acuan uji kesetaraan."""
    v = nilai_sel1(urai("2026-11-II"), AKAR)
    assert v["TANGGAL"] == "20261111"
    assert v["PERIODE_TEKS"] == "Dasarian II November 2026 (11–20 November 2026)"
    assert v["SLUG_PERIODE"] == "20261111_20261120"
    assert v["TAG_PDCHT"] == "202611_dasII"
    assert v["GDB_PDCHT"] == f"{AKAR}/shp/pdcht/PDCHT_Kab_202611das1_final.gdb"
    assert v["LAYER_PDCHT"] == "shp_pdcht_kab_202611das1_final"


def test_sama_dengan_sel1_dasarian_III_november():
    """Nilai persis dari notebook Colab yang menjalankan Dasarian III November."""
    v = nilai_sel1(urai("2026-11-III"), AKAR)
    assert v["TANGGAL"] == "20261121"
    assert v["PERIODE_TEKS"] == "Dasarian III November 2026 (21–30 November 2026)"
    assert v["SLUG_PERIODE"] == "20261121_20261130"
    assert v["TAG_PDCHT"] == "202611_dasIII"
    assert v["GDB_PDCHT"] == f"{AKAR}/shp/pdcht/PDCHT_Kab_202611das2_final.gdb"
    assert v["LAYER_PDCHT"] == "shp_pdcht_kab_202611das2_final"


def test_pergantian_bulan_dan_tahun():
    p = urai("2026-12-I")
    assert p.kode_terbit == "202611das3"           # terbit das III November
    assert p.TAG_PDCHT == "202612_dasI"
    assert urai("2027-01-I").kode_terbit == "202612das3"
    assert urai("2026-12-III").berikutnya.nama == "2027-01-I"


def test_dasarian_III_ikut_panjang_bulan():
    assert urai("2026-11-III").SLUG_PERIODE == "20261121_20261130"
    assert urai("2026-12-III").SLUG_PERIODE == "20261221_20261231"
    assert urai("2027-02-III").SLUG_PERIODE == "20270221_20270228"
    assert urai("2028-02-III").SLUG_PERIODE == "20280221_20280229"


def test_format_masukan():
    for t in ("2026-12-I", "2026-12-1", "202612_dasI", "2026/12/I", "2026-12-das1"):
        assert urai(t).nama == "2026-12-I", t
    for salah in ("2026-13-I", "2026-12-IV", "Desember", ""):
        try:
            urai(salah)
        except ValueError:
            continue
        raise AssertionError(f"seharusnya ditolak: {salah!r}")


def test_dari_tanggal():
    assert dari_tanggal(date(2026, 12, 1)).nama == "2026-12-I"
    assert dari_tanggal(date(2026, 12, 10)).nama == "2026-12-I"
    assert dari_tanggal(date(2026, 12, 11)).nama == "2026-12-II"
    assert dari_tanggal(date(2026, 12, 31)).nama == "2026-12-III"


if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"):
            f(); print("ok", n)
