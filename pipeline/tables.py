"""Детерминированный разбор таблиц регуляторов с постоянной структурой (без ИИ).

Нацбанк Казахстана публикует «Сведения по страховым (перестраховочным) организациям» — Excel,
один лист на отчётную дату («01.01.26», «01.04.26»…), строка на компанию и строка «Итого по СО».
Структура не меняется годами, поэтому здесь надёжнее и дешевле прямой разбор, чем ИИ:
цифра переписывается из ячейки как есть, только тысячи тенге переводятся в миллионы.
"""
from __future__ import annotations

import re
from pathlib import Path

from .common import slugify
from .validate import check_facts

# Заголовок столбца (фрагмент, в нижнем регистре) -> показатель сайта
NBK_COLUMNS = [
    ("чистая прибыль", "net_profit"),
    ("чистая сумма страховых премий", "net_premiums"),
    ("чистые расходы по осуществлению страховых выплат", "net_claims"),
    ("расходы по осуществлению страховых выплат", "claims_paid"),
    ("страховые премии", "premiums"),
    ("страховые резервы", "reserves"),
    ("регуляторные активы", "assets"),
    ("регуляторный капитал", "equity"),
]

UNIT_DIVISOR = {"тысяч": 1000, "тыс": 1000, "миллион": 1, "млн": 1}


def period_from_sheet(name: str) -> str | None:
    """'01.04.26' -> '2026-Q1'; '01.01.26' -> '2025' (итог прошлого года). Другие даты — None."""
    m = re.match(r"\s*(\d{2})\.(\d{2})\.(\d{2,4})\s*$", name)
    if not m or m.group(1) != "01":
        return None
    y = int(m.group(3))
    y = y + 2000 if y < 100 else y
    return {"01": str(y - 1), "04": f"{y}-Q1", "07": f"{y}-H1", "10": f"{y}-Q3"}.get(m.group(2))


def _rows(path: Path) -> dict[str, list[list]]:
    """Листы книги как списки строк значений (.xlsx через openpyxl, старый .xls через xlrd)."""
    head = path.read_bytes()[:8]
    if head.startswith(b"PK"):
        import openpyxl
        wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
        return {ws.title: [list(r) for r in ws.iter_rows(values_only=True)] for ws in wb.worksheets}
    if head.startswith(b"\xd0\xcf\x11\xe0"):
        import xlrd
        wb = xlrd.open_workbook(str(path))
        return {sh.name: [sh.row_values(i) for i in range(sh.nrows)] for sh in wb.sheets()}
    raise ValueError("не таблица Excel")


def _num(v):
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).replace("\xa0", "").replace(" ", "").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def _clean_name(s: str) -> str:
    s = re.sub(r"\s+", " ", str(s)).strip()
    s = re.sub(r"\bC(?=[КкЕе])", "С", s)          # латинская C в «CК», «Cентрас»
    s = re.sub(r'([А-Яа-яЁё])"(?=\w)', r'\1 "', s)  # «КСЖ"Standard» -> «КСЖ "Standard»
    return s


def _brand(name: str) -> tuple[str, bool]:
    parts = [x.strip() for x in re.sub(r"\(.*?\)", "", name).split('"') if x.strip()]
    brand = parts[-1] if parts else name
    brand = re.sub(r"^(АО\s+)?(КСЖ|СК|ДК|КК ЗиМС)\s+", "", brand).strip() or brand
    return brand, bool(re.search(r"\bКСЖ\b|страхованию жизни", name))


def display_name(name: str) -> str:
    """«АО "КСЖ "Nomad Life"» -> «КСЖ «Nomad Life»»: короткое имя для таблиц, полное хранится отдельно."""
    brand, life = _brand(name)
    if re.search(r"компани", brand, re.I):
        return f"«{brand}»"
    return f"{'КСЖ' if life else 'СК'} «{brand}»"


def company_id(name: str) -> str:
    """Короткий постоянный адрес: торговое имя (последнее в кавычках) + пометка «жизнь» для КСЖ.
    «АО "КСЖ "Евразия"» -> kszh-evraziya, «АО "СК "Евразия"» -> evraziya."""
    brand, life = _brand(name)
    slug = slugify(brand)
    return f"kszh-{slug}" if life and not slug.endswith("life") else slug


def parse_nbk_sheet(rows: list[list]) -> dict | None:
    """Один лист -> {'unit_div', 'market', 'companies'} или None, если структура не узнана."""
    header_i, cols = None, {}
    for i, r in enumerate(rows[:15]):
        texts = [str(c).lower() if c is not None else "" for c in r]
        found = {}
        for j, t in enumerate(texts):
            t = re.sub(r"\s+", " ", t)
            for frag, key in NBK_COLUMNS:
                if frag in t and key not in found.values():
                    found[j] = key
                    break
        if {"premiums", "claims_paid", "assets"} <= set(found.values()):
            header_i, cols = i, found
            break
    if header_i is None:
        return None
    div = 1000
    for r in rows[:header_i + 1]:
        for c in r:
            t = str(c or "").lower()
            for frag, d in UNIT_DIVISOR.items():
                if f"в {frag}" in t:
                    div = d
    name_col = next((j for j, c in enumerate(rows[header_i]) if "наименование" in str(c or "").lower()), 1)
    companies, market = [], None
    for r in rows[header_i + 1:]:
        if name_col >= len(r) or not r[name_col]:
            continue
        name = _clean_name(r[name_col])
        metrics = {key: (round(v / div, 3) if (v := _num(r[j] if j < len(r) else None)) is not None else None)
                   for j, key in cols.items()}
        if all(v is None for v in metrics.values()):
            continue  # строка нумерации столбцов «1 2 3…» или пояснение
        if name.lower().startswith("итого"):
            market = metrics
            break
        if re.fullmatch(r"[\d\s.]+", name):
            continue
        companies.append({"name": display_name(name), "name_full": name, "id": company_id(name),
                          "kind": "life" if _brand(name)[1] else "nonlife", "metrics": metrics})
    if not companies:
        return None
    return {"market": market or {}, "companies": companies}


def parse_nbk(doc: dict) -> list[dict]:
    """Документ Нацбанка РК -> список фактов (по одному на лист-период)."""
    out = []
    for sheet, rows in _rows(Path(doc["path"])).items():
        period = period_from_sheet(sheet)
        if not period:
            continue
        t = parse_nbk_sheet(rows)
        if not t:
            continue
        facts = {
            "country": doc["source"]["country"],
            "period": period,
            "period_type": "cumulative",
            "currency": "KZT",
            "unit": "million",
            "market": t["market"],
            "companies": t["companies"],
            "notes": (f"Лист «{sheet}» файла Нацбанка РК, нарастающим итогом. Таблица в тыс. тенге, "
                      "здесь — в млн тенге. Активы и капитал — регуляторные (с учётом пруденциальных "
                      "нормативов); обязательства в таблице не приводятся, вместо них — страховые резервы. "
                      "Премии и выплаты — валовые; чистые (за вычетом перестрахования) — отдельными показателями. "
                      "Разбор прямой, без ИИ: цифры переписаны из ячеек."),
            "source": {"id": doc["source"]["id"], "title": doc["source"]["title"], "url": doc["url"],
                       "trust": doc["source"]["trust"], "sha256": doc["sha256"],
                       "retrieved": doc["retrieved"], "archive": doc.get("file")},
            "extraction": {"agreement": 1.0, "mismatches": [], "method": "table"},
        }
        report = check_facts(facts)
        facts["validation"] = report
        facts["confidence"] = round(report["score"], 3)
        out.append(facts)
    return out


PARSERS = {"nbk_kz": parse_nbk}
