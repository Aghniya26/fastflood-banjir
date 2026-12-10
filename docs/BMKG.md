# Arsip prakiraan harian BMKG

Notebook versi BMKG (`notebook/fastflood_colab.ipynb`, Sel 3) merakit hujan dasarian dari berkas
`DFTP1D_R<YYYYMMDD>000000_T<YYYYMMDD+10>000000.nc` (base time 00Z, 10 hari, hari 1 = R+1, `tp` mm/24 jam).

**BMKG menghapus berkas dari server setelah ±2 hari.** Dasarian III dirakit dari R=20 ditambah
tambalan R=21, jadi satu terbitan yang terlewat = dasarian yang tidak bisa dirakit lagi. Karena itu
arsipnya diisi otomatis oleh VM.

Sumber: `https://cuaca.bmkg.go.id/data/public/kemen-pu/<nama berkas>`. Berkas `DFTP3H_*`
(3-jaman, 7 hari) **tidak** dipakai.

## Pemasangan (sekali, di VM)

```bash
cd ~/fastflood && git pull
echo "BMKG_ARSIP=/data/fastflood/nc" >> .env
# isi awal arsip dari berkas yang selama ini diunggah manual ke Drive (sekali saja)
read -rsp "Password rclone: " RCLONE_CONFIG_PASS; export RCLONE_CONFIG_PASS; echo
rclone copy gdrive:nc /data/fastflood/nc --include "DFTP1D_R*_T*.nc" -v
.venv/bin/python alat/unduh_bmkg.py --cek-saja      # uji koneksi & lihat yang kurang
.venv/bin/python alat/unduh_bmkg.py                 # unduh R hari ini s.d. 2 hari ke belakang
crontab -e
# tambahkan satu baris:
35 9,12,19 * * *  cd ~/fastflood && .venv/bin/python alat/unduh_bmkg.py >> logs/unduh_bmkg.log 2>&1
```

Jadwal 09.35, 12.35, 19.35 WIB: BMKG memperbarui sekitar pukul 09.00 dan 18.00 tetapi bisa
terlambat. Setiap jalan mengambil R hari ini **dan** dua hari ke belakang, jadi satu jadwal yang
gagal masih tertolong jadwal berikutnya.

## Perilaku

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
  `.env.example`), jadi cron tidak bisa membuka Drive. Colab masih memakai unggahan manual ke
  `nc/` di Drive sampai diputuskan lain.
- Arsip lokal paling besar ±60 MB per hari (±22 GB/tahun) di disk data 500 GB.
