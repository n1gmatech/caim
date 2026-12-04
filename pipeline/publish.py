"""Распространение: Telegram-канал, мгновенная индексация (IndexNow → Bing, Yandex, ChatGPT-поиск
через Bing), отчёт о готовности рассылки для СМИ."""
from __future__ import annotations

import os

import requests

from .common import site_config


def telegram(text: str, url: str | None = None) -> bool:
    token, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), site_config().get("telegram_channel")
    if not token or not chat:
        return False
    msg = text[:3500] + (f"\n\n{url}" if url else "")
    r = requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                      json={"chat_id": chat, "text": msg, "disable_web_page_preview": False}, timeout=30)
    return r.ok


def indexnow(urls: list[str]) -> bool:
    key = os.environ.get("INDEXNOW_KEY")
    if not key or not urls:
        return False
    host = site_config()["base_url"].split("//")[1].strip("/")
    r = requests.post("https://api.indexnow.org/indexnow", timeout=30, json={
        "host": host, "key": key, "keyLocation": f"https://{host}/{key}.txt", "urlList": urls[:10000]})
    return r.status_code in (200, 202)
