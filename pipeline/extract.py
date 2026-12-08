"""Универсальное извлечение цифр из отчётов любых форматов.

Регуляторы публикуют данные по-разному (PDF-таблицы, Excel, HTML) и часто меняют вёрстку.
Вместо хрупких парсеров под каждый сайт используется двойное ИИ-извлечение:
  1) два независимых прохода модели с разными инструкциями;
  2) сравнение результатов число-в-число;
  3) арифметические проверки (validate.py).
Цифра попадает на сайт, только если оба прохода совпали и проверки пройдены.
"""
from __future__ import annotations

import io
import json
import re
from pathlib import Path

from . import llm
from .common import FACTS, site_config, slugify
from .validate import agreement, check_facts

METRICS_HELP = {
    "premiums": "страховые премии (сборы)",
    "claims_paid": "страховые выплаты",
    "assets": "активы",
    "liabilities": "обязательства",
    "equity": "собственный капитал",
    "charter_capital": "уставный капитал",
    "contracts": "количество договоров",
    "reinsurance_ceded": "премии, переданные в перестрахование",
    "revenue": "доходы",
    "sum_insured": "страховая сумма",
    "claims_count": "количество страховых случаев",
    "solvency_ratio": "норматив платёжеспособности / достаточности капитала",
    "premiums_yoy": "рост страховых премий к аналогичному периоду прошлого года в %, как указал регулятор (со знаком; нет в документе — null)",
    "claims_yoy": "рост страховых выплат к аналогичному периоду прошлого года в %, как указал регулятор (со знаком; нет — null)",
}

SCHEMA = """{
  "period": "ГГГГ-QN | ГГГГ-HN | ГГГГ (за какой период данные)",
  "period_type": "cumulative | quarter (нарастающим итогом с начала года или за квартал)",
  "currency": "код валюты",
  "unit": "one | thousand | million | billion (единица измерения в таблице)",
  "market": {"<metric>": number|null},
  "companies": [{"name": "точное название как в документе", "metrics": {"<metric>": number|null}}],
  "notes": "важные оговорки из документа (смена методологии, оперативные данные и т.п.)"
}"""


def document_text(path: str) -> str:
    """Текстовое представление документа (для xlsx/html и как подсказка для pdf)."""
    p = Path(path)
    if p.suffix == ".xlsx":
        import openpyxl
        wb = openpyxl.load_workbook(p, data_only=True, read_only=True)
        parts = []
        for ws in wb.worksheets:
            parts.append(f"### Лист: {ws.title}")
            for row in ws.iter_rows(values_only=True):
                if any(c is not None for c in row):
                    parts.append(" | ".join("" if c is None else str(c) for c in row))
        return "\n".join(parts)[:180_000]
    if p.suffix == ".pdf":
        import pdfplumber
        out = []
        with pdfplumber.open(p) as pdf:
            for i, page in enumerate(pdf.pages[:60]):
                for t in page.extract_tables() or []:
                    out.append(f"### Таблица, стр. {i + 1}")
                    out += [" | ".join("" if c is None else str(c) for c in row) for row in t]
        return "\n".join(out)[:150_000]
    html = p.read_text(encoding="utf-8", errors="ignore")
    html = re.sub(r"(?is)<(script|style).*?</\1>", " ", html)
    html = re.sub(r"(?i)</(td|th)>", " | ", html)
    html = re.sub(r"(?i)</tr>", "\n", html)
    return re.sub(r"[ \t]+", " ", re.sub(r"<[^>]+>", " ", html))[:150_000]


