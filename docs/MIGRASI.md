# Migrasi Colab → VM: apa yang berubah

## Versi BMKG (10 Des 2026) — berlaku sekarang

Sumber: `notebook/fastflood_colab.ipynb` (versi BMKG, disinkronkan dari Colab).
Bukti: `python alat/banding_notebook.py notebook/fastflood_colab.ipynb -v` — yang berbeda
hanya baris `[VM]`; Sel 3, 4, 5, 8, 9, 10 identik.

| Sel | Perubahan `[VM]` | Alasan |
|---|---|---|
| 1 | `AKAR`, `DIR_BMKG`, `TAHUN_BULAN`, `DASARIAN` dari `--periode` + `.env`; `BERKAS_BMKG=None`, `TGL_MULAI/SELESAI=None` | label & tag cache tetap lahir di Sel 3 dari hari yang dirakit |
| 1 | `API_KEY` hanya dari `FASTFLOOD_API_KEY` | Colab Secrets tidak ada |
| 2 | `!pip install` dan `drive.mount()` dihapus | `requirements.txt`; data lokal |
| 6 | Unggahan raster hujan lewat rclone (sama dengan versi ECMWF) | lihat di bawah |
| 6, 11 | `channel.geojson` dibaca **per fitur** (`baca_channel`), garis 1-titik dibuang dan dicatat | **B2 — juga terjadi di Colab**: sejak ±1 Des sebagian `channel.geojson` FastFlood memuat LineString 1 titik → `GEOSException: point array must contain 0 or >1 elements` → seluruh berkas gagal dibaca → topeng sungai kosong → genangan & status bias naik. Di Colab Das I Des: 12/15 DAS sampel gagal |
| 7 | Nama raster hujan memuat sidik periode BMKG (`TAG_PERIODE`) + metode resample | tanpa itu raster dasarian lain dipakai ulang dari cache |
| 7 | Checkpoint gagal baca dicoba 3× lalu dicatat (`CKPT_GAGAL`) | sama dengan versi ECMWF |

Di luar sel (`jalankan.py`): pemeriksaan cakupan arsip BMKG dari nama berkas, `--das`,
unggah produk ke `PRODUK_DRIVE`, dan SIGTERM yang benar-benar menghentikan antrean Sel 7
(dulu `kill` menunggu SELURUH antrean DAS selesai karena `ThreadPoolExecutor` menunggu
di `__exit__`).

**Sel 6, 7 dan 11 notebook perlu tambalan yang sama untuk B2 dan nama raster** supaya Colab dan VM
setara — dikirim terpisah dan disimpan dari Colab ke cabang yang sama.

---

## Versi ECMWF (19 Nov 2026) — arsip

Sumber: `ECMWF_X_PDCHT_VERSION_(FASTFLOOD).ipynb`, versi 19 November 2026.
Bukti lengkap: `python alat/banding_notebook.py <notebook.ipynb> -v`.

**Dicocokkan dengan notebook yang benar-benar menjalankan Dasarian III November**
(`... Versi Das III Nov.ipynb`, 1 Des 2026):

- Sel 2–6 dan 8–11: identik.
- Sel 1: beda hanya pada enam nilai per-dasarian — dan keenamnya **sama persis** dengan
  turunan `--periode 2026-11-III` (diuji di `tests/test_periode.py`).
- Sel 7: salah ketik `futur[fu].` sudah diperbaiki di Colab, sama dengan repo. Satu beda
  kosmetik: pesan galat `cetakan DEM gagal (...` di Colab kehilangan kurung tutup; repo
  mempertahankan versi berkurung. Hanya teks kolom `sebab`, tidak memengaruhi hasil.
- Sel tambahan di notebook itu **tidak** dimigrasikan karena bukan bagian alur utama:
  cek versi pustaka, AUDIT alur sungai, DIAGNOSA genangan dangkal, unduh/peta hujan
  ECMWF mandiri, uji FABDEM, dan Sel 3b (peta hujan terbasah). Bisa ditambahkan ke
  `alat/` bila dibutuhkan.

## Perubahan di dalam sel (bertanda `[VM]`)

| Sel | Perubahan | Alasan |
|---|---|---|
| 1 | `AKAR` dari `.env` (mount rclone) | tidak ada `/content/drive` |
| 1 | `TANGGAL`, `PERIODE_TEKS`, `SLUG_PERIODE`, `TAG_PDCHT`, `GDB_PDCHT`, `LAYER_PDCHT` dari `--periode` | enam nilai saling terkait yang dulu diketik tangan; satu terlewat = run salah tanpa galat |
| 1 | `API_KEY` hanya dari `FASTFLOOD_API_KEY` di `.env` | Colab Secrets tidak ada |
| 2 | `!pip install` dan `drive.mount()` dihapus | `requirements.txt`; mount oleh `mulai_run.sh` |
| 6 | Unggahan raster hujan lewat **rclone** (`copyto` → `link` → `deletefile`), bukan `google.colab.auth` + `googleapiclient` | memakai token rclone terenkripsi yang sama; tidak ada kredensial Google kedua di server |
| 7 | `nd = futur[fu].` → `nd = futur[fu]` | **salah ketik di notebook 19 Nov — SyntaxError, Sel 7 tidak bisa jalan** |
| 7 | Checkpoint yang gagal dibaca dicoba 3×, lalu dicatat (`CKPT_GAGAL`) dan dikabarkan lewat Telegram — dulu `except: pass` | gangguan baca rclone sesaat: di uji Das III, `hp_SUNGAI_PETUNG_*` (ada sejak 24 Nov) tidak termuat tanpa pesan apa pun. Pada run normal DAS seperti ini dijalankan ulang lewat API |
| 7 | Nama raster hujan `rain_*.tif` kini memuat siklus ECMWF dan metode resample (`…_2026120100_bil.tif`) | **bug yang juga ada di Colab**: nama lama hanya DAS + hari ke- + res + bbox, sehingga raster dasarian lama dipakai ulang (`⏭️ raster hujan dari cache`) dan FastFlood menerima hujan periode lain. Di output Colab Das III: 19 DAS memakai raster dari cache |

