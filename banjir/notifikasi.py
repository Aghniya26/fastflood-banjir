"""Notifikasi Telegram — pustaka standar saja, supaya tetap jalan walau
lingkungan Python rusak di tengah run."""
from __future__ import annotations

import json
import os
import socket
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
    try:
        with urllib.request.urlopen(
                f"https://api.telegram.org/bot{token}/sendMessage",
                data=data, timeout=20) as r:
            return bool(json.load(r).get("ok"))
    except Exception as e:                       # jaringan putus, token salah, dst.
        print(f"⚠️  notifikasi gagal: {type(e).__name__}")
        return False


def kepala() -> str:
    return f"🖥️ {socket.gethostname()}"
