# fastflood-banjir

Sistem peringatan dini potensi banjir **per kecamatan, seluruh Indonesia, per dasarian**.
Alur: prakiraan hujan harian BMKG (DFTP1D) → pilih DAS (satu pemicu: hujan sel maksimum
≥ 50 mm/24 jam per kecamatan) → model FastFlood per DAS → status kecamatan
(NORMAL/WASPADA/SIAGA/AWAS) dan poligon genangan.

Berjalan di VM `bhlk-vm` (server kantor BHLK). Data kerja disalin ke disk data lokal
`/data/fastflood`; raster hujan dan produk diunggah ke Google Drive lewat rclone.

## Menjalankan satu dasarian

1. **Letakkan berkas BMKG** `DFTP1D_R<YYYYMMDD>000000_T<…>000000.nc` yang memuat setiap
   hari sasaran di `/data/fastflood/nc` (lihat `docs/BMKG.md`). Dasarian II Desember
   (11–20) cukup satu berkas R=20261210; dasarian III 11 hari butuh dua terbitan.
2. Dari laptop:
   ```bash
   ssh bhlkit@192.168.193.209
   cd ~/fastflood && git pull
   ./mulai_run.sh                 # dasarian BERIKUTNYA, otomatis dari tanggal hari ini
   ```
3. Masukkan password rclone, **baca ringkasan periode**, ketik `y`.
4. Tutup SSH. Kabar masuk ke Telegram: mulai → tiap 2 jam → selesai / gagal.
   Produk diunggah ke Drive `output/produk_vm/` (`PRODUK_DRIVE` di `.env`).

Sasaran (`TAHUN_BULAN`, `DASARIAN`) diturunkan dari satu `--periode` oleh
`banjir/periode.py`; label dan tag cache lahir di Sel 3 dari hari yang benar-benar dirakit.

### Pengaman sebelum run

`jalankan.py` menolak jalan — di detik pertama, bukan di jam ketiga — bila:

| Kondisi | Alasan |
|---|---|
| periode bukan dasarian berjalan atau berikutnya (tanpa `--paksa`) | tanda lupa mengganti periode |
| arsip BMKG tidak memuat salah satu hari sasaran | Sel 3 pasti gagal; berkas < 1 MB (mis. halaman 403) diabaikan |
| `AKAR`, `shp/` atau `cache/ckpt/` tidak ada | salinan data belum lengkap |
| password rclone salah / token dicabut | unggahan raster hujan pasti gagal |
| `FASTFLOOD_API_KEY` kosong | |

### Opsi lain

```bash
./mulai_run.sh 2026-12-II                   # periode tertentu
./mulai_run.sh 2026-12-II --sampai 5        # berhenti setelah Sel 5: berapa DAS terpicu
./mulai_run.sh 2026-12-II --das @uji.txt --produk-ke /data/uji
                                            # DAS tertentu saja (uji; melewati pemicu)
./mulai_run.sh 2026-11-III --paksa --hanya-checkpoint --produk-ke /data/uji
                                            # ulang produk dari checkpoint, tanpa API
.venv/bin/python jalankan.py --cek-saja     # pemeriksaan awal saja
kill <PID>                                  # berhenti rapi: antrean DAS dibatalkan,
                                            # yang sedang jalan diselesaikan; kill kedua = paksa
```

## Struktur

```
jalankan.py            penjalan Sel 1–11 dalam satu ruang nama (= "Run all" Colab)
mulai_run.sh           password rclone → cek → konfirmasi → latar belakang
banjir/periode.py      sasaran per-dasarian + cakupan arsip BMKG
banjir/notifikasi.py   Telegram
sel/selNN_*.py         kode notebook APA ADANYA; perubahan ditandai [VM]
alat/banding_notebook.py   bukti: diff sel/ vs notebook Colab
alat/uji_kesetaraan.py     bandingkan produk Colab vs VM (kriteria §10)
alat/unduh_bmkg.py         pengunduh/verifikasi arsip BMKG (lihat docs/BMKG.md)
tests/                 uji periode dan cakupan arsip BMKG
```

## Prinsip

- `sel/` adalah kode notebook **apa adanya**. Perbaikan logika baru dikerjakan setelah
  **uji kesetaraan** dengan Dasarian III November 2026 lolos. Lihat `docs/MIGRASI.md`.
- Rahasia (kunci API, token, password rclone) **tidak pernah** masuk repo.
- Mengubah parameter tetap (resolusi, ambang, saklar) → edit `sel/sel01_parameter.py`
  lewat commit, supaya setiap perubahan tercatat.

## Persiapan sekali di VM

```bash
cd ~/fastflood
[ -f .env ] || cp .env.example .env         # JANGAN timpa .env yang sudah terisi
chmod 600 .env                              # lalu isi nilainya
uv pip install -r requirements.txt
chmod +x mulai_run.sh
```
