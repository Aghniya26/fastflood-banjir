"""Uji periode dan cakupan arsip BMKG.

Jalankan:  python -m pytest tests  (atau: python tests/test_periode.py)
"""
import os
import sys
import tempfile
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from banjir.periode import urai, dari_tanggal, nilai_sel1, cakupan_bmkg  # noqa: E402


def test_nilai_sel1():
    v = nilai_sel1(urai("2026-12-II"), "/data/fastflood", "/data/fastflood/nc")
    assert v == {"AKAR": "/data/fastflood", "DIR_BMKG": "/data/fastflood/nc",
                 "TAHUN_BULAN": "202612", "DASARIAN": 2}


def test_label_sama_dengan_sel3():
    """Sel 3 menamai rakitan <awal>_<akhir>; dasarian III ikut panjang bulan."""
    assert urai("2026-11-III").SLUG_PERIODE == "20261121_20261130"
    assert urai("2026-12-III").SLUG_PERIODE == "20261221_20261231"
    assert urai("2027-02-III").SLUG_PERIODE == "20270221_20270228"
    assert urai("2028-02-III").SLUG_PERIODE == "20280221_20280229"
    assert len(urai("2026-12-III").hari) == 11
    assert urai("2026-12-II").PERIODE_TEKS == "Dasarian II Desember 2026 (11–20 Desember 2026)"


def test_pergantian_bulan_dan_tahun():
    assert urai("2026-12-III").berikutnya.nama == "2027-01-I"
    assert urai("2027-01-I").sebelumnya.nama == "2026-12-III"
    assert dari_tanggal(date(2026, 12, 10)).nama == "2026-12-I"
    assert dari_tanggal(date(2026, 12, 11)).nama == "2026-12-II"


def test_format_masukan():
    for t in ("2026-12-I", "2026-12-1", "202612_dasI", "2026/12/I", "2026-12-das1"):
        assert urai(t).nama == "2026-12-I", t
    for salah in ("2026-13-I", "2026-12-IV", "Desember", ""):
        try:
            urai(salah)
        except ValueError:
            continue
        raise AssertionError(f"seharusnya ditolak: {salah!r}")


def _berkas(d, r, ukuran=2_000_000, t=None):
    t = t or f"{int(r) + 10:08d}"
    p = os.path.join(d, f"DFTP1D_R{r}000000_T{t}000000.nc")
    with open(p, "wb") as f:
        f.write(b"\0" * ukuran)
    return p


def test_cakupan_dasarian_II_dari_satu_terbitan():
    """Das II Des (11–20) tertutup penuh oleh R=10 Des (hari 11 … 20)."""
    with tempfile.TemporaryDirectory() as d:
        _berkas(d, "20261210")
        kurang, peta, tolak = cakupan_bmkg(urai("2026-12-II"), d)
        assert kurang == [] and tolak == []
        assert all(len(v) == 1 for v in peta.values())


def test_cakupan_dasarian_III_11_hari_butuh_tambalan():
    """Das III Des 21–31 = 11 hari: R=20 menutup 21–30, tanggal 31 kurang."""
    with tempfile.TemporaryDirectory() as d:
        _berkas(d, "20261220", t="20261230")
        kurang, _, _ = cakupan_bmkg(urai("2026-12-III"), d)
        assert kurang == [date(2026, 12, 31)]
        _berkas(d, "20261221", t="20261231")
        kurang, _, _ = cakupan_bmkg(urai("2026-12-III"), d)
        assert kurang == []


def test_berkas_galat_cloudflare_ditolak():
    """Halaman 403 Cloudflare (39 byte) yang tersimpan dengan nama .nc tidak dihitung."""
    with tempfile.TemporaryDirectory() as d:
        _berkas(d, "20261210", ukuran=39)
        kurang, _, tolak = cakupan_bmkg(urai("2026-12-II"), d)
        assert len(kurang) == 10 and len(tolak) == 1 and "39 byte" in tolak[0]


if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"):
            f(); print("lulus", n)
