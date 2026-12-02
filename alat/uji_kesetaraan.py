#!/usr/bin/env python3
"""Uji kesetaraan Colab vs VM untuk satu dasarian (kriteria dari ringkasan §10).

  python alat/uji_kesetaraan.py <DIR_PRODUK_COLAB> <DIR_PRODUK_VM> <SLUG> [--hanya-checkpoint]
  mis.  python alat/uji_kesetaraan.py ~/drive/output/produk \\
            ~/drive/output/uji_vm_dasIII 20261121_20261130 --hanya-checkpoint

--hanya-checkpoint: pasangan dari `jalankan.py --hanya-checkpoint`. DAS gagal Colab tidak
dicoba ulang, jadi kriteria 1 membandingkan himpunan DAS yang DIMODELKAN saja. Kesamaan
target penuh sudah dibuktikan terpisah oleh Sel 5 (tabel pemicu kecamatan identik).

PENTING: ringkasan_das_<SLUG>.csv dibangun Sel 8 dari INFO_DAS, yang hanya berisi DAS
yang DIJALANKAN di sesi terakhir — bukan yang dipulihkan dari checkpoint. Setelah Colab
putus dan dilanjutkan, berkas itu tidak lengkap; pada run --hanya-checkpoint berkas itu
kosong. Karena itu himpunan DAS diambil dari kolom DAS_semua di status_kecamatan, yang
dibangun dari HASIL (semua DAS). Kriteria hari terpilih hanya dinilai bila kedua
ringkasan_das tidak kosong.

Kriteria:
  1. himpunan DAS target (berhasil + gagal) IDENTIK
  2. hari terpilih per DAS (hari_maks) IDENTIK
  3. STATUS per kecamatan identik untuk ≥ 99% kecamatan
  4. total genangan_km2 dalam ±1%
Selisih apa pun di luar itu harus DIJELASKAN sebelum lanjut, bukan ditoleransi.
Kode keluar 0 = lolos semua, 1 = ada yang gagal.
"""
import os
import sys

import pandas as pd


def baca(d, nama, slug, wajib=True):
    f = os.path.join(os.path.expanduser(d), f"{nama}_{slug}.csv")
    if not os.path.exists(f):
        if wajib:
            sys.exit(f"❌ tidak ada: {f}")
        return pd.DataFrame()
    try:
        return pd.read_csv(f)
    except pd.errors.EmptyDataError:          # INFO_DAS kosong di sesi itu
        return pd.DataFrame()


def das_dimodelkan(st):
    """Himpunan DAS dari kolom DAS_semua (dibangun dari HASIL = semua DAS)."""
    if "DAS_semua" not in st.columns:
        return set()
    return {n.strip() for v in st["DAS_semua"].dropna().astype(str)
            for n in v.split(", ") if n.strip()}


def main(a, b, slug, hanya_ckpt=False) -> int:
    hasil = []

    def catat(ok, teks):
        hasil.append(ok)
        print(f"{'✅' if ok else '❌'} {teks}")

    sa, sb = baca(a, "status_kecamatan", slug), baca(b, "status_kecamatan", slug)

    # 1 — himpunan DAS
    ra, rb = baca(a, "ringkasan_das", slug), baca(b, "ringkasan_das", slug)
    ga, gb = baca(a, "gagal", slug, False), baca(b, "gagal", slug, False)
    da, db = das_dimodelkan(sa), das_dimodelkan(sb)
    if hanya_ckpt:
        ta, tb, lbl = da, db, "DAS dimodelkan (dari DAS_semua)"
    else:
        ta = da | set(ga.get("NAMA_DAS", []))
        tb = db | set(gb.get("NAMA_DAS", []))
        lbl = "DAS target (dimodelkan + gagal)"
    catat(ta == tb, f"{lbl}: Colab {len(ta)} | VM {len(tb)}"
          + ("" if ta == tb else f" | hanya Colab {sorted(ta - tb)[:10]} | "
                                 f"hanya VM {sorted(tb - ta)[:10]}"))
    print(f"   ringkasan_das (DAS sesi terakhir saja): Colab {len(ra)} | VM {len(rb)}   "
          f"gagal: Colab {len(ga)} | VM {len(gb)}")

    # 2 — hari terpilih, hanya bila kedua ringkasan berisi
    if len(ra) and len(rb) and "hari_maks" in ra and "hari_maks" in rb:
        h = (ra.drop_duplicates("NAMA_DAS").set_index("NAMA_DAS")["hari_maks"]
               .to_frame("colab")
               .join(rb.drop_duplicates("NAMA_DAS").set_index("NAMA_DAS")["hari_maks"]
                       .rename("vm"), how="inner"))
        beda = h[h.colab != h.vm]
        catat(beda.empty, f"hari terpilih identik untuk {len(h) - len(beda)}/{len(h)} "
                          f"DAS yang ada di kedua ringkasan")
        if not beda.empty:
            print(beda.head(15).to_string())
    elif "hari_maks" in sa and "hari_maks" in sb:
        # pengganti: hari terpilih per KECAMATAN dari status_kecamatan (asal HASIL)
        h = (sa.set_index("KEC_ID")["hari_maks"].to_frame("colab")
               .join(sb.set_index("KEC_ID")["hari_maks"].rename("vm"), how="inner")
               .dropna())
        beda = h[h.colab != h.vm]
        catat(beda.empty, f"hari terpilih identik untuk {len(h) - len(beda)}/{len(h)} "
                          f"kecamatan dimodelkan (ringkasan_das kosong → dari status_kecamatan)")
        if not beda.empty:
            print(beda.head(15).to_string())
    else:
        print("   (hari terpilih tidak dinilai: data tidak tersedia)")

    # 3 — status per kecamatan
    s = sa.set_index("KEC_ID")[["status"]].join(
        sb.set_index("KEC_ID")[["status"]], lsuffix="_colab", rsuffix="_vm", how="outer")
    sama = (s.status_colab == s.status_vm).mean()
    catat(sama >= 0.99, f"status kecamatan identik: {sama:.2%} dari {len(s):,} (syarat ≥ 99%)")
    beda = s[s.status_colab != s.status_vm]
    if len(beda):
        print("   perpindahan status (Colab → VM):")
        print(beda.value_counts().head(12).to_string())

    # 4 — total genangan
    ka, kb = sa.get("genangan_km2"), sb.get("genangan_km2")
    if ka is not None and kb is not None:
        la, lb = ka.fillna(0).sum(), kb.fillna(0).sum()
        sel = abs(lb - la) / la if la else (0.0 if lb == 0 else 1.0)
        catat(sel <= 0.01, f"total genangan: Colab {la:,.2f} km² | VM {lb:,.2f} km² "
                           f"| selisih {sel:.2%} (syarat ≤ 1%)")

    print("\n" + ("LOLOS — VM setara Colab" if all(hasil)
                  else "BELUM LOLOS — jelaskan setiap selisih sebelum lanjut"))
    return 0 if all(hasil) else 1


if __name__ == "__main__":
    arg = [x for x in sys.argv[1:] if not x.startswith("--")]
    if len(arg) != 3:
        print(__doc__); sys.exit(2)
    sys.exit(main(*arg, hanya_ckpt="--hanya-checkpoint" in sys.argv))
