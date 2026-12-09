"""Официальные курсы доллара США от центральных банков региона — для сравнения рынков в одной валюте.

Курс берётся на последний день отчётного периода (31.03, 30.06, 30.09, 31.12): именно его
регуляторы используют в отчётности нарастающим итогом. Кэш — data/fx.json; ежедневный прогон
дописывает курсы для новых периодов, уже записанные не меняет.

Источники:
  KZT — Нацбанк Казахстана, nationalbank.kz/rss/get_rates.cfm?fdate=ДД.ММ.ГГГГ (XML)
  UZS — ЦБ Узбекистана,     cbu.uz/ru/arkhiv-kursov-valyut/json/USD/ГГГГ-ММ-ДД/ (JSON)
  TJS — Нацбанк Таджикистана, nbt.tj/ru/kurs/export_xml.php?date=ГГГГ-ММ-ДД&export=xmlout (XML)
  KGS — Нацбанк Кыргызстана, nbkr.kg/EXCEL/dailyrus.xls (ежедневный курс USD с 2010 г.)
"""
from __future__ import annotations

import datetime as dt
import io
import json
import re

import requests

from .common import DATA, all_facts, period_key

FX = DATA / "fx.json"
UA = {"User-Agent": "Mozilla/5.0 (compatible; CAIM-bot; +https://centralasiainsurance.org)"}
SOURCES = {
    "KZT": ("Национальный банк Казахстана", "https://nationalbank.kz/rss/get_rates.cfm?fdate={dmy}"),
    "UZS": ("Центральный банк Узбекистана", "https://cbu.uz/ru/arkhiv-kursov-valyut/json/USD/{ymd}/"),
    "TJS": ("Национальный банк Таджикистана", "https://nbt.tj/ru/kurs/export_xml.php?date={ymd}&export=xmlout"),
    "KGS": ("Национальный банк Кыргызской Республики", "https://www.nbkr.kg/EXCEL/dailyrus.xls"),
}


def period_end(period: str) -> str:
    """'2026-Q1' → '2026-03-31'; '2025-H1' → '2025-06-30'; '2025' → '2025-12-31'."""
    y, q = period_key(period)
    month = {1: 3, 2: 6, 3: 9, 4: 12}[q]
    last = (dt.date(y + (month == 12), month % 12 + 1, 1) - dt.timedelta(days=1))
    return last.isoformat()


def source_url(ccy: str, date: str) -> str:
    y, m, d = date.split("-")
    return SOURCES[ccy][1].format(dmy=f"{d}.{m}.{y}", ymd=date)


def _kzt(date: str) -> tuple[float, str]:
    t = requests.get(source_url("KZT", date), headers=UA, timeout=30).text
    m = re.search(r"<title>USD</title>\s*<description>([\d.]+)</description>\s*<quant>(\d+)</quant>", t)
    return float(m.group(1)) / int(m.group(2)), date


def _uzs(date: str) -> tuple[float, str]:
    j = requests.get(source_url("UZS", date), headers=UA, timeout=30).json()[0]
    d, m, y = j["Date"].split(".")
    return float(j["Rate"]) / float(j.get("Nominal") or 1), f"{y}-{m}-{d}"


def _tjs(date: str) -> tuple[float, str]:
    t = requests.get(source_url("TJS", date), headers=UA, timeout=30).text
    m = re.search(r"<CharCode>USD</CharCode>\s*<Nominal>(\d+)</Nominal>[\s\S]*?<Value>([\d.]+)</Value>", t)
    return float(m.group(2)) / int(m.group(1)), date


_kgs_cache: dict | None = None


def _kgs(date: str) -> tuple[float, str]:
    global _kgs_cache
    if _kgs_cache is None:
        import xlrd
        raw = requests.get(SOURCES["KGS"][1], headers=UA, timeout=60).content
        book = xlrd.open_workbook(file_contents=raw)
        _kgs_cache = {}
        for sh in book.sheets():
            for r in range(sh.nrows):
                d, v = sh.cell_value(r, 0), sh.cell_value(r, 1) if sh.ncols > 1 else None
                if isinstance(d, float) and isinstance(v, float) and v > 0:
                    _kgs_cache[(dt.date(1899, 12, 30) + dt.timedelta(days=int(d))).isoformat()] = v
    # курс на дату или на ближайший предыдущий день, когда он устанавливался
    for back in range(8):
        k = (dt.date.fromisoformat(date) - dt.timedelta(days=back)).isoformat()
        if k in _kgs_cache:
            return _kgs_cache[k], k
    raise LookupError(f"нет курса KGS на {date}")


FETCHERS = {"KZT": _kzt, "UZS": _uzs, "TJS": _tjs, "KGS": _kgs}


def load() -> dict:
    try:
        return json.loads(FX.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"rates": {}}


def rate(cache: dict, ccy: str, date: str) -> dict | None:
    """{'rate': единиц валюты за 1 USD, 'date': дата курса, 'url': ссылка на источник} или None."""
    return (cache.get("rates", {}).get(ccy) or {}).get(date)


def update() -> list[str]:
    """Дописывает в кэш курсы на конец каждого периода, по которому есть данные. Ошибки не роняют прогон."""
    cache = load()
    cache.setdefault("rates", {})
    need = {(f["currency"], period_end(f["period"])) for f in all_facts() if f.get("currency") in FETCHERS}
    log = []
    for ccy, date in sorted(need):
        if rate(cache, ccy, date) or date > dt.date.today().isoformat():
            continue
        try:
            v, actual = FETCHERS[ccy](date)
            cache["rates"].setdefault(ccy, {})[date] = {"rate": round(v, 4), "date": actual, "url": source_url(ccy, date)}
            log.append(f"- 💱 {ccy} на {date}: {v:.4f}")
        except Exception as e:  # noqa: BLE001
            log.append(f"- ⚠️ курс {ccy} на {date} не получен: {e}")
    if log:
        FX.write_text(json.dumps(cache, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return log
