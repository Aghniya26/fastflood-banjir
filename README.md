# fastflood-banjir

Sistem peringatan dini potensi banjir **per kecamatan, seluruh Indonesia, per dasarian**.
Alur: prakiraan hujan ECMWF → pilih DAS (tiga gerbang pemicu) → model FastFlood per DAS →
status kecamatan (NORMAL/WASPADA/SIAGA/AWAS) dan poligon genangan.

Berjalan di VM `bhlkvm` (Ubuntu 26.04, server kantor BHLK). Data dan keluaran tetap di
Google Drive, di-mount rclone ke `~/drive`.

## Menjalankan satu dasarian

1. **Unggah PDCHT** terbitan dasarian sebelumnya ke Drive `shp/pdcht/`, nama baku
   `PDCHT_Kab_<YYYYMM>das<n>_final.gdb` (mis. untuk Dasarian I Desember 2026:
   `PDCHT_Kab_202611das3_final.gdb`). Nama lain tetap dikenali selama memuat kode
   terbitnya dan hanya ada satu kandidat.
2. Nyalakan VM, lalu dari laptop:
   ```bash
   ssh bhlkit@192.168.193.209
   cd ~/fastflood && git pull
   ./mulai_run.sh                 # dasarian berjalan, otomatis dari tanggal hari ini
   ```
3. Masukkan password rclone, **baca ringkasan periode**, ketik `y`.
4. Tutup SSH. Kabar masuk ke Telegram: mulai → tiap 2 jam → selesai / gagal.

**Tidak ada lagi yang diketik di kode tiap dasarian.** Enam nilai yang dulu diubah tangan
di Sel 1 (`TANGGAL`, `PERIODE_TEKS`, `SLUG_PERIODE`, `TAG_PDCHT`, `GDB_PDCHT`,
`LAYER_PDCHT`) diturunkan dari satu periode oleh `banjir/periode.py`.

### Pengaman sebelum run

`jalankan.py` menolak jalan — di detik pertama, bukan di jam ketiga — bila:

| Kondisi | Alasan |
|---|---|
| periode bukan dasarian berjalan (tanpa `--paksa`) | tanda lupa mengganti periode |
| periode dimulai setelah hari ini | siklus ECMWF belum terbit |
| `~/drive` bukan titik mount | tulisan jatuh diam-diam ke disk VM |
| password rclone salah / token dicabut | unggahan raster hujan pasti gagal |
| PDCHT terbitan yang benar tidak ada, layer atau kolom `KATEGORI_INDEX` hilang | Sel 4 gagal setelah unduh ECMWF |
| `FASTFLOOD_API_KEY` kosong | |

### Opsi lain

```bash
./mulai_run.sh 2026-12-I                    # periode tertentu
./mulai_run.sh 2026-12-I --sampai 5         # berhenti setelah Sel 5 (cek target DAS)
./mulai_run.sh 2026-11-III --paksa --hanya-checkpoint --produk-ke ~/drive/output/uji
                                            # ulang produk dari checkpoint, tanpa API
.venv/bin/python jalankan.py --cek-saja     # pemeriksaan awal saja, tanpa mount
```

## Struktur

```
jalankan.py            penjalan Sel 1–11 dalam satu ruang nama (= "Run all" Colab)
mulai_run.sh           password rclone → mount → cek → konfirmasi → latar belakang
banjir/periode.py      turunan parameter per-dasarian
banjir/notifikasi.py   Telegram
sel/selNN_*.py         kode notebook APA ADANYA; perubahan ditandai [VM]
alat/banding_notebook.py   bukti: diff sel/ vs notebook Colab
alat/uji_kesetaraan.py     bandingkan produk Colab vs VM (kriteria §10)
tests/                 uji periode (nilai acuan dari Sel 1 notebook)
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
