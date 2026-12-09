"""Премии по видам страхования — из уже скачанных официальных файлов (data/raw), без ИИ.

  Казахстан  — пресс-релизы АРРФР «О состоянии страхового сектора»: обязательное,
               добровольное личное, добровольное имущественное (с начала года).
  Узбекистан — квартальный отчёт НАПП, таблица 1.3 «Сведения по отраслям страхования»:
               общее и life-страхование, в каждом — обязательное и добровольное.
  Кыргызстан — Excel Госфиннадзора «Премии и выплаты»: сумма по всем компаниям
               по видам страхования из файла.
  Таджикистан — обзоры НБТ с 2024 года разбивку по видам не публикуют, раздела нет.

Каждая разбивка проверяется: сумма видов должна сойтись с итогом из того же документа
(расхождение не больше 1%), иначе период не публикуется. Результат: data/classes.json.
"""
from __future__ import annotations

import html as htmlmod
import json
import re
import subprocess
from pathlib import Path

from .common import DATA, RAW

OUT = DATA / "classes.json"
MONTH_Q = {"января": None, "апреля": "Q1", "июля": "H1", "октября": "Q3"}


def _num(s: str) -> float:
    return float(s.replace(" ", "").replace(" ", "").replace(",", "."))


def _meta(p: Path) -> dict:
    j = p.with_suffix(".json")
    return json.loads(j.read_text(encoding="utf-8")) if j.exists() else {}


# ---------- Казахстан ----------
KZ_KINDS = [
    ("compulsory", "Обязательное", r"По обязательному страхованию"),
    ("vol_personal", "Добровольное личное", r"добровольно\w* личн\w* страховани\w*"),
    ("vol_property", "Добровольное имущественное", r"добровольно\w* имущественн\w* страховани\w*"),
]
AMOUNT = r"(\d[\d\s]*(?:,\d+)?)\s*(млрд|трлн)"


def _bn(v: str, u: str) -> float:
    return _num(v) * (1000 if u == "трлн" else 1)


def _kz_text(path: Path) -> str:
    t = path.read_text(encoding="utf-8", errors="ignore")
    t = re.sub(r"<script.*?</script>|<style.*?</style>", "", t, flags=re.S)
    s = htmlmod.unescape(re.sub(r"<[^>]+>", " ", t))
    s = re.sub(r"\s+", " ", s)
    s = re.sub(r"(?<=\d) (?=[,\d]\s?\d*\s?%)", "", s)  # «7 1 , 6 %» в релизах АРРФР
    i = s.find("По состоянию на")
    j = s.find("Управление внешних коммуникаций")
    return s[i:j if j > i else None]


def _yoy(rest: str) -> float | None:
    g = re.search(r"на\s*(\d+(?:,\d+)?)\s*%[^.;%]{0,40}?(больше|меньше)", rest)
    if g:
        return _num(g.group(1)) / 100 * (1 if g.group(2) == "больше" else -1)
    g = re.search(r"в\s*(\d+(?:,\d+)?)\s*раза\s*больше", rest)
    return _num(g.group(1)) - 1 if g else None


def _kz_ytd(seg: str, year: str, annual: bool) -> tuple[float, float | None] | None:
    """Сумма с начала года (млрд тенге) и рост к прошлому году в долях из фрагмента о виде страхования."""
    pats = [rf"с начала (?:{year} )?года\s*[–-]\s*{AMOUNT}",
            rf"(?:за|в) {year} год\w*[^.;(]{{0,80}}?(?:составил\w*|на сумму)\s*{AMOUNT}"]
    if annual:   # в январском релизе итог года может идти без слов «за 2024 год»
        pats.append(rf"составил\w*\s*{AMOUNT}")
    for p in pats:
        m = re.search(p, seg)
        if m:
            return _bn(m.group(1), m.group(2)), _yoy(seg[m.end():m.end() + 160])
    return None


