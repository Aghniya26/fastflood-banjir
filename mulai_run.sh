#!/usr/bin/env bash
# ═══════════════════════════════════════════════════════════════════════
#  mulai_run.sh — satu perintah untuk satu dasarian.
#
#    ./mulai_run.sh                    dasarian BERIKUTNYA (otomatis dari tanggal)
#    ./mulai_run.sh 2026-12-II         periode tertentu
#    ./mulai_run.sh 2026-12-II --sampai 5
#                                      Sel 1–5 saja: berapa DAS terpicu
#    ./mulai_run.sh 2026-12-II --das @uji40.txt --produk-ke /data/uji
#                                      opsi tambahan diteruskan ke jalankan.py
#
#  Alurnya:
#    1. baca AKAR dari .env; minta password rclone SEKALI (unggah raster hujan
#       + produk ke Drive). Drive di-mount HANYA bila AKAR = ~/drive (mode lama)
#    2. pemeriksaan awal + ringkasan periode → Anda konfirmasi [y/N]
#    3. run dilepas ke latar belakang: SSH boleh putus, laptop boleh mati
#    4. hasil dikabarkan lewat Telegram (mulai, tiap 2 jam, selesai/gagal)
# ═══════════════════════════════════════════════════════════════════════
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

# nilai dari .env (lingkungan menang) — hanya kunci yang dibutuhkan skrip ini
_env() { [ -f .env ] && sed -n "s/^[[:space:]]*$1[[:space:]]*=[[:space:]]*//p" .env \
          | tail -1 | sed -e 's/^["'\'']//' -e 's/["'\'']$//' ; true; }
AKAR="${AKAR:-$(_env AKAR)}";           AKAR="${AKAR:-/data/fastflood}"
AKAR="${AKAR/#\~/$HOME}"
REMOTE="${RCLONE_REMOTE:-$(_env RCLONE_REMOTE)}"; REMOTE="${REMOTE:-gdrive}"
PY="./.venv/bin/python"
[ -x "$PY" ] || PY="$HOME/fastflood/.venv/bin/python"
mkdir -p logs

PERIODE_ARG=()
if [[ $# -gt 0 && "$1" != --* ]]; then PERIODE_ARG=(--periode "$1"); shift; fi

# ── 1. password rclone (+ mount bila mode lama) ───────────────────────
if [[ -z "${RCLONE_CONFIG_PASS:-}" ]]; then
  read -rsp "Password konfigurasi rclone: " RCLONE_CONFIG_PASS; echo
  export RCLONE_CONFIG_PASS
fi
if ! rclone lsf "$REMOTE:" --max-depth 1 --dirs-only </dev/null >/dev/null 2>&1; then
  echo "❌ rclone tidak bisa membuka Drive — password salah atau token dicabut."; exit 1
fi

if [[ "${AKAR%/}" == "$HOME/drive" ]]; then
  mkdir -p "$AKAR"
  if mountpoint -q "$AKAR"; then
    echo "✓ Drive sudah ter-mount di $AKAR"
  else
    echo "… memasang Drive di $AKAR"
    rclone mount "$REMOTE:" "$AKAR" \
      --vfs-cache-mode full --vfs-cache-max-size 50G --vfs-cache-max-age 72h \
      --daemon --log-file "logs/rclone_mount.log" --log-level INFO </dev/null
    for _ in $(seq 1 20); do mountpoint -q "$AKAR" && break; sleep 1; done
    mountpoint -q "$AKAR" || { echo "❌ mount gagal — lihat logs/rclone_mount.log"; exit 1; }
    echo "✓ Drive ter-mount"
  fi
else
  echo "✓ data lokal: $AKAR (tanpa mount Drive)"
fi

# ── 2. pemeriksaan awal + konfirmasi ──────────────────────────────────
"$PY" -u jalankan.py "${PERIODE_ARG[@]}" "$@" --cek-saja || exit $?
read -rp $'\nJalankan sekarang di latar belakang? [y/N] ' OK
[[ "${OK,,}" == "y" ]] || { echo "dibatalkan"; exit 1; }

# ── 3. lepas ke latar belakang ────────────────────────────────────────
LOG="logs/run_$(date +%Y%m%d_%H%M).log"
nohup setsid "$PY" -u jalankan.py "${PERIODE_ARG[@]}" "$@" --ya \
  >"$LOG" 2>&1 </dev/null &
echo
echo "▶ berjalan (PID $!). Log: $LOG"
echo "  pantau  : tail -f $LOG"
echo "  hentikan: kill $!     (DAS yang sedang jalan diselesaikan dulu;"
echo "            kill kedua = keluar paksa)"
echo "  SSH boleh ditutup — kabar masuk lewat Telegram."
