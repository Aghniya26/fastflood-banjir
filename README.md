# fastflood-banjir

Sistem peringatan dini potensi banjir **per kecamatan, seluruh Indonesia, per dasarian**.
Alur: prakiraan hujan ECMWF → pilih DAS (tiga gerbang pemicu) → model FastFlood per DAS →
status kecamatan (NORMAL/WASPADA/SIAGA/AWAS) dan poligon genangan.

Migrasi dari Google Colab ke VM `bhlkvm` (Ubuntu 26.04, server kantor BHLK).

> **Status:** kerangka awal. Kode hasil konversi notebook menyusul lewat pull request.

## Prinsip

- Konversi notebook **apa adanya** — hanya bagian khusus Colab yang diubah. Perbaikan logika
  baru dikerjakan setelah **uji kesetaraan** dengan Dasarian II November 2026 lolos.
- Rahasia (kunci API, token) **hanya** di `.env` di VM. Jangan pernah di-commit.
- Data dan keluaran ada di Google Drive (mount rclone di `~/drive`), **tidak** di repo.

## Persiapan di VM

```bash
cd ~/fastflood
cp .env.example .env && chmod 600 .env   # lalu isi nilainya
source .venv/bin/activate
```
