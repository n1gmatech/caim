"""Минимальный клиент Claude API без лишних зависимостей.

- учёт расходов и жёсткий месячный лимит (config/site.yaml -> llm.max_monthly_usd)
- отправка PDF прямо в модель (модель читает таблицы с картинок и текста)
- надёжное получение JSON с повторной попыткой
"""
from __future__ import annotations

import base64
import datetime as dt
import json
import os
import re
import time

import requests

from .common import load_state, save_state, site_config

API_URL = "https://api.anthropic.com/v1/messages"
# Примерные цены за 1М токенов (вход, выход) — для контроля бюджета; обновляйте при изменении тарифов.
PRICES = {"haiku": (1.0, 5.0), "sonnet": (3.0, 15.0), "opus": (5.0, 25.0)}


class BudgetExceeded(RuntimeError):
    pass


def _price(model: str) -> tuple[float, float]:
    for k, v in PRICES.items():
        if k in model:
            return v
    return PRICES["sonnet"]


def _month() -> str:
    return dt.date.today().strftime("%Y-%m")


def _check_budget() -> None:
    limit = site_config()["llm"]["max_monthly_usd"]
    spent = load_state()["spend_usd"].get(_month(), 0.0)
    if spent >= limit:
        raise BudgetExceeded(f"Месячный лимит {limit}$ исчерпан (потрачено {spent:.2f}$)")


def _record(model: str, usage: dict) -> None:
    pin, pout = _price(model)
    cost = usage.get("input_tokens", 0) / 1e6 * pin + usage.get("output_tokens", 0) / 1e6 * pout
    state = load_state()
    state["spend_usd"][_month()] = round(state["spend_usd"].get(_month(), 0.0) + cost, 4)
    save_state(state)


def ask(prompt: str, *, model: str, system: str = "", pdf_bytes: bytes | None = None,
        max_tokens: int = 4000, tools: list | None = None) -> str:
    """Один запрос к модели. Возвращает текст ответа."""
    _check_budget()
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        raise RuntimeError("Не задан ANTHROPIC_API_KEY (GitHub → Settings → Secrets)")
    content: list = []
    if pdf_bytes:
        content.append({"type": "document", "source": {
            "type": "base64", "media_type": "application/pdf",
            "data": base64.b64encode(pdf_bytes).decode()}})
    content.append({"type": "text", "text": prompt})
    body = {"model": model, "max_tokens": max_tokens,
            "messages": [{"role": "user", "content": content}]}
    if system:
        body["system"] = system
    if tools:
        body["tools"] = tools
    headers = {"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"}
    for attempt in range(4):
        r = requests.post(API_URL, headers=headers, json=body, timeout=300)
        if r.status_code in (429, 500, 502, 503, 529):
            time.sleep(2 ** attempt * 5)
            continue
        if r.status_code >= 400:
            # Текст ошибки API (например, исчерпан баланс или неверная модель) — в лог, а не только код
            raise RuntimeError(f"Claude API {r.status_code}: {r.text[:400]}")
        data = r.json()
        _record(model, data.get("usage", {}))
        return "".join(b.get("text", "") for b in data["content"] if b.get("type") == "text")
    raise RuntimeError("Claude API недоступен после 4 попыток")


def parse_json(text: str):
    """Достаёт JSON из ответа модели (с кодовым блоком или без)."""
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    raw = m.group(1) if m else text
    start = min([i for i in (raw.find("{"), raw.find("[")) if i >= 0], default=0)
    return json.loads(raw[start:])


def ask_json(prompt: str, **kw):
    text = ask(prompt + "\n\nОтветь ТОЛЬКО валидным JSON без пояснений.", **kw)
    try:
        return parse_json(text)
    except (json.JSONDecodeError, ValueError):
        fix = ask("Исправь, чтобы это стало валидным JSON. Верни только JSON:\n" + text,
                  model=site_config()["llm"]["bulk_model"])
        return parse_json(fix)
