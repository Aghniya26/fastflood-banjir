#!/usr/bin/env python3
"""Penjalan pipeline peringatan dini banjir — pengganti "Run all" di Colab.

Sel 1–11 dijalankan berurutan di SATU ruang nama, persis seperti notebook,
jadi kode di sel/ tetap kode notebook apa adanya. Yang ditambahkan di sini
hanya hal di luar sel:

  · parameter per-dasarian diturunkan dari SATU masukan --periode
  · pemeriksaan awal sebelum apa pun dijalankan (mount, PDCHT, kunci, tanggal)
  · notifikasi Telegram: mulai, kabar berkala, selesai, gagal, pemutus arus

Contoh:
  python jalankan.py --cek-saja                  # periksa dasarian berjalan
  python jalankan.py --periode 2026-12-I         # jalankan
  python jalankan.py --periode 2026-11-II --paksa --produk-ke ~/drive/output/uji_vm
                                                 # uji kesetaraan (dasarian lampau)
  python jalankan.py --periode 2026-12-I --sampai 5   # berhenti setelah Sel 5
  python jalankan.py --periode 2026-11-III --paksa --hanya-checkpoint \
         --produk-ke ~/drive/output/uji_vm_dasIII     # uji kesetaraan cepat, tanpa API
"""
from __future__ import annotations

import argparse
import fcntl
import glob
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
import traceback
from datetime import date, datetime

AKAR_REPO = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AKAR_REPO)

from banjir import notifikasi                       # noqa: E402
from banjir.periode import (urai, dari_tanggal, nilai_sel1,  # noqa: E402
                            cari_pdcht, Periode)

DIR_SEL = os.path.join(AKAR_REPO, "sel")
DIR_LOG = os.path.join(AKAR_REPO, "logs")
SEL_OPSIONAL = {"sel11_tinjauan.py"}       # gagal di sini tidak menggagalkan run


# ═══════════════════════════════ .env ══════════════════════════════════
def muat_env(path: str) -> None:
    """Pembaca .env sederhana: KUNCI=nilai, abaikan komentar. Variabel yang
    sudah ada di lingkungan TIDAK ditimpa."""
    if not os.path.exists(path):
        return
    for baris in open(path, encoding="utf-8"):
        baris = baris.strip()
        if not baris or baris.startswith("#") or "=" not in baris:
            continue
        k, v = baris.split("=", 1)
        k, v = k.strip(), v.strip().strip('"').strip("'")
        if k and k not in os.environ:
            os.environ[k] = v


# ═══════════════════════════ pemeriksaan awal ══════════════════════════
class GagalCek(Exception):
    pass