Sel 3, 4, 5, 8, 9, 10, 11: **tidak berubah satu baris pun.**

### Detail Sel 6

- Folder `_ff_raster_tmp` sekarang **di dalam** `Peringatan_Dini_Banjir_Data` (remote rclone
  dikunci ke folder itu), bukan di root My Drive. Folder `_ff_raster_tmp` lama di root My Drive
  adalah milik Colab dan tidak lagi dipakai — sapu isinya sekali secara manual.
- Nama berkas diberi awalan acak 8 karakter: rclone bekerja per path, jadi dua unggahan bernama
  sama akan saling menimpa. Drive API (Colab) mengizinkan nama kembar.
- Hapus permanen (`--drive-use-trash=false`), setara `files().delete()`.
- Verifikasi unduh-balik (`content-type` + ukuran persis) **tidak disentuh**.

## Perubahan di luar sel (`jalankan.py`)

- Sel dijalankan dalam satu ruang nama, berurutan — setara "Run all".
- **Pemutus arus menyala di Sel 7 → berhenti sebelum Sel 8**, kirim notifikasi. Di Colab Anda
  melihat pesannya dan tidak melanjutkan; di VM tidak ada yang melihat, jadi berhenti adalah
  padanan yang aman (produk parsial tidak dibuat).
- Sel 11 (tinjauan HTML) opsional: gagal di sana hanya menjadi peringatan.
- `--produk-ke` mengganti `DIR_PRODUK` setelah Sel 1 — untuk uji kesetaraan supaya produk Colab
  tidak tertimpa. Cache dan checkpoint tetap yang sama.

## Catatan turunan periode

- `PERIODE_TEKS` dan `SLUG_PERIODE` dasarian III memakai **akhir bulan kalender**
  (21–30, 21–31, 21–28/29). Prakiraan tetap `N_HARI = 10` hari dari tanggal 21, jadi pada bulan
  31 hari tanggal 31 tidak tercakup, dan pada Februari prakiraan melewati akhir bulan. Perilaku
  ini sama dengan notebook; hanya labelnya kini konsisten.
- PDCHT dasarian **penerbitan** = satu dasarian sebelum yang diprakirakan
  (Dasarian I Desember ← `202611das3`).

## Uji kesetaraan (wajib sebelum operasional)

Acuan: **Dasarian III November 2026** — dasarian terakhir yang dijalankan di Colab dengan
kode yang terbukti sama dengan repo. Run penuh Das III di Colab memakan >24 jam, hampir
seluruhnya untuk DAS yang gagal dan dicoba ulang. Karena itu uji dipecah tiga, masing-masing
menguji bagian yang berbeda:

| Tahap | Menguji | Waktu |
|---|---|---|
| 1. `--sampai 5` | Sel 1–5: mount, ECMWF, checkpoint, tiga gerbang pemicu | ±10 menit |
| 2. `--hanya-checkpoint` | Sel 7–10: pemulihan checkpoint, rekap, shapefile, zip | ±1 jam (perkiraan) |
| 3. uji unggahan + run Das I Des | Sel 6–7 jalur API: unggah raster via rclone, FastFlood | run operasional |

```bash
# Tahap 1 — tabel pemicu kecamatan harus IDENTIK dengan Colab
./mulai_run.sh 2026-11-III --paksa --produk-ke ~/drive/output/uji_vm_dasIII --sampai 5

# Tahap 2 — target = DAS yang berhasil di Colab, semua dari checkpoint, tanpa API
./mulai_run.sh 2026-11-III --paksa --hanya-checkpoint --produk-ke ~/drive/output/uji_vm_dasIII
.venv/bin/python alat/uji_kesetaraan.py ~/drive/output/produk \
    ~/drive/output/uji_vm_dasIII 20261121_20261130 --hanya-checkpoint
```

Di log Tahap 2, Sel 7 harus mencetak `0 DAS akan dijalankan`. Kalau ada DAS yang dijalankan,
berarti checkpoint-nya tidak ditemukan — catat namanya.

Kriteria (ringkasan §10): himpunan DAS identik, hari terpilih identik, status kecamatan identik
≥ 99%, total genangan ±1%. Selisih apa pun di luar itu dijelaskan dulu, bukan ditoleransi.

Yang **tidak** diuji Tahap 1–2: jalur API (unggahan raster lewat rclone dan panggilan
FastFlood). Itu diuji dengan skrip unggahan singkat lalu run Das I Desember — periksa di log
bahwa setiap DAS mencetak `✓ raster dipakai` dan tidak ada `🚨 infiltrasi aktual 0`.
