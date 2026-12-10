# Arsip prakiraan harian BMKG

Notebook versi BMKG (`notebook/fastflood_colab.ipynb`, Sel 3) merakit hujan dasarian dari berkas
`DFTP1D_R<YYYYMMDD>000000_T<YYYYMMDD+10>000000.nc` (base time 00Z, 10 hari, hari 1 = R+1, `tp` mm/24 jam).

**BMKG menghapus berkas dari server setelah ±2 hari.** Dasarian III dirakit dari R=20 ditambah
tambalan R=21, jadi satu terbitan yang terlewat = dasarian yang tidak bisa dirakit lagi.

Sumber: `https://cuaca.bmkg.go.id/data/public/kemen-pu/<nama berkas>`. Berkas `DFTP3H_*`
(3-jaman, 7 hari) **tidak** dipakai.

## Keadaan sekarang (10 Des 2026): arsip diisi MANUAL

Server BMKG berada di balik Cloudflare yang menolak permintaan non-peramban (HTTP 403,
badan JSON 39 byte), termasuk `alat/unduh_bmkg.py` dan `curl` biasa dari VM. Mengakali
penolakan itu dengan menyamar sebagai peramban di cron **tidak** dilakukan: itu melewati
kontrol akses milik BMKG. Pilihan yang sah, menunggu keputusan:

1. minta BMKG jalur resmi (FTP / whitelist IP kantor) → `unduh_bmkg.py` dipakai apa adanya
   (`BMKG_URL_DASAR` di `.env`), baru kemudian cron dipasang;
2. ambil dari riwayat unduhan otomatis di host Windows
   (`…\bmkg-history\HARIAN_10HARI\<tanggal_JJMM>\`) lewat berbagi berkas.

Sampai itu: unduh berkas lewat peramban, salin ke `/data/fastflood/nc`, lalu periksa:

```bash
cd ~/fastflood
.venv/bin/python alat/unduh_bmkg.py --cek-saja   # TIDAK menyentuh jaringan: verifikasi isi
                                                 # berkas R hari ini s.d. 2 hari ke belakang
.venv/bin/python jalankan.py --periode 2026-12-II --cek-saja
                                                 # apakah setiap hari sasaran termuat
```

**Jangan pasang cron `unduh_bmkg.py` dulu** — setiap jalan hanya akan mencatat 403.

## Perilaku `unduh_bmkg.py` (bila jalur resmi tersedia)

| Keadaan | Hasil |
|---|---|
| berkas sudah ada di arsip dan sah | `ada`, tidak diunduh ulang |
| berhasil diunduh dan lolos verifikasi | `baru` |
| server 404 | `belum-terbit` |
| gagal unduh / gagal verifikasi | `gagal: …`; berkas buruk disimpan sebagai `.ditolak`, tidak pernah menimpa berkas sah |

Verifikasi: bisa dibuka, ada `tp(time, latitude, longitude)`, satuan `mm`, 10 langkah,
hari terakhir = T.

Telegram dikirim bila ada `gagal`, bila R hari ini belum terbit setelah pukul 12.00 WIB, atau bila
R kemarin sudah tidak ada di server (berarti hilang sebelum sempat diunduh).

## Batasan

- **Tidak mengunggah ke Drive.** Password rclone sengaja tidak disimpan di disk (lihat
  `.env.example`). Colab masih memakai unggahan manual ke `nc/` di Drive.
- Arsip lokal paling besar ±60 MB per hari (±22 GB/tahun) di disk data 500 GB.
