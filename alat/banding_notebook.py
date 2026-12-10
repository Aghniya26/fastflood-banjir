#!/usr/bin/env python3
"""Tampilkan SEMUA perbedaan antara sel/*.py dan sel kode di notebook Colab.

Tujuannya membuktikan konversi "apa adanya": yang berbeda hanya baris
bertanda [VM]. Kalau ada perbedaan lain, itu regresi.

  python alat/banding_notebook.py path/ke/notebook.ipynb
"""
import difflib
import glob
import json
import os
import re
import sys

AKAR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main(nb_path: str) -> int:
    nb = json.load(open(nb_path, encoding="utf-8"))
    kode = ["".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code"]
    # hanya sel bernomor bulat ("SEL 7 —"); sel mount Colab dan sel opsional
    # seperti "SEL 3b" (peta hujan terbasah) tidak dimigrasi
    kode = [k for k in kode if re.search(r"SEL \d+ —", k[:300])]
    berkas = sorted(glob.glob(os.path.join(AKAR, "sel", "sel[0-9][0-9]_*.py")))
    if len(kode) != len(berkas):
        print(f"⚠️  notebook punya {len(kode)} sel bernomor, repo {len(berkas)}")
    total = 0
    for asli, f in zip(kode, berkas):
        baru = open(f, encoding="utf-8").read()
        d = list(difflib.unified_diff(asli.splitlines(), baru.splitlines(),
                                      "notebook", os.path.basename(f), lineterm="", n=0))
        ubah = [x for x in d if x[:1] in "+-" and x[:3] not in ("+++", "---")]
        total += len(ubah)
        print(f"{os.path.basename(f):28s} {len(ubah):4d} baris berubah")
        if "-v" in sys.argv:
            print("\n".join(d) + "\n")
    print(f"\ntotal {total} baris berubah  (pakai -v untuk melihat diff)")
    return 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__); sys.exit(1)
    sys.exit(main(sys.argv[1]))