def cek_awal(p: Periode, akar: str, paksa: bool, butuh_rclone: bool) -> tuple[dict, list[str]]:
    """Kembalikan (nilai Sel 1, peringatan). Melempar GagalCek bila run
    PASTI salah atau gagal — lebih baik berhenti di detik pertama daripada
    di jam ketiga."""
    peringatan: list[str] = []
    hari_ini = date.today()

    # 1 — tanggal: siklus ECMWF belum ada untuk masa depan
    if p.awal > hari_ini:
        raise GagalCek(
            f"{p} dimulai {p.awal:%d %b %Y}, setelah hari ini — siklus ECMWF "
            f"{p.TANGGAL} 00Z belum terbit.")
    berjalan = dari_tanggal(hari_ini)
    if p != berjalan:
        pesan = (f"{p} BUKAN dasarian berjalan ({berjalan}). Kalau lupa "
                 f"mengganti periode, run ini memakai PDCHT dan hujan yang salah.")
        if not paksa:
            raise GagalCek(pesan + " Tambahkan --paksa bila memang disengaja "
                                   "(mis. uji kesetaraan / run ulang arsip).")
        peringatan.append(pesan + " (--paksa)")

    # 2 — Drive harus benar-benar ter-mount; kalau tidak, semua tulisan
    #     jatuh diam-diam ke disk lokal VM
    if not os.path.isdir(akar):
        raise GagalCek(f"AKAR tidak ada: {akar}")
    if not os.path.ismount(akar):
        raise GagalCek(f"{akar} bukan titik mount — jalankan lewat mulai_run.sh "
                       f"(rclone mount) dulu.")

    # 3 — kunci & rahasia
    if not os.environ.get("FASTFLOOD_API_KEY"):
        raise GagalCek("FASTFLOOD_API_KEY kosong di .env")
    if not (os.environ.get("TELEGRAM_TOKEN") and os.environ.get("TELEGRAM_CHAT_ID")):
        peringatan.append("Telegram belum diisi — tidak ada notifikasi.")
    if butuh_rclone:
        if shutil.which("rclone") is None:
            raise GagalCek("rclone tidak ditemukan di PATH")
        r = subprocess.run(["rclone", "lsf", f"{os.environ.get('RCLONE_REMOTE', 'gdrive')}:",
                            "--max-depth", "1", "--dirs-only"],
                           capture_output=True, text=True, timeout=120,
                           stdin=subprocess.DEVNULL)
        if r.returncode != 0:
            raise GagalCek("rclone tidak bisa mengakses Drive (password config "
                           "salah / RCLONE_CONFIG_PASS kosong / token dicabut): "
                           + r.stderr.strip()[-150:])

    # 4 — PDCHT: berkas dan layer
    v = nilai_sel1(p, akar)
    if not os.path.exists(v["GDB_PDCHT"]):
        kand = cari_pdcht(p, akar)
        if len(kand) == 1:
            peringatan.append(f"PDCHT nama baku tidak ada; memakai {os.path.basename(kand[0])}")
            v["GDB_PDCHT"] = kand[0]
        else:
            raise GagalCek(
                f"PDCHT terbitan {p.kode_terbit} (untuk {p}) tidak ditemukan:\n"
                f"   dicari : {v['GDB_PDCHT']}\n"
                + (f"   kandidat: {', '.join(os.path.basename(k) for k in kand)}\n"
                   if kand else "   tidak ada kandidat di shp/pdcht/\n")
                + "   → unggah PDCHT dasarian ini ke Drive dulu.")
    try:
        import fiona
        lapis = fiona.listlayers(v["GDB_PDCHT"])
    except Exception as e:
        raise GagalCek(f"PDCHT tidak bisa dibuka: {type(e).__name__}: {e}")
    if v["LAYER_PDCHT"] not in lapis:
        if len(lapis) == 1:
            peringatan.append(f"layer '{v['LAYER_PDCHT']}' tidak ada; memakai "
                              f"satu-satunya layer '{lapis[0]}'")
            v["LAYER_PDCHT"] = lapis[0]
        else:
            raise GagalCek(f"layer '{v['LAYER_PDCHT']}' tidak ada di PDCHT; "
                           f"layer tersedia: {lapis}")
    with fiona.open(v["GDB_PDCHT"], layer=v["LAYER_PDCHT"]) as src:
        kolom = list(src.schema["properties"])
    if "KATEGORI_INDEX" not in kolom:
        raise GagalCek(f"kolom KATEGORI_INDEX tidak ada di PDCHT; kolom: {kolom}")

    # 5 — ruang disk lokal untuk cache rclone (maks 50 GB)
    bebas = shutil.disk_usage(os.path.expanduser("~")).free / 2**30
    if bebas < 55:
        peringatan.append(f"ruang disk VM tinggal {bebas:.0f} GB (cache rclone maks 50 GB)")

    return v, peringatan


def ringkas(p: Periode, v: dict, akar: str) -> str:
    b = lambda s: os.path.relpath(s, akar) if s.startswith(akar) else s
    return "\n".join([
        f"  periode      : {p}   →  {v['PERIODE_TEKS']}",
        f"  TANGGAL      : {v['TANGGAL']} 00Z  (prakiraan {p.awal:%d %b}–{p.akhir:%d %b %Y})",
        f"  SLUG_PERIODE : {v['SLUG_PERIODE']}",
        f"  TAG_PDCHT    : {v['TAG_PDCHT']}",
        f"  PDCHT terbit : {p.kode_terbit}  ({b(v['GDB_PDCHT'])})",
        f"  layer        : {v['LAYER_PDCHT']}",
    ])


def das_dari_ringkasan(dir_produk: str, slug: str) -> list[str]:
    """Nama DAS yang BERHASIL di run sebelumnya, dari ringkasan_das_<SLUG>.csv.
    Dipakai --hanya-checkpoint: target dibatasi ke DAS yang punya checkpoint
    hasil, sehingga Sel 7 tidak memanggil FastFlood sama sekali."""
    import csv
    f = os.path.join(dir_produk, f"ringkasan_das_{slug}.csv")
    if not os.path.exists(f):
        raise RuntimeError(f"--hanya-checkpoint: tidak ada {f}")
    with open(f, encoding="utf-8", newline="") as fh:
        nama = [r["NAMA_DAS"] for r in csv.DictReader(fh) if r.get("NAMA_DAS")]
    if not nama:
        raise RuntimeError(f"--hanya-checkpoint: {f} kosong")
    return nama


