# Migrasi Colab → VM: apa yang berubah

Sumber: `ECMWF_X_PDCHT_VERSION_(FASTFLOOD).ipynb`, versi 19 November 2026.
Bukti lengkap: `python alat/banding_notebook.py <notebook.ipynb> -v`.

## Perubahan di dalam sel (bertanda `[VM]`)

| Sel | Perubahan | Alasan |
|---|---|---|
| 1 | `AKAR` dari `.env` (mount rclone) | tidak ada `/content/drive` |
| 1 | `TANGGAL`, `PERIODE_TEKS`, `SLUG_PERIODE`, `TAG_PDCHT`, `GDB_PDCHT`, `LAYER_PDCHT` dari `--periode` | enam nilai saling terkait yang dulu diketik tangan; satu terlewat = run salah tanpa galat |
| 1 | `API_KEY` hanya dari `FASTFLOOD_API_KEY` di `.env` | Colab Secrets tidak ada |
| 2 | `!pip install` dan `drive.mount()` dihapus | `requirements.txt`; mount oleh `mulai_run.sh` |
| 6 | Unggahan raster hujan lewat **rclone** (`copyto` → `link` → `deletefile`), bukan `google.colab.auth` + `googleapiclient` | memakai token rclone terenkripsi yang sama; tidak ada kredensial Google kedua di server |
| 7 | `nd = futur[fu].` → `nd = futur[fu]` | **salah ketik di notebook 19 Nov — SyntaxError, Sel 7 tidak bisa jalan** |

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

```bash
./mulai_run.sh 2026-11-II --paksa --produk-ke ~/drive/output/uji_vm_dasII
# setelah notifikasi selesai:
.venv/bin/python alat/uji_kesetaraan.py ~/drive/output/produk \
    ~/drive/output/uji_vm_dasII 20261111_20261120
```

Kriteria (ringkasan §10): DAS target identik, hari terpilih identik, status kecamatan identik
≥ 99%, total genangan ±1%. Selisih apa pun di luar itu dijelaskan dulu, bukan ditoleransi.

Perkiraan durasi: DAS yang berhasil di Colab dipulihkan dari checkpoint (cepat); ±172 DAS yang
gagal di Colab **diulang** karena kegagalan tidak di-checkpoint — ±3–4 jam panggilan API, dan
sebagian besar akan gagal lagi akibat bug DEM FastFlood. Itu wajar dan justru ikut menguji
jalur unggahan rclone.