def kz_release(path: Path) -> dict | None:
    s = _kz_text(path)
    m = re.search(r"По состоянию на 1 (января|апреля|июля|октября) (\d{4})", s)
    if not m:
        return None
    mon, y = m.group(1), int(m.group(2))
    year = str(y - 1) if mon == "января" else str(y)
    period = year if mon == "января" else f"{year}-{MONTH_Q[mon]}"
    items = []
    for key, label, kw in KZ_KINDS:
        got = None
        for k in re.finditer(kw, s):     # первое предложение о виде, где есть сумма с начала года
            seg = s[k.start():k.start() + 500]
            end = re.search(r"\.\s+[А-ЯЁA-Z]", seg)
            got = _kz_ytd(seg[:end.start()] if end else seg, year, mon == "января")
            if got:
                break
        if not got:
            return None
        items.append({"key": key, "label": label, "premiums": got[0], "yoy": got[1]})
    tot = (re.search(rf"С начала (?:{year} )?года[^.]{{0,160}}?составил\w*\s*{AMOUNT}", s) if mon != "января" else
           re.search(rf"Страховые премии[^.]{{0,120}}?(?:в|за) {year} год\w* составил\w*\s*{AMOUNT}", s))
    total = _bn(tot.group(1), tot.group(2)) if tot else None
    # «1,2 трлн» — точность до 50 млрд; проверка суммы видов учитывает округление
    tol = (0.05 * 1000 if tot.group(2) == "трлн" else 0.05) if tot else None
    return {"period": period, "unit": "billion", "currency": "KZT", "items": items, "total": total, "tolerance": tol,
            "basis": "Премии, принятые по договорам страхования и перестрахования, с начала года",
            "source": {"title": f"АРРФР — О состоянии страхового сектора Казахстана на 1 {mon} {y} года",
                       "url": _meta(path).get("url", "")}}


# ---------- Узбекистан ----------
ROW = re.compile(r"^\s*(.*?)\s{2,}(\d{1,3}(?:\s\d{3})*)\s+(\d+)%\s+(\d{1,3}(?:\s\d{3})*)\s+(\d+)%\s+([+-]?\d+(?:,\d+)?%)")
UZ_LABELS = ["total", "general", "general_compulsory", "general_voluntary", "life", "life_compulsory", "life_voluntary"]


def _pdf_layout_text(path: Path) -> str:
    try:
        return subprocess.run(["pdftotext", "-layout", str(path), "-"], capture_output=True, text=True, timeout=60).stdout
    except (OSError, subprocess.TimeoutExpired):
        # без poppler-utils отчёт не разбираем (pdfplumber рвёт числа в этой таблице);
        # уже разобранные периоды остаются в data/classes.json
        return ""


def uz_report(path: Path) -> dict | None:
    txt = _pdf_layout_text(path)
    for i in [m.start() for m in re.finditer(r"1\.3\s", txt)]:
        rec = _uz_table(txt[i:i + 6000].splitlines(), path)
        if rec:
            return rec
    return None


def _uz_table(lines: list[str], path: Path) -> dict | None:
    dates = None
    vals = []
    for ln in lines:
        if dates is None:
            d = re.findall(r"(\d{2})\.(\d{2})\.(\d{4})", ln)
            if len(d) >= 2:
                dates = d[:2]
            continue
        m = ROW.match(ln)
        if m:
            vals.append((_num(m.group(2)), _num(m.group(4)), _num(m.group(6).rstrip("%")) / 100))
            if len(vals) == 7:
                break
    if not dates or len(vals) < 7:
        return None
    dd, mm, yy = dates[1]
    if dd == "01":   # «на 01.01.2026» — итог предыдущего года
        mm, yy = (f"{int(mm) - 1:02d}", yy) if mm != "01" else ("12", str(int(yy) - 1))
    if mm not in ("03", "06", "09", "12"):
        return None
    q = {"03": "Q1", "06": "H1", "09": "Q3", "12": None}[mm]
    period = yy if q is None else f"{yy}-{q}"
    v = dict(zip(UZ_LABELS, vals))
    items = [
        {"key": "general_voluntary", "label": "Общее страхование — добровольное", "premiums": v["general_voluntary"][1], "yoy": v["general_voluntary"][2]},
        {"key": "general_compulsory", "label": "Общее страхование — обязательное", "premiums": v["general_compulsory"][1], "yoy": v["general_compulsory"][2]},
        {"key": "life_voluntary", "label": "Страхование жизни — добровольное", "premiums": v["life_voluntary"][1], "yoy": v["life_voluntary"][2]},
        {"key": "life_compulsory", "label": "Страхование жизни — обязательное", "premiums": v["life_compulsory"][1], "yoy": v["life_compulsory"][2]},
    ]
    return {"period": period, "unit": "million", "currency": "UZS", "items": items, "total": v["total"][1],
            "basis": "Страховые премии по отраслям страхования, с начала года",
            "source": {"title": "НАПП — отчёт о страховом рынке, таблица 1.3 «Сведения по отраслям страхования»",
                       "url": _meta(path).get("url", "")}}


