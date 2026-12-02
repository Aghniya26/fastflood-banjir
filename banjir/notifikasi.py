"""Notifikasi Telegram — pustaka standar saja, supaya tetap jalan walau
lingkungan Python rusak di tengah run."""
from __future__ import annotations

import json
import os
import socket
import time
import urllib.error
import urllib.parse
import urllib.request

BATAS = 4000          # batas pesan Telegram 4096 karakter


def kirim(teks: str, diam: bool = False) -> bool:
    """Kirim pesan; tidak pernah melempar galat (notifikasi tidak boleh
    menggagalkan run). Kembalikan True bila terkirim."""
    token = os.environ.get("TELEGRAM_TOKEN", "")
    chat = os.environ.get("TELEGRAM_CHAT_ID", "")
    if not token or not chat:
        print("⚠️  notifikasi: TELEGRAM_TOKEN/TELEGRAM_CHAT_ID belum diisi")
        return False
    if len(teks) > BATAS:
        teks = teks[:BATAS - 20] + "\n…(dipotong)"
    data = urllib.parse.urlencode({
        "chat_id": chat, "text": teks,
        "disable_notification": "true" if diam else "false"}).encode()
    # [VM] Dicoba 3× (jeda 5 s, 15 s). Run Das I Des 2026: pesan "mulai" hilang
    #      karena satu URLError sesaat, padahal uji kirim semenit kemudian lolos.
    sebab = "?"
    for ke in range(3):
        try:
            with urllib.request.urlopen(
                    f"https://api.telegram.org/bot{token}/sendMessage",
                    data=data, timeout=20) as r:
                if json.load(r).get("ok"):
                    return True
                sebab = "ok=false"
        except urllib.error.HTTPError as e:      # 4xx/5xx dari Telegram
            sebab = f"HTTP {e.code}"
            if 400 <= e.code < 500 and e.code != 429:
                break                            # token/chat salah: percuma diulang
        except Exception as e:                   # jaringan putus, DNS, timeout
            sebab = f"{type(e).__name__}: {getattr(e, 'reason', e)}"
        if ke < 2:
            time.sleep(5 if ke == 0 else 15)
    print(f"⚠️  notifikasi gagal setelah {ke + 1}× percobaan: {sebab}")
    return False


def kepala() -> str:
    return f"🖥️ {socket.gethostname()}"
