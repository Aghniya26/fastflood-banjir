#!/usr/bin/env python3
"""Penjalan pipeline peringatan dini banjir — pengganti "Run all" di Colab.

Sel 1–11 dijalankan berurutan di SATU ruang nama, persis seperti notebook,
jadi kode di sel/ tetap kode notebook apa adanya. Yang ditambahkan di sini
hanya hal di luar sel:

  · sasaran (TAHUN_BULAN + DASARIAN) diturunkan dari SATU masukan --periode;
    label dan tag cache tetap lahir di Sel 3 dari hari yang dirakit
  · pemeriksaan awal sebelum apa pun dijalankan (data lokal, arsip BMKG
    menutupi setiap hari sasaran, kunci, rclone)
  · notifikasi Telegram: mulai, kabar berkala, selesai, gagal, pemutus arus
  · produk diunggah ke Drive (PRODUK_DRIVE, bawaan output/produk_vm) supaya
    tidak menimpa produk Colab

Contoh:
  python jalankan.py --cek-saja                     # periksa dasarian berikutnya
  python jalankan.py --periode 2026-12-II           # jalankan
  python jalankan.py --periode 2026-12-II --sampai 5    # Sel 1–5 saja: jumlah DAS terpicu
  python jalankan.py --periode 2026-12-II --das "CILIWUNG,CISADANE #1" --produk-ke /data/uji
                                                    # uji beberapa DAS saja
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
                            cakupan_bmkg, Periode)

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


def cek_awal(p: Periode, akar: str, dir_bmkg: str, paksa: bool,
             butuh_rclone: bool) -> tuple[dict, list[str], dict]:
    """Kembalikan (nilai Sel 1, peringatan, peta hari→berkas). Melempar
    GagalCek bila run PASTI salah atau gagal — lebih baik berhenti di detik
    pertama daripada di jam ketiga."""
    peringatan: list[str] = []

    # 1 — periode: prakiraan BMKG dibuat SEBELUM dasarian mulai, jadi yang
    #     wajar adalah dasarian berjalan atau dasarian berikutnya.
    berjalan = dari_tanggal(date.today())
    if p not in (berjalan, berjalan.berikutnya):
        pesan = (f"{p} bukan dasarian berjalan ({berjalan}) atau berikutnya "
                 f"({berjalan.berikutnya}). Kalau lupa mengganti periode, run ini "
                 f"memakai hujan yang salah.")
        if not paksa:
            raise GagalCek(pesan + " Tambahkan --paksa bila memang disengaja "
                                   "(mis. uji / run ulang arsip).")
        peringatan.append(pesan + " (--paksa)")

    # 2 — data lokal
    if not os.path.isdir(akar):
        raise GagalCek(f"AKAR tidak ada: {akar}")
    for sub in ("shp", "cache/ckpt"):
        if not os.path.isdir(os.path.join(akar, sub)):
            raise GagalCek(f"{akar}/{sub} tidak ada — salinan data minimum belum lengkap")
    if akar.rstrip("/").endswith("/drive") and not os.path.ismount(akar):
        raise GagalCek(f"{akar} tampak seperti titik mount Drive tetapi tidak ter-mount")

    # 3 — arsip BMKG menutupi setiap hari sasaran (dari nama berkas)
    if not os.path.isdir(dir_bmkg):
        raise GagalCek(f"arsip BMKG tidak ada: {dir_bmkg} (BMKG_ARSIP di .env)")
    kurang, peta, tolak = cakupan_bmkg(p, dir_bmkg)
    for t in tolak:
        peringatan.append(f"arsip BMKG: berkas diabaikan — {t}")
    if kurang:
        raise GagalCek(
            f"arsip BMKG tidak menutupi {len(kurang)} hari sasaran {p}: "
            f"{', '.join(h.strftime('%d %b') for h in kurang)}\n"
            f"   → letakkan di {dir_bmkg} terbitan DFTP1D_R<R> yang memuat hari itu "
            f"(hari h termuat bila R+1 ≤ h ≤ R+10; mis. hari {kurang[0]:%d %b} ada di "
            f"R={date.fromordinal(kurang[0].toordinal()-1):%Y%m%d} … "
            f"R={date.fromordinal(kurang[0].toordinal()-10):%Y%m%d})")

    # 4 — kunci & rahasia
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

    # 5 — ruang disk data
    bebas = shutil.disk_usage(akar).free / 2**30
    if bebas < 20:
        peringatan.append(f"ruang disk data tinggal {bebas:.0f} GB")

    return nilai_sel1(p, akar, dir_bmkg), peringatan, peta


def ringkas(p: Periode, v: dict, peta: dict) -> str:
    berkas = sorted({b for fs in peta.values() for b in fs})
    return "\n".join([
        f"  periode      : {p}   →  {p.PERIODE_TEKS}",
        f"  sasaran Sel 1: TAHUN_BULAN={v['TAHUN_BULAN']} DASARIAN={v['DASARIAN']} "
        f"({len(peta)} hari)",
        f"  AKAR         : {v['AKAR']}",
        f"  arsip BMKG   : {v['DIR_BMKG']} — {len(berkas)} berkas kandidat menutupi "
        f"semua hari (Sel 3 memilih rakitannya)",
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


def unggah_produk(dir_produk: str, slug: str) -> str:
    """Salin produk periode ini ke Drive. Kembalikan '' bila berhasil,
    selain itu pesan galat (tidak pernah melempar — produk lokal tetap ada)."""
    tujuan = (f"{os.environ.get('RCLONE_REMOTE', 'gdrive')}:"
              f"{os.environ.get('PRODUK_DRIVE', 'output/produk_vm')}")
    try:
        r = subprocess.run(["rclone", "copy", dir_produk, tujuan,
                            "--include", f"*{slug}*", "--include", f"shp_{slug}/**"],
                           capture_output=True, text=True, timeout=3600,
                           stdin=subprocess.DEVNULL)
        return "" if r.returncode == 0 else r.stderr.strip()[-200:]
    except Exception as e:
        return f"{type(e).__name__}: {e}"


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
    ap.add_argument("--periode", help="mis. 2026-12-II (bawaan: dasarian BERIKUTNYA)")
    ap.add_argument("--cek-saja", action="store_true", help="hanya pemeriksaan awal")
    ap.add_argument("--paksa", action="store_true",
                    help="izinkan periode selain dasarian berjalan/berikutnya")
    ap.add_argument("--ya", action="store_true", help="tanpa konfirmasi")
    ap.add_argument("--sampai", type=int, default=11, help="berhenti setelah Sel N")
    ap.add_argument("--das", help="jalankan DAS ini saja: 'A,B,C' atau @berkas.txt "
                                  "(satu nama per baris). Melewati seleksi pemicu "
                                  "Sel 5 — untuk uji, bukan produk resmi")
    ap.add_argument("--produk-ke", help="ganti DIR_PRODUK (uji, supaya produk utama "
                                        "tidak tertimpa); produk TIDAK diunggah")
    ap.add_argument("--hanya-checkpoint", action="store_true",
                    help="target = DAS yang BERHASIL di run sebelumnya "
                         "(ringkasan_das_<SLUG>.csv), semua dari checkpoint -> tanpa "
                         "panggilan FastFlood. Wajib --produk-ke")
    ap.add_argument("--tanpa-unggah", action="store_true",
                    help="jangan salin produk ke Drive")
    ap.add_argument("--tanpa-notif", action="store_true")
    a = ap.parse_args()

    muat_env(os.path.join(AKAR_REPO, ".env"))
    if a.tanpa_notif:
        os.environ.pop("TELEGRAM_TOKEN", None)
    akar = os.path.expanduser(os.environ.get("AKAR", "/data/fastflood"))
    dir_bmkg = os.path.expanduser(os.environ.get("BMKG_ARSIP") or os.path.join(akar, "nc"))
    if a.hanya_checkpoint and not a.produk_ke:
        print("\n❌ --hanya-checkpoint wajib disertai --produk-ke, supaya produk "
              "run sebelumnya (pembanding) tidak tertimpa\n"); return 3
    if a.hanya_checkpoint and a.das:
        print("\n❌ --hanya-checkpoint dan --das tidak bisa dipakai bersamaan\n"); return 3
    das_pilih = None
    if a.das:
        if a.das.startswith("@"):
            das_pilih = [b.strip() for b in open(a.das[1:], encoding="utf-8") if b.strip()]
        else:
            das_pilih = [d.strip() for d in a.das.split(",") if d.strip()]
    try:
        p = urai(a.periode) if a.periode else dari_tanggal(date.today()).berikutnya
    except ValueError as e:
        print(f"\n❌ {e}\n"); return 3

    try:
        v, peringatan, peta = cek_awal(p, akar, dir_bmkg, a.paksa,
                                       butuh_rclone=a.sampai >= 6 or not a.tanpa_unggah)
    except GagalCek as e:
        print(f"\n❌ PEMERIKSAAN AWAL GAGAL\n   {e}\n")
        return 3

    print("\n══ pemeriksaan awal: lolos ══")
    print(ringkas(p, v, peta))
    if a.produk_ke:
        print(f"  DIR_PRODUK   : {a.produk_ke}   (dialihkan, produk tidak diunggah)")
    if das_pilih:
        print(f"  DAS          : {len(das_pilih)} saja — {', '.join(das_pilih[:5])}"
              + (" …" if len(das_pilih) > 5 else ""))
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

    try:
        commit = subprocess.run(["git", "-C", AKAR_REPO, "rev-parse", "--short", "HEAD"],
                                capture_output=True, text=True).stdout.strip()
    except Exception:
        commit = "?"
    cap = datetime.now().strftime("%Y%m%d_%H%M")
    json.dump({"periode": p.nama, **v, "produk_ke": a.produk_ke, "das": das_pilih,
               "commit": commit, "mulai": cap, "peringatan": peringatan},
              open(os.path.join(DIR_LOG, f"konfigurasi_{p.SLUG_PERIODE}_{cap}.json"), "w"),
              indent=2, ensure_ascii=False, default=str)

    os.environ.setdefault("MPLBACKEND", "Agg")
    ns: dict = {"__name__": "__main__", "_PERIODE": v}

    # [VM] SIGTERM (kill) dulu hanya melempar KeyboardInterrupt di utas utama,
    #      sementara ThreadPoolExecutor Sel 7 menunggu SELURUH antrean selesai —
    #      run terus memanggil API berjam-jam. Kini BERHENTI dinyalakan dulu:
    #      kerja_das() memeriksanya di awal, jadi antrean habis dalam hitungan
    #      detik dan hanya DAS yang sedang berjalan yang ditunggu. Sinyal kedua
    #      = keluar paksa.
    _sinyal = [0]
    def _hentikan(signum, _frame):
        _sinyal[0] += 1
        if _sinyal[0] > 1:
            print("\n⏹️ sinyal kedua — keluar paksa", flush=True)
            os._exit(130)
        b = ns.get("BERHENTI")
        if b is not None:
            b.set()
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, _hentikan)
    signal.signal(signal.SIGINT, _hentikan)

    label = p.PERIODE_TEKS
    pemantau = Pemantau(ns, p.nama, float(os.environ.get("KABAR_JAM", "2")))
    pemantau.start()
    notifikasi.kirim(f"▶️ mulai: {label}\n{notifikasi.kepala()} | commit {commit}"
                     + (f"\nDAS dipilih: {len(das_pilih)}" if das_pilih else "")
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
            if nomor == 1:
                ns["_DIR_PRODUK_ASAL"] = ns["DIR_PRODUK"]
                if a.produk_ke:
                    ns["DIR_PRODUK"] = os.path.expanduser(a.produk_ke)
            if nomor == 3:
                # label & SLUG lahir di Sel 3 — dari sini label notifikasi ikut data
                label = ns.get("PERIODE_TEKS", label)
                pemantau.label = label
                if ns.get("SLUG_PERIODE") != p.SLUG_PERIODE:
                    print(f"⚠️  SLUG Sel 3 {ns.get('SLUG_PERIODE')} ≠ periode {p.SLUG_PERIODE}")
                if a.hanya_checkpoint:
                    ns["DAS_TARGET"] = das_dari_ringkasan(ns["_DIR_PRODUK_ASAL"],
                                                          ns["SLUG_PERIODE"])
                    print(f"\n[--hanya-checkpoint] DAS_TARGET = {len(ns['DAS_TARGET'])} "
                          f"DAS yang berhasil di run sebelumnya")
                if das_pilih:
                    ns["DAS_TARGET"] = das_pilih
                    print(f"\n[--das] DAS_TARGET = {len(das_pilih)} DAS")
            if nomor == 5 and (das_pilih or a.hanya_checkpoint):
                # nama salah ketik baru ketahuan di Sel 7 (KeyError per DAS) —
                # tangkap di sini, sebelum ada panggilan API
                _asing = [n for n in ns["target"] if n not in ns["GEOM_CAL"].index]
                if _asing:
                    raise RuntimeError(f"{len(_asing)} nama DAS tidak dikenal: "
                                       + ", ".join(_asing[:10]))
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

    # produk → Drive (hanya run penuh ke DIR_PRODUK utama)
    f_zip = ns.get("f_zip")
    if f_zip and not a.produk_ke and not a.tanpa_unggah:
        print("\nmengunggah produk ke Drive…", flush=True)
        galat = unggah_produk(ns["DIR_PRODUK"], ns["SLUG_PERIODE"])
        catatan_opsional.append(
            f"produk diunggah ke {os.environ.get('PRODUK_DRIVE', 'output/produk_vm')}"
            if not galat else f"unggah produk GAGAL — produk lokal tetap ada: {galat}")

    durasi = (time.time() - t0) / 3600
    n_ok, n_tg = len(ns.get("HASIL", {}) or {}), len(ns.get("target", []) or [])
    n_gg = len(ns.get("GAGAL", []) or [])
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