# ---------- Кыргызстан ----------
KG_SKIP = {"всего", "итого", "добровольное страхование"}
KG_ORDER = ["Имущественное страхование", "Личное страхование", "Страхование жизни", "Страхование ответственности",
            "Обязательное страхование", "Такафул"]


def kg_file(path: Path) -> dict | None:
    try:
        import openpyxl
        ws = openpyxl.load_workbook(path, data_only=True, read_only=True).active
    except Exception:  # noqa: BLE001
        return None
    rows = list(ws.iter_rows(values_only=True))
    title = str(rows[0][0] or "") if rows else ""
    m = re.search(r"за (1 квартал|2 квартал|1 полугодие|9 месяцев|\d{4} год)\D*(\d{4})?", title)
    y = re.search(r"(\d{4})", title)
    if not m or not y:
        return None
    span, year = m.group(1), y.group(1)
    period = {"1 квартал": f"{year}-Q1", "2 квартал": f"{year}-H1", "1 полугодие": f"{year}-H1",
              "9 месяцев": f"{year}-Q3"}.get(span, year)
    sums: dict[str, float] = {}
    total = None
    for r in rows[5:]:
        # колонки: № | компания | вид страхования | всего поступило страховых премий | ...
        kind, val = (r[2], r[3]) if len(r) > 3 else (None, None)
        if not isinstance(kind, str) or not isinstance(val, (int, float)):
            continue
        k = kind.strip()
        if k.upper() == "ИТОГО":
            total = val / 1e6
            continue
        if k.lower() in KG_SKIP:
            continue
        sums[k] = sums.get(k, 0.0) + val / 1e6
    if not sums:
        return None
    items = [{"key": k, "label": k, "premiums": sums[k], "yoy": None}
             for k in sorted(sums, key=lambda k: KG_ORDER.index(k) if k in KG_ORDER else 99)]
    return {"period": period, "unit": "million", "currency": "KGS", "items": items, "total": total,
            "basis": "Всего поступило страховых премий (по договорам страхования и перестрахования), с начала года",
            "source": {"title": "Госфиннадзор КР — страховые премии и выплаты по компаниям и видам страхования",
                       "url": _meta(path).get("url", "")}}


def _checked(rec: dict | None) -> dict | None:
    """Сумма видов должна сойтись с итогом документа; доли считаются от суммы видов."""
    if not rec or not rec.get("items") or not rec.get("total"):
        return None
    s = sum(i["premiums"] for i in rec["items"])
    tol = max(0.01 * rec["total"], rec.pop("tolerance", None) or 0)
    if abs(s - rec["total"]) > tol:
        return None
    rec["doc_total"], rec["total"] = rec["total"], s
    for i in rec["items"]:
        i["share"] = i["premiums"] / rec["total"] if rec["total"] else None
    return rec


def collect(raw: Path = RAW) -> dict:
    out: dict[str, dict] = {"kz": {}, "uz": {}, "kg": {}}
    for p in sorted((raw / "kz_ardfm_review").glob("*.html")):
        r = _checked(kz_release(p))
        if r:
            out["kz"][r["period"]] = r
    for p in sorted((raw / "uz_napp_opendata").glob("*.pdf")):
        r = _checked(uz_report(p))
        if r and r["period"] not in out["uz"]:
            out["uz"][r["period"]] = r
    for p in sorted((raw / "kg_fsa").glob("*.xlsx")):
        r = _checked(kg_file(p))
        if r:
            out["kg"][r["period"]] = r
    for code, ps in out.items():          # рост к тому же периоду прошлого года, если документ его не дал
        for per, rec in ps.items():
            y, _, rest = per.partition("-")
            prev = ps.get(f"{int(y) - 1}{'-' + rest if rest else ''}")
            pv = {i["key"]: i["premiums"] for i in (prev or {}).get("items", [])}
            for i in rec["items"]:
                if i["yoy"] is None and pv.get(i["key"]):
                    i["yoy"] = i["premiums"] / pv[i["key"]] - 1
                    i["yoy_calc"] = True
            rec["items"] = [i for i in rec["items"] if i["premiums"] > 0]
    return {k: v for k, v in out.items() if v}


def update() -> list[str]:
    """Пересобирает разбивку; периоды, которые в этот раз не разобрались, остаются из прошлого файла."""
    data = load()
    for code, ps in collect().items():
        data.setdefault(code, {}).update(ps)
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    return [f"{c}:{p}" for c, ps in data.items() for p in ps]


def load() -> dict:
    return json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}


if __name__ == "__main__":
    print(update())