def _prompt(doc: dict, metrics: list[str], variant: int) -> str:
    wanted = "\n".join(f"- {m}: {METRICS_HELP.get(m, m)}" for m in metrics)
    style = ("Сначала найди итоговую строку по рынку, затем пройди по каждой компании."
             if variant == 1 else
             "Пройди таблицы построчно сверху вниз, переписывая каждую компанию, затем итог.")
    return f"""Ты извлекаешь официальную статистику страхового рынка из документа регулятора.
Страна: {doc['source']['country']}. Источник: {doc['source']['title']}. Ссылка: {doc['url']}.

Нужные показатели:
{wanted}

Правила:
- Переписывай ТОЛЬКО числа, которые есть в документе. Нет показателя — null. Ничего не вычисляй.
- Пробелы-разделители тысяч убери, десятичную запятую замени точкой.
- Указывай единицу измерения таблицы (тыс., млн) в поле unit, числа не пересчитывай.
  Исключение: если суммы в документе даны в разных единицах (одни таблицы в тыс., другие в млн;
  или в тексте «800,1 млрд» и «4,9 трлн»), приведи все суммы к одной единице и укажи её в unit.
- Проценты роста к прошлому году (*_yoy) переписывай как есть, со знаком минус, если он есть.
- Период: отчётность идёт нарастающим итогом. «На 1 апреля» = ГГГГ-Q1, «на 1 июля» = ГГГГ-H1,
  «на 1 октября» = ГГГГ-Q3, «на 1 января ГГГГ» = итог за предыдущий год (ГГГГ−1).
  Данные на начало других месяцев (на 1 мая, на 1 ноября и т. п.) — period: null.
- Названия компаний переписывай точно как в документе.
- {style}

Формат ответа:
{SCHEMA}"""


def extract(doc: dict) -> dict:
    cfg = site_config()["llm"]
    metrics = doc["source"].get("metrics", list(METRICS_HELP))
    pdf = Path(doc["path"]).read_bytes() if doc["path"].endswith(".pdf") else None
    text = document_text(doc["path"])
    hint = "" if pdf else f"\n\nСодержимое документа:\n{text}"
    a = llm.ask_json(_prompt(doc, metrics, 1) + hint, model=cfg["extract_model"], pdf_bytes=pdf, max_tokens=16000)
    b = llm.ask_json(_prompt(doc, metrics, 2) + hint, model=cfg["extract_model"], pdf_bytes=pdf, max_tokens=16000)
    return build_facts(doc, a, b)


def build_facts(doc: dict, a: dict, b: dict) -> dict:
    """Сводит два прохода в один набор фактов и оценивает уверенность."""
    agree = agreement(a, b)
    for c in a.get("companies", []):
        c["id"] = slugify(c["name"])
    facts = {
        "country": doc["source"]["country"],
        "period": a.get("period"),
        "period_type": a.get("period_type", "cumulative"),
        "currency": a.get("currency"),
        "unit": a.get("unit", "one"),
        "market": a.get("market", {}),
        "companies": a.get("companies", []),
        "notes": a.get("notes", ""),
        "source": {"id": doc["source"]["id"], "title": doc["source"]["title"], "url": doc["url"],
                   "trust": doc["source"]["trust"], "sha256": doc["sha256"],
                   "retrieved": doc["retrieved"], "archive": doc.get("file")},
        "extraction": {"agreement": agree["ratio"], "mismatches": agree["mismatches"][:50]},
    }
    report = check_facts(facts)
    facts["validation"] = report
    facts["confidence"] = round(min(agree["ratio"], report["score"]), 3)
    return facts


def merge_existing(new: dict, old: dict) -> dict:
    """Один файл на страну и период. Данные по компаниям не затираются сводкой рынка из
    другого источника (обзор регулятора без разбивки): такая сводка в этот период не записывается.
    Цифры разных источников не смешиваются — у них разная база (валовые/чистые, разный охват)."""
    if old.get("source", {}).get("id") != new.get("source", {}).get("id") \
            and old.get("companies") and not new.get("companies"):
        return old
    return new


def save(facts: dict) -> Path:
    folder = FACTS / facts["country"]
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{facts['period']}.json"
    if path.exists():
        try:
            facts = merge_existing(facts, json.loads(path.read_text(encoding="utf-8")))
        except (ValueError, KeyError):
            pass
    path.write_text(json.dumps(facts, ensure_ascii=False, indent=2), encoding="utf-8")
    return path