# ═══════════════════════════ kabar berkala ═════════════════════════════
class Pemantau(threading.Thread):
    def __init__(self, ns: dict, label: str, jam: float):
        super().__init__(daemon=True)
        self.ns, self.label, self.jeda = ns, label, jam * 3600
        self.sel, self.t0 = "-", time.time()
        self._henti = threading.Event()

    def run(self):
        while not self._henti.wait(self.jeda):
            n_ok = len(self.ns.get("HASIL", {}) or {})
            n_tg = len(self.ns.get("target", []) or [])
            n_gg = len(self.ns.get("GAGAL", []) or [])
            das = f"\nDAS: {n_ok}/{n_tg} selesai, {n_gg} gagal" if n_tg else ""
            notifikasi.kirim(f"⏳ {self.label} masih berjalan "
                             f"({(time.time()-self.t0)/3600:.1f} jam)\n"
                             f"sekarang: {self.sel}{das}", diam=True)

    def henti(self):
        self._henti.set()


# ══════════════════════════════ utama ══════════════════════════════════
def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--periode", help="mis. 2026-12-I (bawaan: dasarian berjalan)")
    ap.add_argument("--cek-saja", action="store_true", help="hanya pemeriksaan awal")
    ap.add_argument("--paksa", action="store_true",
                    help="izinkan periode selain dasarian berjalan")
    ap.add_argument("--ya", action="store_true", help="tanpa konfirmasi")
    ap.add_argument("--sampai", type=int, default=11, help="berhenti setelah Sel N")
    ap.add_argument("--produk-ke", help="ganti DIR_PRODUK (uji kesetaraan, "
                                        "supaya produk Colab tidak tertimpa)")
    ap.add_argument("--hanya-checkpoint", action="store_true",
                    help="uji kesetaraan cepat: target = DAS yang BERHASIL di run "
                         "sebelumnya (ringkasan_das_<SLUG>.csv), semua dipulihkan dari "
                         "checkpoint -> tanpa panggilan FastFlood. Wajib --produk-ke")
    ap.add_argument("--tanpa-notif", action="store_true")
    a = ap.parse_args()

    muat_env(os.path.join(AKAR_REPO, ".env"))
    if a.tanpa_notif:
        os.environ.pop("TELEGRAM_TOKEN", None)
    akar = os.path.expanduser(os.environ.get("AKAR", "~/drive"))
    if a.hanya_checkpoint and not a.produk_ke:
        print("\n❌ --hanya-checkpoint wajib disertai --produk-ke, supaya produk "
              "run sebelumnya (pembanding) tidak tertimpa\n"); return 3
    try:
        p = urai(a.periode) if a.periode else dari_tanggal(date.today())
    except ValueError as e:
        print(f"\n❌ {e}\n"); return 3

    try:
        v, peringatan = cek_awal(p, akar, a.paksa, butuh_rclone=a.sampai >= 6)
    except GagalCek as e:
        print(f"\n❌ PEMERIKSAAN AWAL GAGAL\n   {e}\n")
        return 3

    print("\n══ pemeriksaan awal: lolos ══")
    print(ringkas(p, v, akar))
    if a.produk_ke:
        print(f"  DIR_PRODUK   : {a.produk_ke}   (dialihkan)")
    for w in peringatan:
        print(f"  ⚠️  {w}")
    if a.cek_saja:
        return 0
    if not a.ya:
        if not sys.stdin.isatty():
            print("tidak interaktif — tambahkan --ya"); return 3
        if input("\nLanjut? [y/N] ").strip().lower() != "y":
            print("dibatalkan"); return 1

    # satu run saja dalam satu waktu
    os.makedirs(DIR_LOG, exist_ok=True)
    kunci = open(os.path.join(DIR_LOG, ".kunci"), "w")
    try:
        fcntl.flock(kunci, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("❌ run lain sedang berjalan (logs/.kunci terkunci)"); return 3

    # catatan konfigurasi untuk ditelusuri belakangan
    try:
        commit = subprocess.run(["git", "-C", AKAR_REPO, "rev-parse", "--short", "HEAD"],
                                capture_output=True, text=True).stdout.strip()
    except Exception:
        commit = "?"
    cap = datetime.now().strftime("%Y%m%d_%H%M")
    json.dump({"periode": p.nama, **v, "produk_ke": a.produk_ke, "commit": commit,
               "mulai": cap, "peringatan": peringatan},
              open(os.path.join(DIR_LOG, f"konfigurasi_{v['SLUG_PERIODE']}_{cap}.json"), "w"),
              indent=2, ensure_ascii=False)

    os.environ.setdefault("MPLBACKEND", "Agg")
    def _sigterm(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, _sigterm)

    label = f"{v['PERIODE_TEKS']}"
    ns: dict = {"__name__": "__main__", "_PERIODE": {"AKAR": akar, **v}}
    pemantau = Pemantau(ns, p.nama, float(os.environ.get("KABAR_JAM", "2")))
    pemantau.start()
    notifikasi.kirim(f"▶️ mulai: {label}\n{notifikasi.kepala()} | commit {commit}"
                     + ("".join(f"\n⚠️ {w}" for w in peringatan)), diam=True)

    berkas = sorted(glob.glob(os.path.join(DIR_SEL, "sel[0-9][0-9]_*.py")))
    t0, catatan_opsional = time.time(), []
    sel_kini = "-"
    try:
        for f in berkas:
            nomor = int(os.path.basename(f)[3:5])
            if nomor > a.sampai:
                break
            sel_kini = os.path.basename(f)
            pemantau.sel = sel_kini
            print(f"\n\n{'━'*72}\n▶ {sel_kini}   [{datetime.now():%H:%M:%S}]\n{'━'*72}",
                  flush=True)
            try:
                exec(compile(open(f, encoding="utf-8").read(), f, "exec"), ns)
            except Exception:
                if os.path.basename(f) in SEL_OPSIONAL:
                    catatan_opsional.append(f"{sel_kini} gagal (opsional): "
                                            f"{traceback.format_exc().splitlines()[-1]}")
                    print("⚠️  " + catatan_opsional[-1])
                    continue
                raise
            if nomor == 1 and a.hanya_checkpoint:
                ns["DAS_TARGET"] = das_dari_ringkasan(ns["DIR_PRODUK"],
                                                      ns["SLUG_PERIODE"])
                print(f"\n[--hanya-checkpoint] DAS_TARGET = {len(ns['DAS_TARGET'])} DAS "
                      f"yang berhasil di run sebelumnya; semuanya diharapkan "
                      f"dipulihkan dari checkpoint (Sel 7: '0 DAS akan dijalankan')")
            if nomor == 1 and a.produk_ke:
                ns["DIR_PRODUK"] = os.path.expanduser(a.produk_ke)
            if nomor == 7 and ns.get("CKPT_GAGAL"):
                _g = ns["CKPT_GAGAL"]
                catatan_opsional.append(
                    f"{len(_g)} checkpoint gagal dibaca → DAS dijalankan ulang: "
                    + ", ".join(n for n, _ in _g[:5]) + (" …" if len(_g) > 5 else ""))
            if nomor == 7 and ns.get("BERHENTI") is not None and ns["BERHENTI"].is_set():
                notifikasi.kirim(
                    f"⛔ PEMUTUS ARUS — {label}\n"
                    f"{len(ns.get('HASIL', {}))}/{len(ns.get('target', []))} DAS selesai, "
                    f"kegagalan API beruntun. Checkpoint aman. Produk TIDAK dibuat.\n"
                    f"Jalankan ulang nanti: ./mulai_run.sh {p.nama}")
                print("\n⛔ pemutus arus menyala — berhenti sebelum Sel 8")
                return 2
    except KeyboardInterrupt:
        notifikasi.kirim(f"⏹️ dihentikan: {label}\ndi {sel_kini} setelah "
                         f"{(time.time()-t0)/60:.0f} menit")
        print("\n⏹️ dihentikan"); return 130
    except BaseException as e:
        ekor = "\n".join(traceback.format_exc().strip().splitlines()[-8:])
        notifikasi.kirim(f"❌ GAGAL: {label}\ndi {sel_kini} setelah "
                         f"{(time.time()-t0)/60:.0f} menit\n{type(e).__name__}: "
                         f"{str(e)[:300]}\n\n{ekor}")
        traceback.print_exc()
        return 1
    finally:
        pemantau.henti()

    durasi = (time.time() - t0) / 3600
    n_ok, n_tg = len(ns.get("HASIL", {}) or {}), len(ns.get("target", []) or [])
    n_gg = len(ns.get("GAGAL", []) or [])
    f_zip = ns.get("f_zip")
    pesan = (f"✅ SELESAI: {label}\n"
             f"DAS {n_ok}/{n_tg} berhasil, {n_gg} gagal | {durasi:.1f} jam\n"
             + (f"📦 {os.path.relpath(f_zip, akar)}" if f_zip else
                f"(berhenti setelah Sel {a.sampai})")
             + "".join(f"\n⚠️ {c}" for c in catatan_opsional))
    notifikasi.kirim(pesan)
    print("\n" + pesan)
    return 0


if __name__ == "__main__":
    sys.exit(main())
