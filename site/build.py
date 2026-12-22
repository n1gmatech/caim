"""Генератор статического сайта.

Почему статика: страницы отдаются с CDN за миллисекунды по всему миру, сайт нельзя «положить»
нагрузкой или взломать через базу данных, хостинг почти бесплатный, а ИИ-краулеры получают
чистый HTML без JavaScript.

Что генерируется для GEO (чтобы ИИ находил и цитировал):
  - JSON-LD: Organization, WebSite, Dataset, Article/NewsArticle, FAQPage, BreadcrumbList
  - /llms.txt и /llms-full.txt — карта сайта и полный текст для языковых моделей
  - открытые датасеты CSV/JSON с постоянными адресами и рекомендуемой формой цитирования
  - sitemap.xml с hreflang, rss.xml, robots.txt с разрешением для ИИ-ботов
  - search-index.json — база знаний для «Спросить CAIM»
"""
from __future__ import annotations

import csv
import hashlib
import html
import io
import json
import re
import shutil
import sys
from datetime import date
from pathlib import Path

import markdown
import yaml
from jinja2 import Environment, FileSystemLoader, select_autoescape

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pipeline import classes, depth, fx, rank  # noqa: E402
from pipeline.common import CONTENT, all_facts, period_key, site_config  # noqa: E402

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "dist"
sys.path.insert(0, str(HERE))
import art  # noqa: E402
import profiles  # noqa: E402
import og  # noqa: E402

MONTHS_RU = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября",
             "октября", "ноября", "декабря"]


def date_ru(d) -> str:
    try:
        y, m, dd = str(d)[:10].split("-")
        return f"{int(dd)} {MONTHS_RU[int(m) - 1]} {y}"
    except (ValueError, IndexError):
        return ""


def _rfc822(ts) -> str:
    from email.utils import format_datetime
    from datetime import datetime, timezone
    try:
        d = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except ValueError:
        return ""
    return format_datetime(d if d.tzinfo else d.replace(tzinfo=timezone.utc))


def period_words(p: str) -> str:
    """'2026-H1' → '6 мес. 2026' — как на страницах сайта."""
    y, _, rest = str(p).partition("-")
    return {"Q1": f"1 кв. {y}", "H1": f"6 мес. {y}", "Q3": f"9 мес. {y}", "Q2": f"2 кв. {y}",
            "Q4": f"4 кв. {y}", "": f"{y} год"}.get(rest, p)

UNIT_RU = {"one": "", "thousand": "тыс.", "million": "млн", "billion": "млрд"}
UNIT_EN = {"one": "", "thousand": "thousand", "million": "million", "billion": "billion"}
METRIC = {
    "premiums": ("Страховые премии", "Gross premiums"),
    "claims_paid": ("Страховые выплаты", "Claims paid"),
    "assets": ("Активы", "Assets"),
    "liabilities": ("Обязательства", "Liabilities"),
    "equity": ("Собственный капитал", "Equity"),
    "charter_capital": ("Уставный капитал", "Charter capital"),
    "contracts": ("Договоров", "Contracts"),
    "reinsurance_ceded": ("Передано в перестрахование", "Reinsurance ceded"),
    "reserves": ("Страховые резервы", "Insurance reserves"),
    "net_premiums": ("Чистые премии", "Net premiums"),
    "net_claims": ("Чистые выплаты", "Net claims"),
    "net_profit": ("Чистая прибыль", "Net profit"),
}
T = {
    "ru": {"home": "Главная", "countries": "Страны", "ranking": "Компании по премиям", "company": "Компания",
           "market": "Рынок в цифрах", "source": "Источник", "retrieved": "Получено", "methodology": "Как собираем данные",
           "data": "Открытые данные", "news": "Новости", "reviews": "Аналитика", "guides": "Гайды",
           "about": "О проекте", "ask": "Спросить CAIM", "markets": "Рынки", "companies": "Компании",
           "events": "Мероприятия", "partners": "Партнёрам", "company_posts": "Статьи компаний",
           "period": "Период", "cite": "Как цитировать", "download": "Скачать", "updated": "Обновлено"},
    "en": {"home": "Home", "countries": "Countries", "ranking": "Companies by premiums", "company": "Company",
           "market": "Market in numbers", "source": "Source", "retrieved": "Retrieved", "methodology": "How we collect data",
           "data": "Open data", "news": "News", "reviews": "Analysis", "guides": "Guides",
           "about": "About", "ask": "Ask CAIM", "markets": "Markets", "companies": "Companies",
           "events": "Events", "partners": "Partners", "company_posts": "Company articles",
           "period": "Period", "cite": "How to cite", "download": "Download", "updated": "Updated"},
}


NBSP = "\u00a0"


def fmt(v, digits=1):
    """Русский формат: пробел между разрядами, запятая перед дробной частью."""
    if v is None:
        return "—"
    if isinstance(v, float):
        return f"{v:,.{digits}f}".replace(",", NBSP).replace(".", ",")
    return f"{int(v):,}".replace(",", NBSP)


def pct(v):
    return "—" if v is None else f"{v * 100:.1f}%".replace(".", ",")


def signed_pct(v):
    """Изменение в процентах с русской запятой и настоящим минусом: +28,2% / −3,1%."""
    return "—" if v is None else ("+" if v >= 0 else "−") + f"{abs(v) * 100:.1f}%".replace(".", ",")


# ---------- английская версия карточек ----------
TYPE_EN = {"life": "life insurance", "nonlife": "non-life insurance", "reinsurer": "reinsurer",
           "broker": "insurance broker", "state": "state insurer", None: "insurance company"}
LIC_KIND_EN = {"issued": "Licence issued", "extended": "Classes added", "reissued": "Licence reissued",
               "suspended": "Suspended", "resumed": "Resumed", "revoked": "Revoked or terminated",
               "partial": "Partly revoked"}
REG_EN = {"kz": "Agency for Regulation and Development of the Financial Market (ARDFM)",
          "uz": "National Agency for Prospective Projects (NAPP)",
          "kg": "Financial Market Regulation and Supervision Service (Gosfinnadzor)",
          "tj": "National Bank of Tajikistan", "tm": "Ministry of Finance and Economy of Turkmenistan"}
_TR = dict(zip("абвгдеёжзийклмнопрстуфхцчшщъыьэюяғқҳҷӣӯўңүөәұі",
               ["a", "b", "v", "g", "d", "e", "e", "zh", "z", "i", "y", "k", "l", "m", "n", "o", "p", "r", "s", "t", "u",
                "f", "kh", "ts", "ch", "sh", "shch", "", "y", "", "e", "yu", "ya", "gh", "q", "h", "j", "i", "u", "o",
                "ng", "u", "o", "a", "u", "i"]))


def translit(s: str) -> str:
    """Кириллица → латиница для английских страниц: «СК Халык» → «SK Khalyk». Латиница не меняется."""
    out = []
    for ch in str(s or ""):
        lo = ch.lower()
        t = _TR.get(lo)
        if t is None:
            out.append({"«": '"', "»": '"'}.get(ch, ch))
        else:
            out.append(t.capitalize() if ch != lo and t else t)
    return "".join(out)


def has_cyr(s) -> bool:
    return bool(re.search(r"[а-яёА-ЯЁғқҳҷӣӯўңүөәұі]", str(s or "")))


def fmt_en(v, digits=1):
    if v is None:
        return "—"
    if isinstance(v, float):
        return f"{v:,.{digits}f}"
    return f"{int(v):,}"


def pct_en(v):
    return "—" if v is None else f"{v * 100:.1f}%"


def compact_en(v, unit):
    if v is None:
        return "—", ""
    x = float(v) * SCALE.get(unit or "one", 1)
    for lim, lab in ((1e12, "trn"), (1e9, "bn"), (1e6, "m"), (1e3, "k")):
        if abs(x) >= lim:
            y = x / lim
            d = 2 if y < 10 else 1 if y < 100 else 0
            return f"{y:,.{d}f}", lab
    return fmt_en(x), ""


def period_en(p) -> str:
    """«2026-Q3» → «9M 2026»: отчётность нарастающим итогом с начала года."""
    y, _, r = str(p or "").partition("-")
    return {"Q1": f"Q1 {y}", "Q2": f"H1 {y}", "H1": f"H1 {y}", "Q3": f"9M {y}", "Q4": f"FY {y}", "H2": f"FY {y}",
            "": f"FY {y}"}.get(r, str(p))


def date_en(d) -> str:
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", str(d or ""))
    if not m:
        return str(d or "")
    return f"{int(m.group(3))} {['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'][int(m.group(2)) - 1]} {m.group(1)}"


EN_PHRASES = [
    (re.compile(r"(\d)\s*кв\.\s*(\d{4})"), r"Q\1 \2"), (re.compile(r"6 мес\.\s*(\d{4})"), r"H1 \1"),
    (re.compile(r"9 мес\.\s*(\d{4})"), r"9M \1"), (re.compile(r"12 мес\.\s*(\d{4})"), r"FY \1"),
    (re.compile(r"\bтрлн\b"), "trn"), (re.compile(r"\bмлрд\b"), "bn"), (re.compile(r"\bмлн\b"), "m"),
    (re.compile(r"Суммы в "), "Amounts in "),
    (re.compile(r"Отчёты регулятора — нарастающим итогом с начала года\.?"),
     "Regulator reports are cumulative from the start of the year."),
    (re.compile(r"Как цитировать: Central Asia Insurance Market по данным ([^,<]+), ([^,<]+), centralasiainsurance\.org/ru/"),
     r"How to cite: Central Asia Insurance Market, based on \1 data, \2, centralasiainsurance.org/en/"),
    (re.compile(r"Национальное агентство перспективных проектов(?: Республики Узбекистан)?"), "NAPP"),
    (re.compile(r"Национальный банк Таджикистана"), "National Bank of Tajikistan"),
    (re.compile(r"Нацбанк РК"), "National Bank of Kazakhstan"), (re.compile(r"\bАРРФР\b"), "ARDFM"),
    (re.compile(r"\bНАПП\b"), "NAPP"), (re.compile(r"Госфиннадзор(?: КР)?"), "Gosfinnadzor"),
    (re.compile(r"\bНБТ\b"), "NBT"),
    (re.compile(r"\b(?:СК|КСЖ|ТБСК)\s*«([^»]+)»"), r"«\1»"),
]


def en_clean(html_out: str) -> str:
    """Английские страницы: русские периоды, единицы, регуляторы и названия компаний → латиница.
    Меняется только текст между тегами и значения title/alt; скрипты и стили не трогаем."""
    def fix(t):
        if not has_cyr(t):
            return t
        for rx, rep in EN_PHRASES:
            t = rx.sub(rep, t)
        return translit(t) if has_cyr(t) else t
    parts = re.split(r"(<script.*?</script>|<style.*?</style>|<[^>]+>)", html_out, flags=re.S)
    out = []
    for i, part in enumerate(parts):
        if i % 2:
            if part.startswith(("<script", "<style")):
                out.append(part)
            else:
                out.append(re.sub(r'((?:title|alt|aria-label|content)=")([^"]*)(")',
                                  lambda m: m.group(1) + fix(m.group(2)) + m.group(3), part))
        else:
            out.append(fix(part))
    return "".join(out)


LEGAL = re.compile(r"^(ЗАО|ОАО|АО|ООО|ОсОО|ЧСК|ГУП|ГУ|ПАО|АҶ|ҶСК|ҶДММ|СП ООО|AJ|MChJ|QK)\s+", re.I)


def ru_quotes(s: str) -> str:
    """Прямые кавычки → «ёлочки», вложенные тоже: СК "Арсеналъ" → СК «Арсеналъ»."""
    out, depth = [], 0
    for i, ch in enumerate(s):
        if ch != '"':
            out.append(ch)
            continue
        prev = s[i - 1] if i else " "
        opening = prev in " («(\u00a0-" or (depth == 0)
        if opening and not (depth and i + 1 < len(s) and s[i + 1] in " ,.;)»"):
            out.append("«")
            depth += 1
        else:
            out.append("»")
            depth = max(0, depth - 1)
    return "".join(out)


def display_name(name: str) -> str:
    """Название для таблиц: без организационно-правовой формы, в «ёлочках».
    «ЗАО СК "Кыргызстан"» → «СК «Кыргызстан»», «ОАО "Государственная страховая организация"» →
    «Государственная страховая организация». Полное название остаётся в name_full."""
    n = (name or "").strip()
    n2 = LEGAL.sub("", n)
    if n2 != n and n2.count('"') % 2 == 1 and n2.startswith('"'):
        n2 = n2[1:]  # «ЗАО "СК "Арсеналъ-Кыргызстан"» — вложенные кавычки слиплись
    if n2.startswith('"') and n2.endswith('"') and n2.count('"') == 2:
        n2 = n2[1:-1]
    n2 = ru_quotes(n2)
    if n2.count("«") > n2.count("»"):
        n2 += "»" * (n2.count("«") - n2.count("»"))
    return n2 or n


QUARTER = {"Q1": 1, "H1": 2, "Q3": 3, "": 4}


def nice_ceiling(v: float) -> float:
    """Ближайшее «круглое» число сверху (1, 2, 2,5, 5 × 10ⁿ) — чтобы подпись шкалы не читали как значение."""
    import math
    e = 10 ** math.floor(math.log10(v))
    return next(k * e for k in (1, 2, 2.5, 5, 10) if k * e >= v)


def comparable_chart(history: list[dict]) -> dict | None:
    """Данные для графика без «пилы»: регуляторы публикуют нарастающий итог с начала года, поэтому
    сравниваем либо один и тот же период по годам (9 мес. 2024 → 2025 → 2026), либо, если год один,
    кварталы, посчитанные как разница нарастающих итогов."""
    hs = [h for h in history if (h.get("market") or {}).get("premiums")]
    if not hs:
        return None
    y, _, suf = hs[-1]["period"].partition("-")
    same = [h for h in hs if h["period"].partition("-")[2] == suf]
    m = lambda h, k: (h.get("market") or {}).get(k)
    if len(same) >= 2:
        same = same[-6:]
        bars = [{"label": period_words(h["period"]), "p": m(h, "premiums"), "c": m(h, "claims_paid")} for h in same]
        name = period_words(hs[-1]["period"]).replace(y, "").strip()
        title = f"Премии и выплаты за {name} по годам" if suf else "Премии и выплаты по годам"
        note = "Один и тот же период каждого года — так рост виден без искажений нарастающего итога"
    else:
        chain = {h["period"].partition("-")[2]: h for h in hs if h["period"].startswith(y)}
        bars, prev = [], None
        for q in ("Q1", "H1", "Q3", ""):
            h = chain.get(q)
            if not h or (q != "Q1" and prev is None):
                break
            p, c = m(h, "premiums"), m(h, "claims_paid")
            if prev:
                p = p - prev[0] if p is not None and prev[0] is not None else None
                c = c - prev[1] if c is not None and prev[1] is not None else None
            bars.append({"label": f"{QUARTER[q]} кв. {y}", "p": p, "c": c})
            prev = (m(h, "premiums"), m(h, "claims_paid"))
        if not bars:
            return None
        title = f"Премии и выплаты по кварталам {y}"
        note = ("Регулятор публикует итог с начала года; второй и следующие кварталы посчитаны как разница "
                "соседних отчётов" if len(bars) > 1 else "Пока опубликован один отчёт за этот год")
    top = nice_ceiling(max((b["p"] or 0) for b in bars) or 1)   # круглая шкала: 1 трлн, 200 млн…
    for b in bars:
        b["hp"] = round((b["p"] or 0) / top * 100, 1)
        b["hc"] = round((b["c"] or 0) / top * 100, 1)
        b["ratio"] = (b["c"] / b["p"]) if b["p"] and b["c"] is not None else None
    return {"title": title, "note": note, "bars": bars, "top": top}


SCALE = {"one": 1, "thousand": 1e3, "million": 1e6, "billion": 1e9}


def quarterly_series(history: list[dict]) -> dict | None:
    """Квартальные потоки из нарастающих итогов и сумма за последние 4 квартала.
    Квартал = итог периода − итог предыдущего периода того же года; считается только при обоих отчётах.
    Сумма за 4 квартала на дату = год(t−1) − итог(t−1, тот же период) + итог(t)."""
    cum = {}
    for h in history:
        mk = h.get("market") or {}
        if mk.get("premiums") is None:
            continue
        y, _, suf = h["period"].partition("-")
        k = QUARTER.get(suf)
        if k is None:
            continue
        cum[(int(y), k)] = (mk.get("premiums"), mk.get("claims_paid"), h["period"])
    if not cum:
        return None
    sub = lambda a, b: (a - b) if a is not None and b is not None else None
    rows = []
    for (y, k) in sorted(cum):
        p, c, period = cum[(y, k)]
        if k > 1:
            prev = cum.get((y, k - 1))
            if not prev:
                continue
            p, c = sub(p, prev[0]), sub(c, prev[1])
        roll = None
        if (y - 1, 4) in cum and (y - 1, k) in cum:
            roll = cum[(y, k)][0] - cum[(y - 1, k)][0] + cum[(y - 1, 4)][0] if k < 4 else cum[(y, k)][0]
        yoy = None
        if k == 1 and (y - 1, 1) in cum:
            yoy = cum[(y, 1)][0] / cum[(y - 1, 1)][0] - 1
        elif k > 1 and (y - 1, k) in cum and (y - 1, k - 1) in cum:
            pq = cum[(y - 1, k)][0] - cum[(y - 1, k - 1)][0]
            yoy = (p / pq - 1) if p is not None and pq else None
        rows.append({"label": f"{k} кв. {y}", "key": f"{y}-Q{k}", "period": period, "p": p, "c": c,
                     "ratio": (c / p) if p and c is not None else None, "roll": roll, "yoy": yoy})
    if len(rows) < 2:
        return None
    rows = rows[-8:]
    top = nice_ceiling(max((r["p"] or 0) for r in rows) or 1)
    for r in rows:
        r["hp"] = round(max(r["p"] or 0, 0) / top * 100, 1)
        r["hc"] = round(max(r["c"] or 0, 0) / top * 100, 1)
    return {"rows": rows, "top": top, "has_roll": any(r["roll"] for r in rows)}


def market_structure(r: dict, facts: list[dict]) -> dict | None:
    """Описание структуры рынка за последний период: доля крупнейших, сколько компаний собирают 80% премий,
    изменение долей к тому же периоду прошлого года (в процентных пунктах). Без оценок."""
    if not r or not r.get("rows"):
        return None
    y, _, rest = r["period"].partition("-")
    prev = next((f for f in facts if f["country"] == r["facts"]["country"]
                 and f["period"] == f"{int(y) - 1}{'-' + rest if rest else ''}"), None)
    groups = []
    for g in sorted({x["group"] for x in r["rows"]}, reverse=True):
        rows = sorted([x for x in r["rows"] if x["group"] == g], key=lambda x: -(x["metrics"].get("premiums") or 0))
        prem = [x["metrics"].get("premiums") or 0 for x in rows]
        total = sum(prem)
        if not total:
            continue
        acc, n80 = 0, 0
        for v in prem:
            acc += v
            n80 += 1
            if acc >= 0.8 * total:
                break
        prev_share = {}
        if prev:
            pc = [c for c in prev["companies"] if not g or (c.get("kind") or "nonlife") == g]
            pt = sum((c.get("metrics") or {}).get("premiums") or 0 for c in pc)
            if pt:
                prev_share = {c["id"]: ((c.get("metrics") or {}).get("premiums") or 0) / pt for c in pc}
        for x, v in zip(rows, prem):
            x["share_pp"] = ((v / total - prev_share[x["id"]]) * 100) if x["id"] in prev_share else None
        groups.append({"group": g, "group_ru": rows[0].get("group_ru"), "n": len(rows),
                       "top3": sum(prem[:3]) / total if len(rows) > 3 else None,
                       "top5": sum(prem[:5]) / total if len(rows) > 5 else None, "n80": n80,
                       "prev_period": prev["period"] if prev_share else None})
    return {"groups": groups} if groups else None


def class_view(by_period: dict) -> dict | None:
    """Последний период разбивки премий по видам: строки по убыванию, ширина полосы от крупнейшего вида."""
    if not by_period:
        return None
    p = max(by_period, key=period_key)
    rec = by_period[p]
    items = sorted(rec["items"], key=lambda i: -i["premiums"])
    top = items[0]["premiums"] or 1
    for i in items:
        i["bar"] = i["premiums"] / top
    hist = []
    for q in sorted(by_period, key=period_key, reverse=True)[:6]:
        r = by_period[q]
        hist.append({"period": q, "shares": {i["key"]: i.get("share") for i in r["items"]}})
    return {"period": p, "rec": rec, "rows": items, "has_yoy": any(i.get("yoy") is not None for i in items),
            "calc_yoy": any(i.get("yoy_calc") for i in items), "hist": hist}


def compact(v, unit):
    """Крупная сумма в читаемом виде: 4 016 993 млн → «4,02 трлн». Возвращает (число, подпись разряда)."""
    if v is None:
        return "—", UNIT_RU.get(unit or "", "")
    x = float(v) * SCALE.get(unit or "one", 1)
    for lim, lab in ((1e12, "трлн"), (1e9, "млрд"), (1e6, "млн"), (1e3, "тыс.")):
        if abs(x) >= lim:
            y = x / lim
            d = 2 if y < 10 else 1 if y < 100 else 0
            return f"{y:,.{d}f}".replace(",", NBSP).replace(".", ","), lab
    return fmt(x), ""


SAFE_HREF = re.compile(r'(href|src)="(?!https?://|/|#|mailto:)[^"]*"', re.I)


def safe_url(u) -> str:
    """Только http(s) и относительные ссылки: защита от javascript: и data: в адресах из внешних источников."""
    u = str(u or "").strip()
    return u if re.match(r"^(https?://|/)", u, re.I) else "#"


def render_md(body: str) -> str:
    """Markdown → HTML без сырого HTML: тексты частично строятся из внешних источников (RSS, ИИ),
    поэтому любые теги экранируются, а небезопасные ссылки обнуляются (защита от XSS)."""
    md = markdown.Markdown(extensions=["tables", "toc"])
    md.preprocessors.deregister("html_block")
    md.inlinePatterns.deregister("html")
    return SAFE_HREF.sub(lambda m: f'{m.group(1)}="#"', md.convert(body))


def json_ld(d) -> str:
    """JSON для <script>: экранируем < > &, чтобы заголовок с '</script>' не мог выйти из блока."""
    return (json.dumps(d, ensure_ascii=False)
            .replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026"))


def read_md(folder: Path) -> list[dict]:
    items = []
    for p in sorted(folder.glob("*.md"), reverse=True):
        text = p.read_text(encoding="utf-8")
        meta, body = {}, text
        m = re.match(r"---\n(.*?)\n---\n(.*)", text, re.S)
        if m:
            for line in m.group(1).splitlines():
                k, _, v = line.partition(":")
                v = re.sub(r"\s+#[^\"]*$", "", v)  # комментарий в конце строки
                try:
                    meta[k.strip()] = json.loads(v.strip())
                except json.JSONDecodeError:
                    meta[k.strip()] = v.strip().strip('"')
            body = m.group(2)
        # служебные пометки модели о самом материале («*Материал содержит только заголовок…*»)
        body = re.sub(r"(?m)^\*?_?(Материал|Заметка|Примечание)[^\n]*(заголов|коротк|мало данных)[^\n]*\n+", "", body)
        if meta.get("hidden") in (True, "true"):
            continue  # снято с публикации (дубль, устаревшее), файл остаётся для истории
        items.append({"slug": p.stem, "meta": meta, "md": body,
                      "html": render_md(body), "excerpt": excerpt(body)})
    # Свежие сверху: по дате публикации, затем по имени файла
    items.sort(key=lambda a: (str(a["meta"].get("date", "")), a["slug"]), reverse=True)
    return items


def _rounded(v) -> bool:
    """Итог, округлённый регулятором до сотен (например, «1,2 трлн» = 1200 млрд), не годится для расчёта роста."""
    try:
        return abs(v) >= 1000 and float(v) % 100 == 0
    except (TypeError, ValueError):
        return False


def excerpt(md: str, limit: int = 220) -> str:
    """Первый содержательный абзац без разметки — для карточек и слайдера."""
    for block in re.split(r"\n\s*\n", md):
        b = block.strip()
        if not b or b[0] in "#|>-" or b.startswith("Источник:"):
            continue
        b = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", b)
        b = re.sub(r"[*_`]", "", b)
        b = re.sub(r"\s+", " ", b).strip()
        if len(b) <= limit:
            return b[:-1] + "…" if b.endswith(":") else b
        cut = b[:limit].rsplit(" ", 1)[0].rstrip(",;:—-")
        return cut + "…"
    return ""


def faq_from_md(md: str) -> list[dict]:
    """Вопросы-ответы из раздела «Вопросы и ответы» → JSON-LD FAQPage."""
    sec = re.split(r"\n##\s+[^\n]*(?:Вопросы и ответы|FAQ)[^\n]*\n", md, flags=re.I)
    if len(sec) < 2:
        return []
    block = re.split(r"\n##\s", sec[1])[0]
    pairs = re.findall(r"(?:\*\*|###\s*)(.+?\?)(?:\*\*)?\s*\n+(.+?)(?=\n\s*(?:\*\*|###)|\Z)", block, re.S)
    return [{"q": q.strip(" *#"), "a": re.sub(r"\s+", " ", a).strip()} for q, a in pairs]


class Site:
    def __init__(self, demo: bool = False):
        self.cfg = site_config()
        self.base = self.cfg["base_url"].rstrip("/")
        self.demo = demo
        self.env = Environment(loader=FileSystemLoader(HERE / "templates"),
                               autoescape=select_autoescape(["html"]))
        self.env.filters.update(fmt=fmt, pct=pct, spct=signed_pct, tojson_ld=json_ld, url=safe_url,
                                rq=ru_quotes, compact=lambda v, u: compact(v, u), cmp=lambda v, u: " ".join(compact(v, u)).strip(),
                                fmt_en=fmt_en, pct_en=pct_en, compact_en=compact_en, translit=translit)
        self.env.globals.update(period_en=period_en, date_en=date_en, has_cyr=has_cyr)
        # Версия статики: /static/* кэшируется навсегда, поэтому меняем адрес при каждом изменении файлов.
        import hashlib
        self.env.globals["asset_v"] = hashlib.sha256(b"".join(
            p.read_bytes() for p in sorted((HERE / "static").iterdir()) if p.is_file())).hexdigest()[:10]
        self.env.globals.update(art_pano=art.panorama, art_country=art.country_header, art_order=art.ORDER)
        self.og_ok = False
        self.pages: list[dict] = []        # для sitemap / llms.txt
        self.chunks: list[dict] = []       # для search-index.json

    # ---------- инфраструктура ----------
    def write(self, path: str, content: str):
        dest = OUT / path.lstrip("/")
        if path.endswith("/"):
            dest = dest / "index.html"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(content, encoding="utf-8")

    def render(self, tpl: str, path: str, lang: str, title: str, description: str, ld: list,
               alt: dict | None = None, text_for_ai: str = "", **ctx):
        url = self.base + path
        pic = ctx.pop("og_image", None)
        og_url = self.base + (pic or "/og/home.png") if self.og_ok else None
        org = {"@type": "Organization", "@id": self.base + "/#org", "name": self.cfg["brand"],
               "url": self.base + "/", "email": self.cfg["contact_email"]}
        graph = [org, *ld]
        html_out = self.env.get_template(tpl).render(
            cfg=self.cfg, lang=lang, t=T[lang], title=title, description=description, url=url,
            path=path, alt=alt or {}, ld={"@context": "https://schema.org", "@graph": graph},
            cnames={**{k: v["name_ru"] for k, v in self.cfg["countries"].items()}, "all": "Регион"},
            countries=self.cfg["countries"],
            og_image=og_url, **ctx)
        if lang == "en" and path.startswith("/en/"):
            html_out = en_clean(html_out)
            ids = {r["id"] for r in getattr(self, "directory", None) or []}
            html_out = re.sub(r'href="/ru/companies/([a-z0-9-]+)/"',
                              lambda m: f'href="/en/companies/{m.group(1)}/"' if m.group(1) in ids else m.group(0),
                              html_out)
        self.write(path, html_out)
        if ctx.get("noindex"):
            return  # служебная страница: не в sitemap, не в поиск по сайту
        self.pages.append({"path": path, "lang": lang, "title": title, "description": description, "alt": alt or {}})
        if text_for_ai:
            self.chunks.append({"url": url, "title": title, "lang": lang, "text": text_for_ai[:6000]})

    # ---------- сборка ----------
    def build(self):
        facts = all_facts()
        if any(f.get("demo") for f in facts) and not (self.demo or self.cfg.get("allow_demo_data")):
            raise SystemExit("В data/facts есть демо-данные. Удалите их или соберите с флагом --demo.")
        if OUT.exists():
            shutil.rmtree(OUT)
        shutil.copytree(HERE / "static", OUT / "static")
        # Картинки для соцсетей: без шрифта с кириллицей сайт собирается и без них
        self.og_ok = og.available()
        if self.og_ok:
            (OUT / "og").mkdir()
            og.home_card(OUT / "og" / "home.png", self.cfg["tagline_ru"])
        self.ranks = rank.compute()
        self.facts = facts
        self.depth = depth.compute(facts)
        self.classes = classes.load()
        self.redirects: list[tuple[str, str]] = []
        for rr in self.ranks.values():
            for x in (rr or {}).get("rows", []):
                x["name_full"] = x.get("name_full") or x["name"]
                x["name"] = display_name(x["name"])
        self.articles = {k: read_md(CONTENT / k / "ru") for k in ("reviews", "news", "guides", "posts")}
        self.events = load_events()
        self.registry = load_registry()
        self.licenses = load_licenses({r["id"] for r in self.registry})
        reg_ids = {c["id"] for c in self.registry}
        for a in self.articles["posts"]:
            cid = a["meta"].get("company_id")
            if cid and cid not in reg_ids:
                raise ValueError(f"content/posts/ru/{a['slug']}.md: company_id {cid} нет в реестре")
        self.directory = self.build_directory()
        # одна страница на компанию — карточка в каталоге; таблицы стран ведут на неё
        self.card_of = {(d["country"], d["ranked"]["id"]): d["id"] for d in self.directory if d["ranked"]}
        # компания из отчёта, сопоставленная с реестром позже, раньше жила по адресу <страна>-<id отчёта> — ведём на карточку
        for (code, xid), cid in self.card_of.items():
            if f"{code}-{xid}" != cid:
                self.redirects.append((f"/ru/companies/{code}-{xid}/", f"/ru/companies/{cid}/"))
        self.env.globals["card_url"] = lambda code, xid: f"/ru/companies/{self.card_of.get((code, xid), code + '-' + xid)}/"
        for lang in self.cfg["languages"]:
            self.home(lang)
            for code in self.cfg["countries"]:
                self.country(lang, code, facts)
        self.methodology_page()
        self.articles_pages()
        self.about_page()
        self.companies_pages()
        self.events_page()
        self.partners_page()
        self.compare_page()
        self.companies_compare_page()
        self.compulsory_page()
        self.licenses_page()
        self.confirm_page()
        self.sample_profile_page()
        self.admin_page()
        self.datasets(facts)
        self.seo_files()
        (OUT / "search-index.json").write_text(json.dumps(self.chunks, ensure_ascii=False), encoding="utf-8")
        self.find_index()
        return len(self.pages)

    def alt(self, path_ru: str) -> dict:
        return {"ru": path_ru, "en": path_ru.replace("/ru/", "/en/", 1) if path_ru.startswith("/ru/") else "/en/"}

    def home(self, lang):
        path = "/" if lang == "ru" else "/en/"
        cards = []
        for code, c in self.cfg["countries"].items():
            r = self.ranks.get(code)
            cards.append({"code": code, "name": c[f"name_{lang}"], "period": r and r["period"],
                          "premiums": r and (r["facts"].get("market") or {}).get("premiums"),
                          "unit": r and r["facts"].get("unit"), "currency": c["currency"],
                          "leader": r and r["rows"] and r["rows"][0]["name"]})
        title = f"{self.cfg['brand']} — " + self.cfg[f"tagline_{lang}"]
        ld = [{"@type": "WebSite", "@id": self.base + "/#site", "name": self.cfg["brand"], "url": self.base + "/",
               "inLanguage": self.cfg["languages"], "publisher": {"@id": self.base + "/#org"}}]
        text = " ".join(f"{c['name']}: премии {fmt(c['premiums'])} {UNIT_RU.get(c['unit'] or '', '')} {c['currency']} "
                        f"за {c['period']}, крупнейшая компания по премиям — {c['leader']}." for c in cards if c["period"])
        self.render("home.html", path, lang, title, self.cfg[f"tagline_{lang}"], ld,
                    alt={"ru": "/", "en": "/en/"}, text_for_ai=text, cards=cards,
                    latest={k: v[:16] for k, v in self.articles.items()},
                    keyfig=(kf := self.key_figures()), weekfig=self.week_figure(exclude=kf and kf["code"]), events=self.upcoming_events()[:4],
                    dir_counts=self.directory_counts(),
                    regulators=sorted(_sources_public(), key=lambda s: list(self.cfg["countries"]).index(s["country"])
                                      if s["country"] in self.cfg["countries"] else 99))

    def key_figures(self) -> dict | None:
        """Полоса ключевых цифр: последний отчёт регулятора и сравнение с тем же периодом год назад."""
        facts = all_facts()
        # Крупнейший рынок, по которому есть данные (порядок стран в конфиге = объём рынка)
        for code in self.cfg["countries"]:
            r = self.ranks.get(code)
            if not r:
                continue
            f = r["facts"]
            mk = f.get("market") or {}
            if not mk.get("premiums"):
                continue
            y, _, rest = r["period"].partition("-")
            prev_p = f"{int(y) - 1}{'-' + rest if rest else ''}"
            prev = next((g for g in facts if g["country"] == code and g["period"] == prev_p), None)
            pm = (prev or {}).get("market") or {}
            ch = lambda a, b: (a / b - 1) if a and b and not _rounded(b) else None
            pr = lambda m: (m["claims_paid"] / m["premiums"]) if m.get("claims_paid") is not None and m.get("premiums") else None
            return {"code": code, "name": self.cfg["countries"][code]["name_ru"], "period": r["period"],
                    "unit": UNIT_RU.get(f.get("unit"), ""), "unit_code": f.get("unit"), "currency": f.get("currency"), "source": f["source"],
                    "premiums": mk.get("premiums"),
                    # Рост, опубликованный регулятором, точнее нашего расчёта по округлённым итогам
                    "premiums_ch": (mk["premiums_yoy"] / 100 if mk.get("premiums_yoy") is not None
                                    else ch(mk.get("premiums"), pm.get("premiums"))),
                    "payout": pr(mk), "payout_prev": pr(pm) if pm and not _rounded(pm.get("premiums")) else None,
                    "assets": mk.get("assets"), "assets_ch": ch(mk.get("assets"), pm.get("assets")),
                    "claims": mk.get("claims_paid"), "claims_ch": ch(mk.get("claims_paid"), pm.get("claims_paid"))}
        return None

    def country(self, lang, code, facts):
        c = self.cfg["countries"][code]
        r = self.ranks.get(code)
        p = f"/{lang}/{code}/"
        name = c[f"name_{lang}"]
        history = sorted([f for f in facts if f["country"] == code], key=lambda f: period_key(f["period"]))
        units = UNIT_RU if lang == "ru" else UNIT_EN
        title = (f"Страховой рынок: {name} — премии и выплаты страховых компаний"
                 if lang == "ru" else f"{name} insurance market — premiums and claims by insurer")
        by_co = bool(r and r["rows"])
        desc = ((f"Официальные данные регулятора ({c['regulator_ru']}) по каждой страховой компании: {name}." if by_co else
                 f"Итоги страхового рынка по данным регулятора ({c['regulator_ru']}): {name} — премии, выплаты, активы.")
                if lang == "ru" else f"Official regulator data on the {name} insurance market.")
        ld = [{"@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": T[lang]["home"], "item": self.base + "/"},
            {"@type": "ListItem", "position": 2, "name": name, "item": self.base + p}]}]
        text = ""
        if r:
            f = r["facts"]
            ld.append(self.dataset_ld(f, name, lang, history))
            mk = f.get("market") or {}
            text = (f"{name}, {r['period']}: премии {fmt(mk.get('premiums'))}, выплаты {fmt(mk.get('claims_paid'))} "
                    f"{units.get(f.get('unit'), '')} {f.get('currency')}. Источник: {f['source']['title']} ({f['source']['url']}). "
                    + " ".join(f"{x['rank']}. {x['name']} — премии {fmt(x['metrics'].get('premiums'))}, уровень выплат "
                               f"{pct(x['raw']['payout_ratio'])}." for x in r["rows"]))
        pics = self.country_pictures(code, r, history) if lang == "ru" else {}
        chart = comparable_chart(history)
        quarters = quarterly_series(history)
        structure = market_structure(r, facts) if r else None
        cls = class_view(self.classes.get(code) or {})
        dep = (self.depth.get(code) or [None])[0]
        if dep:   # если у второго регулятора иной итог премий за тот же год (Казахстан: АРРФР и Нацбанк) — показываем оба
            alt = (self.classes.get(code) or {}).get(dep["year"])
            mult = depth.MULT.get((alt or {}).get("unit"))
            if alt and mult and dep["macro"].get("gdp_million") and alt.get("currency") == dep["currency"]:
                a = (alt.get("doc_total") or alt["total"]) * mult
                if abs(a / dep["premiums_million"] - 1) > 0.05:
                    dep = {**dep, "alt": {"total": alt.get("doc_total") or alt["total"], "unit": alt["unit"], "source": alt["source"],
                                          "penetration": a / dep["macro"]["gdp_million"]}}
        if quarters:
            self.chart_csv(code, quarters)
            if lang == "ru":
                self.embed(code, c, r, quarters, history)
        # столбцы «Рынка в цифрах», где у всех периодов прочерк, не показываем
        mcols = [k for k in ("premiums", "claims_paid", "assets", "liabilities")
                 if any((h.get("market") or {}).get(k) is not None for h in history)]
        self.render("country.html", p, lang, title, desc, ld, alt=self.alt(f"/ru/{code}/"), text_for_ai=text,
                    code=code, c=c, name=name, r=r, history=history, METRIC=METRIC, units=units,
                    og_image=pics.get("card"), infographic=pics.get("infographic"), chart=chart, mcols=mcols,
                    quarters=quarters, structure=structure, cls=cls, dep=dep)
        if not r:
            return
        for row in r["rows"]:
            self.redirects.append((f"/{lang}/{code}/{row['id']}/", self.env.globals["card_url"](code, row["id"])))
        return

    def chart_csv(self, code: str, q: dict):
        d = OUT / "data" / "charts"
        d.mkdir(parents=True, exist_ok=True)
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["quarter", "premiums", "claims_paid", "payout_ratio", "premiums_4q_sum", "premiums_yoy",
                    "unit", "note"])
        for r in q["rows"]:
            rd = lambda v, n=1: round(v, n) if v is not None else ""
            w.writerow([r["key"], rd(r["p"]), rd(r["c"]), rd(r["ratio"], 4), rd(r["roll"]), rd(r["yoy"], 4), "million national currency",
                        "CAIM calculation from cumulative regulator reports"])
        (d / f"{code}-quarters.csv").write_text("\ufeff" + buf.getvalue(), encoding="utf-8")

    def embed(self, code, c, r, quarters, history):
        """Встраиваемый блок для СМИ: квартальные премии, источник и дата. Не попадает в sitemap."""
        last = history[-1]
        html_out = self.env.get_template("embed.html").render(
            cfg=self.cfg, code=code, c=c, q=quarters, src=last["source"], period=last["period"],
            unit=last.get("unit"), currency=last.get("currency"), base=self.base, today=date_ru(date.today().isoformat()))
        self.write(f"/embed/{code}/", html_out)

    def country_pictures(self, code, r, history) -> dict:
        """Карточка для соцсетей и квартальная инфографика страны — из тех же цифр, что на странице."""
        if not (self.og_ok and r):
            return {}
        f = r["facts"]
        mk = f.get("market") or {}
        if not mk.get("premiums"):
            return {}
        c = self.cfg["countries"][code]
        cur = f.get("currency") or c["currency"]
        unit = f.get("unit")
        val, lab = compact(mk["premiums"], unit)
        pr = (mk["claims_paid"] / mk["premiums"]) if mk.get("claims_paid") else None
        # рост к тому же периоду прошлого года — так же, как в тексте страницы
        y, _, rest = r["period"].partition("-")
        prev = next((g for g in history if g["period"] == f"{int(y) - 1}{'-' + rest if rest else ''}"), None)
        pp = ((prev or {}).get("market") or {}).get("premiums")
        yoy = (mk["premiums_yoy"] / 100 if mk.get("premiums_yoy") is not None
               else (mk["premiums"] / pp - 1) if pp and not _rounded(pp) else None)
        rows = [x for x in r["rows"] if not x.get("group") or x["group"] == r["rows"][0].get("group")]
        top = [(x["name"], x["metrics"].get("premiums") or 0) for x in rows]
        total = sum(v for _, v in top) or None
        cv = lambda v: " ".join(compact(v, unit)).strip()
        source = f["source"]["title"]
        pw = period_words(r["period"])
        sub = "страховых премий" + (f" · выплачено {pct(pr)}" if pr is not None else "")
        og.country_card(OUT / "og" / f"{code}.png", name=c["name_ru"], period=pw, value=val, unit=f"{lab} {cur}",
                        sub=sub, top=top, fmt_val=cv, source=source, code=code)
        sign = lambda v: ("+" if v >= 0 else "−") + f"{abs(v) * 100:.1f}".replace(".", ",") + "%"
        og.infographic(OUT / "og" / f"{code}-infographic.png", name=c["name_ru"], period=pw,
                       unit=cur, premiums=cv(mk["premiums"]), group=r["rows"][0].get("group_ru") if r["rows"] else None,
                       claims=cv(mk["claims_paid"]) if mk.get("claims_paid") else None,
                       yoy=sign(yoy) if yoy is not None else None, payout=pct(pr) if pr is not None else None,
                       top3_share=pct(sum(v for _, v in top[:3]) / total) if total and len(top) > 3 else None,
                       top=top, fmt_val=cv, source=source, code=code, n_companies=len(r["rows"]))
        return {"card": f"/og/{code}.png", "infographic": f"/og/{code}-infographic.png"}

    METRIC_LD = {"premiums": "Gross written premiums", "claims_paid": "Claims paid", "assets": "Total assets",
                 "liabilities": "Liabilities", "equity": "Equity", "reserves": "Insurance reserves",
                 "charter_capital": "Charter capital", "net_premiums": "Net premiums", "net_claims": "Net claims",
                 "net_profit": "Net profit", "reinsurance_ceded": "Premiums ceded to reinsurers",
                 "solvency_ratio": "Solvency margin ratio", "contracts": "Number of contracts"}

    @staticmethod
    def period_iso(p, end=True):
        """«2026-Q3» → 2026-09-30 (отчёт нарастающим итогом), «2025» → 2025-12-31; начало — 1 января."""
        y, _, r = str(p).partition("-")
        if not end:
            return f"{y}-01-01"
        return f"{y}-" + {"Q1": "03-31", "Q2": "06-30", "H1": "06-30", "Q3": "09-30"}.get(r, "12-31")

    def dataset_ld(self, f, country_name, lang, history=None):
        code = f["country"]
        c = self.cfg["countries"].get(code, {})
        en = c.get("name_en") or country_name
        hist = history or [f]
        by_co = any(h.get("companies") for h in hist)
        metrics = sorted(({k for h in hist for k in (h.get("market") or {})}
                         | {k for h in hist for co in h.get("companies") or [] for k in (co.get("metrics") or {})})
                         - {"premiums_yoy", "claims_yoy", "assets_yoy"})
        org = {"@type": "Organization", "@id": self.base + "/#org", "name": self.cfg["brand"], "url": self.base + "/"}
        return {"@type": "Dataset", "@id": f"{self.base}/data/{code}.csv#dataset",
                "name": f"{en} insurance market statistics{' by insurer' if by_co else ''}, {period_en(hist[0]['period'])}–{period_en(f['period'])}",
                "alternateName": f"Страховой рынок: {c.get('name_ru', country_name)} — данные регулятора по компаниям",
                "description": (f"Insurance statistics for {en}: premiums, claims and balance-sheet figures by insurer and for "
                                f"the whole market, taken from official regulator publications and converted to one format. "
                                f"Each row links to the source document and its SHA-256 hash. Latest source: "
                                f"{translit(f['source']['title'])}. Reports are cumulative from the start of the year."),
                "url": f"{self.base}/{lang}/{code}/", "sameAs": f"{self.base}/{'en' if lang == 'ru' else 'ru'}/{code}/",
                "license": "https://creativecommons.org/licenses/by/4.0/", "isAccessibleForFree": True,
                "creator": org, "publisher": org, "isBasedOn": f["source"]["url"],
                "keywords": ["insurance", "insurance market", en, "Central Asia", "gross written premiums",
                             "claims paid", "insurers", "regulator statistics", "страхование", c.get("name_ru", "")],
                "temporalCoverage": f"{self.period_iso(hist[0]['period'], False)}/{self.period_iso(f['period'])}",
                "spatialCoverage": {"@type": "Place", "name": en},
                "variableMeasured": [self.METRIC_LD.get(k, k.replace("_", " ")) for k in metrics],
                "measurementTechnique": "Extraction from official regulator reports (PDF, XLSX, HTML), double-checked extraction",
                "inLanguage": ["ru", "en"], "dateModified": f["source"]["retrieved"][:10],
                "includedInDataCatalog": {"@type": "DataCatalog", "name": "Central Asia Insurance Market — open data",
                                          "url": f"{self.base}/ru/data/"},
                "distribution": [{"@type": "DataDownload", "encodingFormat": "text/csv",
                                  "contentUrl": f"{self.base}/data/{code}.csv"},
                                 {"@type": "DataDownload", "encodingFormat": "application/json",
                                  "contentUrl": f"{self.base}/data/{code}.json"}]}

    def methodology_page(self):
        text = "Откуда берутся цифры, как они проверяются и как сообщить об ошибке."
        self.render("methodology.html", "/ru/methodology/", "ru", "Как мы собираем данные",
                    "Откуда берутся цифры о страховом рынке Центральной Азии, как они проверяются и как сообщить об ошибке.",
                    [], alt={"ru": "/ru/methodology/", "en": "/ru/methodology/"}, text_for_ai=text)

    def articles_pages(self):
        kinds = {"reviews": ("Article", "Аналитика"), "news": ("NewsArticle", "Новости"), "guides": ("Article", "Гайды"),
                 "posts": ("Article", "Статьи компаний")}
        for kind, (schema, label) in kinds.items():
            items = self.articles[kind]
            for a in items:
                p = f"/ru/{kind}/{a['slug']}/"
                desc = re.sub(r"\s+", " ", re.sub(r"[#*_>\[\]()]", "", a["md"])).strip()[:200]
                ld = [{"@type": schema, "headline": a["meta"].get("title"), "datePublished": a["meta"].get("date"),
                       "dateModified": a["meta"].get("updated", a["meta"].get("date")), "inLanguage": "ru",
                       "author": {"@id": self.base + "/#org"}, "publisher": {"@id": self.base + "/#org"},
                       "mainEntityOfPage": self.base + p,
                       **({"isBasedOn": a["meta"]["source_url"]} if a["meta"].get("source_url") else {})}]
                faq = faq_from_md(a["md"])
                if faq:
                    ld.append({"@type": "FAQPage", "mainEntity": [
                        {"@type": "Question", "name": x["q"], "acceptedAnswer": {"@type": "Answer", "text": x["a"]}} for x in faq]})
                pic = None
                if self.og_ok:
                    pic = f"/og/{kind}-{a['slug']}.png"
                    code = a["meta"].get("country")
                    og.article_card(OUT / pic.lstrip("/"), kind=label, title=a["meta"].get("title", a["slug"]),
                                    date=date_ru(a["meta"].get("date")),
                                    code=code if code in art.ORDER else None)
                if kind == "posts":
                    cos = [c for c in self.registry if c["id"] == a["meta"].get("company_id")]
                else:
                    cos = [c for c in self.registry if mentions(a, c)][:6]
                self.render("article.html", p, "ru", a["meta"].get("title", a["slug"]), desc, ld,
                            alt={"ru": p, "en": p}, text_for_ai=a["md"], a=a, kind=kind, label=label, cos=cos,
                            og_image=pic, partner_key=a["meta"].get("country") if kind == "news" else None)
            self.render("list.html", f"/ru/{kind}/", "ru", label, f"{label} CAIM", [],
                        alt={"ru": f"/ru/{kind}/", "en": f"/ru/{kind}/"}, items=items, kind=kind, label=label)


    # ---------- каталог компаний ----------
    def build_directory(self) -> list[dict]:
        """Реестр регуляторов + данные индекса. Каждая лицензированная компания получает карточку."""
        rows = []
        ranked = {code: r["rows"] for code, r in self.ranks.items() if r}
        profs = profiles.load(CONTENT / "companies" / "profiles", {c["id"] for c in self.registry})
        matches = {}
        for code in {c["country"] for c in self.registry}:
            matches.update(match_rows([c for c in self.registry if c["country"] == code], ranked.get(code, [])))
        for c in self.registry:
            match = matches.get(c["id"])
            prof = profiles.view(profs[c["id"]]) if c["id"] in profs else None
            rows.append({**c, "ranked": match, "profile": prof,
                         "featured": bool(prof and prof["tier"] == "extended"),
                         "news": [a for a in self.articles["news"] if mentions(a, c)][:6],
                         "posts": [a for a in self.articles["posts"] if a["meta"].get("company_id") == c["id"]][:6],
                         "analysis": [{"kind": k, "a": a} for k in ("reviews", "guides") for a in self.articles[k] if mentions(a, c)][:4]})
        # Компании из отчётов регулятора, которых нет в реестре (реестр ещё не загружен) — тоже в каталог
        known = {(r["country"], r["ranked"]["id"]) for r in rows if r["ranked"]}
        for code, rs in ranked.items():
            for x in rs:
                if (code, x["id"]) not in known:
                    rows.append({"id": f"{code}-{x['id']}", "name": x["name"], "short_name": x["name"], "country": code,
                                 "type": None, "website": None, "status": "active", "source_url": None,
                                 "ranked": x, "profile": None, "featured": False,
                                 "news": [a for a in self.articles["news"] if mentions(a, {"name": x["name"], "short_name": x["name"]})][:6],
                                 "posts": [], "analysis": []})
        order = list(self.cfg["countries"])
        # Как и в таблицах стран — по размеру премий; компании без отчётности — по алфавиту ниже.
        # Платный профиль место в списке не меняет.
        prem = lambda r: ((r["ranked"] or {}).get("metrics") or {}).get("premiums")
        rows.sort(key=lambda r: (order.index(r["country"]) if r["country"] in order else 99, prem(r) is None,
                                 -(prem(r) or 0), (r.get("short_name") or r["name"]).lower()))
        return rows

    def directory_counts(self) -> list[dict]:
        out = []
        for code, c in self.cfg["countries"].items():
            n = sum(1 for r in self.directory if r["country"] == code and r.get("status") != "revoked")
            out.append({"code": code, "name": c["name_ru"], "n": n})
        return out

    def companies_pages(self):
        title = "Страховые компании Центральной Азии: каталог по реестрам регуляторов"
        desc = "Все лицензированные страховщики, перестраховщики и брокеры Казахстана, Узбекистана, Кыргызстана, Таджикистана и Туркменистана."
        text = " ".join(f"{r['name']} ({self.cfg['countries'].get(r['country'], {}).get('name_ru', '')})." for r in self.directory)
        self.render("companies.html", "/ru/companies/", "ru", title, desc,
                    [{"@type": "ItemList", "numberOfItems": len(self.directory)}],
                    alt={"ru": "/ru/companies/", "en": "/en/companies/"}, text_for_ai=text,
                    rows=self.directory, counts=self.directory_counts(), types=TYPE_RU)
        for r in self.directory:
            p = f"/ru/companies/{r['id']}/"
            cname = self.cfg["countries"].get(r["country"], {}).get("name_ru", "")
            d = f"{r['name']} — {TYPE_RU.get(r.get('type'), 'страховая компания')}, {cname}. Лицензия, показатели по данным регулятора, новости."
            pr = r["profile"] or {}
            web = pr.get("website") or r.get("website")
            pld = profiles.json_ld(pr) if pr.get("fresh") else {}
            addr = {"@type": "PostalAddress", "addressCountry": r["country"].upper()}
            if pld.pop("address_text", None):
                addr["streetAddress"] = pr["address"]
            ld = [{"@type": "Organization", "name": r["name"], **({"url": web} if web else {}), "address": addr, **pld}]
            rk = self.ranks.get(r["country"])
            # история показателей по всем опубликованным отчётам (раньше была на отдельной странице)
            series = []
            if r["ranked"]:
                for f in sorted((f for f in self.facts if f["country"] == r["country"]), key=lambda f: period_key(f["period"])):
                    for comp in f["companies"]:
                        if comp.get("id") == r["ranked"]["id"]:
                            series.append({"period": f["period"], "m": comp.get("metrics") or {}})
                x = r["ranked"]
                d = (f"{r['name']} — {TYPE_RU.get(r.get('type'), 'страховая компания')}, {cname}. "
                     f"{x['rank']}-е место по премиям из {x.get('of') or len(rk['rows'])}"
                     f"{' (' + x['group_ru'].lower() + ')' if x.get('group_ru') else ''} за {period_words(rk['period'])}, "
                     f"уровень выплат {pct(x['raw']['payout_ratio'])}. Лицензия, история показателей, новости.")
            self.render("company_card.html", p, "ru", f"{r.get('short_name') or r['name']} — карточка компании", d, ld,
                        alt={"ru": p, "en": f"/en/companies/{r['id']}/"}, text_for_ai=d + (" Сведения компании: " + r["profile"]["description_ru"] if r["profile"] and r["profile"]["description_ru"] else ""),
                        r=r, cname=cname, rk=rk, types=TYPE_RU, series=series, METRIC=METRIC,
                        lic=[e for e in self.licenses["events"] if e.get("company_id") == r["id"]], LIC_KIND=LIC_KIND,
                        reg_ids={c["id"] for c in self.registry},
                        og_image=f"/og/{r['country']}.png" if (OUT / "og" / f"{r['country']}.png").exists() else None)

        self.companies_pages_en()

    def companies_pages_en(self):
        """Английский каталог и карточки: те же данные регулятора, подписи и числа по-английски."""
        en_name = lambda r: (r.get("short_name") or r["name"])
        title = "Insurance companies of Central Asia: directory based on regulator registers"
        desc = ("All licensed insurers, reinsurers and brokers of Kazakhstan, Uzbekistan, Kyrgyzstan, Tajikistan "
                "and Turkmenistan, with regulator figures and licence history.")
        self.render("companies_en.html", "/en/companies/", "en", title, desc,
                    [{"@type": "ItemList", "numberOfItems": len(self.directory)}],
                    alt={"ru": "/ru/companies/", "en": "/en/companies/"},
                    text_for_ai=" ".join(f"{translit(en_name(r))} ({self.cfg['countries'].get(r['country'], {}).get('name_en', '')})." for r in self.directory),
                    rows=self.directory, TYPE_EN=TYPE_EN, REG_EN=REG_EN)
        for r in self.directory:
            p = f"/en/companies/{r['id']}/"
            c = self.cfg["countries"].get(r["country"], {})
            name = en_name(r)
            shown = translit(name) if has_cyr(name) else name
            rk = self.ranks.get(r["country"])
            series = []
            if r["ranked"]:
                for f in sorted((f for f in self.facts if f["country"] == r["country"]), key=lambda f: period_key(f["period"])):
                    for comp in f["companies"]:
                        if comp.get("id") == r["ranked"]["id"]:
                            series.append({"period": f["period"], "m": comp.get("metrics") or {}})
            d = f"{shown} — {TYPE_EN.get(r.get('type'), 'insurance company')}, {c.get('name_en', '')}. Licence status"
            if r["ranked"]:
                x = r["ranked"]
                d += (f", rank {x['rank']} of {x.get('of') or len(rk['rows'])} by gross premiums for {period_en(rk['period'])}, "
                      f"claims ratio {pct_en(x['raw']['payout_ratio'])}")
            d += ", regulator figures and licence history."
            pr = r["profile"] or {}
            web = pr.get("website") or r.get("website")
            ld = [{"@type": "Organization", "name": shown, "alternateName": r["name"], **({"url": web} if web else {}),
                   "address": {"@type": "PostalAddress", "addressCountry": r["country"].upper()}}]
            self.render("company_card_en.html", p, "en", f"{shown} — company profile", d, ld,
                        alt={"ru": f"/ru/companies/{r['id']}/", "en": p},
                        text_for_ai=d + (" " + pr["description_en"] if pr.get("description_en") else ""),
                        r=r, c=c, shown=shown, rk=rk, series=series, METRIC=METRIC, TYPE_EN=TYPE_EN, REG_EN=REG_EN,
                        LIC_KIND_EN=LIC_KIND_EN, lic=[e for e in self.licenses["events"] if e.get("company_id") == r["id"]],
                        og_image=f"/og/{r['country']}.png" if (OUT / "og" / f"{r['country']}.png").exists() else None)

    # ---------- сравнение компаний ----------
    def companies_compare_data(self) -> dict:
        out = {}
        for code, r in self.ranks.items():
            if not r or not r.get("rows"):
                continue
            f = r["facts"]
            keys = [k for k in METRIC if any(x["metrics"].get(k) is not None for x in r["rows"])]
            rows = []
            for x in sorted(r["rows"], key=lambda x: -(x["metrics"].get("premiums") or 0)):
                rows.append({"id": x["id"], "n": x["name"], "u": self.env.globals["card_url"](code, x["id"]),
                             "g": x.get("group_ru") or "", "rank": x["rank"], "of": x.get("of"),
                             "m": {k: x["metrics"].get(k) for k in keys},
                             "share": x["raw"].get("scale"), "growth": x["raw"].get("growth"),
                             "payout": x["raw"].get("payout_ratio")})
            out[code] = {"name": self.cfg["countries"][code]["name_ru"], "period": r["period"],
                         "period_ru": period_words(r["period"]), "unit": UNIT_RU.get(f.get("unit"), ""),
                         "currency": f.get("currency"), "src": {"t": f["source"]["title"], "u": f["source"]["url"]},
                         "keys": [[k, METRIC[k][0]] for k in keys], "rows": rows,
                         "split": any(x.get("group_ru") for x in r["rows"])}
        return out

    def companies_compare_page(self):
        data = self.companies_compare_data()
        if not data:
            return
        title = "Сравнить страховые компании: премии, выплаты и другие цифры регулятора"
        desc = ("Выберите до четырёх страховых компаний одной страны и сравните их показатели из последнего "
                "отчёта регулятора: премии, доля рынка, выплаты, рост, активы и капитал.")
        self.render("companies_compare.html", "/ru/companies/compare/", "ru", title, desc,
                    [{"@type": "BreadcrumbList", "itemListElement": [
                        {"@type": "ListItem", "position": 1, "name": "Главная", "item": self.base + "/"},
                        {"@type": "ListItem", "position": 2, "name": "Компании", "item": self.base + "/ru/companies/"},
                        {"@type": "ListItem", "position": 3, "name": "Сравнение компаний", "item": self.base + "/ru/companies/compare/"}]}],
                    alt={"ru": "/ru/companies/compare/", "en": "/ru/companies/compare/"},
                    data=data, data_json=json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/"))

    # ---------- справочник обязательного страхования ----------
    def compulsory_page(self):
        p = CONTENT / "compulsory.yaml"
        if not p.exists():
            return
        d = yaml.safe_load(p.read_text(encoding="utf-8"))
        d["countries"] = {k: v for k, v in d["countries"].items() if k in self.cfg["countries"] and v.get("items")}
        title = "Обязательное страхование в Казахстане, Узбекистане, Кыргызстане и Таджикистане: виды и законы"
        desc = "Справочник обязательных видов страхования в Центральной Азии: кто обязан страховать и каким законом это установлено, со ссылками на официальные базы правовых актов."
        text = " ".join(f"{self.cfg['countries'][k]['name_ru']}: " + "; ".join(f"{i['name']} — {i['law']}" for i in v["items"]) + "."
                        for k, v in d["countries"].items())
        self.render("compulsory.html", "/ru/obyazatelnoe-strahovanie/", "ru", title, desc,
                    [{"@type": "BreadcrumbList", "itemListElement": [
                        {"@type": "ListItem", "position": 1, "name": "Главная", "item": self.base + "/"},
                        {"@type": "ListItem", "position": 2, "name": "Обязательное страхование", "item": self.base + "/ru/obyazatelnoe-strahovanie/"}]}],
                    alt={"ru": "/ru/obyazatelnoe-strahovanie/", "en": "/ru/obyazatelnoe-strahovanie/"}, text_for_ai=text,
                    d=d, cls_codes=set(self.classes))

    # ---------- лицензионные события ----------
    def licenses_page(self):
        d = self.licenses
        if not d["events"]:
            return
        codes = [c for c in self.cfg["countries"] if any(e["country"] == c for e in d["events"])]
        counts = {c: {} for c in codes}
        for e in d["events"]:
            counts[e["country"]][e["kind"]] = counts[e["country"]].get(e["kind"], 0) + 1
        years = sorted({e["date"][:4] for e in d["events"]}, reverse=True)
        title = "Лицензии страховщиков Центральной Азии: выдача, приостановление и отзыв"
        desc = ("Лицензионные события страхового рынка Казахстана, Узбекистана, Кыргызстана и Таджикистана с 2025 года: "
                "новые лицензии, приостановления, отзывы — по сообщениям регуляторов, со ссылками.")
        text = " ".join(f"{e['date']}: {e['company']} ({self.cfg['countries'][e['country']]['name_ru']}) — "
                        f"{LIC_KIND[e['kind']]}. {e['text_ru']}" for e in d["events"])
        self.render("licenses.html", "/ru/litsenzii/", "ru", title, desc,
                    [{"@type": "BreadcrumbList", "itemListElement": [
                        {"@type": "ListItem", "position": 1, "name": "Главная", "item": self.base + "/"},
                        {"@type": "ListItem", "position": 2, "name": "Лицензии", "item": self.base + "/ru/litsenzii/"}]}],
                    alt={"ru": "/ru/litsenzii/", "en": "/ru/litsenzii/"}, text_for_ai=text,
                    d=d, codes=codes, counts=counts, years=years, LIC_KIND=LIC_KIND,
                    card_ids={r["id"] for r in self.directory})

    # ---------- профиль компании: форма подтверждения и образец ----------
    def confirm_page(self):
        cos = [{"id": c["id"], "n": c.get("short_name") or c["name"], "c": self.cfg["countries"][c["country"]]["name_ru"],
                "w": c.get("website") or ""}
               for c in self.registry if c.get("status") != "revoked" and c["country"] in self.cfg["countries"]]
        self.render("confirm.html", "/ru/companies/podtverdit/", "ru", "Подтвердить карточку компании",
                    "Компания бесплатно подтверждает сведения о себе в каталоге CAIM: логотип, сайт, контакты, короткое описание.",
                    [], alt={"ru": "/ru/companies/podtverdit/", "en": "/ru/companies/podtverdit/"}, noindex=True,
                    cos=cos)

    def sample_profile_page(self):
        p = CONTENT / "companies" / "sample.yaml"
        if not p.exists():
            return
        d = yaml.safe_load(p.read_text(encoding="utf-8"))
        prof = profiles.view(profiles.validate("obrazec", d["profile"]), today=profiles._d(d["profile"]["confirmed"], "", ""))
        r = {**d["company"], "id": "obrazec", "ranked": None, "news": [], "profile": prof, "status": "active"}
        self.render("company_card.html", "/ru/companies/obrazec/", "ru", "Образец расширенного профиля компании",
                    "Как выглядит расширенный профиль страховой компании в каталоге CAIM. Компания вымышленная.",
                    [], alt={"ru": "/ru/companies/obrazec/", "en": "/ru/companies/obrazec/"}, noindex=True,
                    r=r, cname="Образец", rk=None, types=TYPE_RU, series=[], METRIC=METRIC, lic=[], LIC_KIND=LIC_KIND,
                    reg_ids=set(), sample=True)

    # ---------- админка ----------
    def admin_page(self):
        """/admin/: оболочка админки и снимок данных сайта на момент сборки. Доступ закрывает
        functions/admin/_middleware.js (пароль); в sitemap и поиск по сайту не попадает."""
        src = HERE / "admin"
        if not src.exists():
            return
        dst = OUT / "admin"
        dst.mkdir(parents=True, exist_ok=True)
        for f in src.iterdir():
            if f.suffix in (".js", ".css"):
                shutil.copy(f, dst / f.name)
        ver = hashlib.sha256(b"".join(f.read_bytes() for f in sorted(src.iterdir()) if f.suffix in (".js", ".css"))).hexdigest()[:10]
        raw_profiles = {}
        pdir = CONTENT / "companies" / "profiles"
        for f in sorted(pdir.glob("*.yaml")) if pdir.exists() else []:
            raw_profiles[f.stem] = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
        card = {r["id"] for r in self.directory}
        companies = [{"id": c["id"], "name": c["name"], "short": c.get("short_name") or c["name"], "country": c["country"],
                      "type": c.get("type"), "status": c.get("status"), "website": c.get("website"),
                      "aliases": c.get("aliases") or [], "card": c["id"] in card,
                      "ranked": any(d["id"] == c["id"] and d["ranked"] for d in self.directory)}
                     for c in self.registry]
        fresh = {}
        for code in self.cfg["countries"]:
            fs = [f for f in self.facts if f["country"] == code]
            if not fs:
                continue
            last = max(fs, key=lambda f: period_key(f["period"]))
            by_co = [f for f in fs if f.get("companies")]
            fresh[code] = {"period": last["period"], "source": (last.get("source") or {}).get("title"),
                           "url": (last.get("source") or {}).get("url"),
                           "retrieved": max(((f.get("source") or {}).get("retrieved") or "") for f in fs)[:10],
                           "companies_period": max(by_co, key=lambda f: period_key(f["period"]))["period"] if by_co else None}
        arts = {k: [{"slug": a["slug"], "title": a["meta"].get("title", a["slug"]), "date": str(a["meta"].get("date", "")),
                     "country": a["meta"].get("country"), "file": f"content/{k}/ru/{a['slug']}.md", "url": f"/ru/{k}/{a['slug']}/"}
                    for a in self.articles[k]] for k in self.articles}
        last_run = HERE.parent / "data" / "last_run.md"
        data = {
            "built": date.today().isoformat(),
            "countries": {k: {"name": v["name_ru"], "regulator": v.get("regulator_ru")} for k, v in self.cfg["countries"].items()},
            "types": {k or "": v for k, v in TYPE_RU.items()},
            "companies": companies,
            "registry_as_of": str((yaml.safe_load((CONTENT / "companies" / "registry.yaml").read_text(encoding="utf-8")) or {}).get("as_of", "")),
            "profiles": raw_profiles,
            "limits": {"description": profiles.LIMITS, "bio": profiles.BIO_LIMIT, "products": profiles.MAX_PRODUCTS,
                       "banned": list(profiles.BANNED), "confirmed_days": profiles.CONFIRMED_DAYS},
            "licenses": {"checked": self.licenses.get("checked"), "since": self.licenses.get("since"),
                         "events": self.licenses["events"], "kinds": LIC_KIND},
            "fresh": fresh,
            "articles": arts,
            "last_run": last_run.read_text(encoding="utf-8")[:4000] if last_run.exists() else "",
            "contact_email": self.cfg["contact_email"],
        }
        (dst / "data.json").write_text(json.dumps(data, ensure_ascii=False, default=str), encoding="utf-8")
        self.write("/admin/", self.env.get_template("admin.html").render(cfg=self.cfg, ver=ver))

    # ---------- цифра недели ----------
    def week_figure(self, today: date | None = None, exclude: str | None = None) -> dict | None:
        """Одна цифра из свежего отчёта регулятора. Если за последние 7 дней пришёл новый отчёт — берём его,
        иначе по неделе года чередуем последние отчёты стран. Только то, что прямо следует из отчёта."""
        today = today or date.today()
        cands = []
        for code in self.cfg["countries"]:
            r = self.ranks.get(code)
            if not r:
                continue
            f = r["facts"]
            mk = f.get("market") or {}
            if not mk.get("premiums"):
                continue
            y, _, rest = r["period"].partition("-")
            prev = next((g for g in self.facts if g["country"] == code and g["period"] == f"{int(y) - 1}{'-' + rest if rest else ''}"), None)
            pm = (prev or {}).get("market") or {}
            name = self.cfg["countries"][code]
            when = period_words(r["period"])
            item = {"code": code, "period": r["period"], "source": f["source"], "retrieved": (f["source"].get("retrieved") or "")[:10]}
            g = (mk["premiums_yoy"] / 100 if mk.get("premiums_yoy") is not None
                 else (mk["premiums"] / pm["premiums"] - 1) if pm.get("premiums") and not _rounded(pm["premiums"]) else None)
            prev_when = period_words(f"{int(y) - 1}{'-' + rest if rest else ''}")
            if g is not None:
                item.update(value=signed_pct(g), label=f"{'Рост' if g >= 0 else 'Снижение'} страховых премий за год",
                            text=f"{name['name_ru']}, {when} к {prev_when}: страховщики собрали "
                                 f"{' '.join(compact(mk['premiums'], f.get('unit'))).strip()} {f.get('currency')}")
            elif mk.get("claims_paid") is not None:
                item.update(value=pct(mk["claims_paid"] / mk["premiums"]), label="Уровень выплат",
                            text=f"{name['name_ru']}, {when}: доля премий, вернувшаяся клиентам в виде выплат")
            else:
                continue
            cands.append(item)
        if not cands:
            return None
        # страна из полосы ключевых цифр ниже уже показана — берём другую, если есть
        cands = [c for c in cands if c["code"] != exclude] or cands
        cands.sort(key=lambda c: c["retrieved"], reverse=True)
        fresh = [c for c in cands if c["retrieved"] and (today - date.fromisoformat(c["retrieved"])).days <= 7]
        if fresh:
            return fresh[0]
        return cands[today.isocalendar()[1] % len(cands)]

    # ---------- сравнение рынков в долларах ----------
    def compare_data(self) -> list[dict]:
        rates = fx.load()
        codes = list(self.cfg["countries"])
        by = {(f["country"], f["period"]): f for f in self.facts if f["country"] in codes}
        periods = sorted({p for (_, p) in by}, key=period_key, reverse=True)
        out = []
        for p in periods:
            rows = []
            for code in codes:
                f = by.get((code, p))
                mk = (f or {}).get("market") or {}
                if not mk.get("premiums"):
                    continue
                mult = {"one": 1e-6, "thousand": 1e-3, "million": 1, "billion": 1e3}.get(f.get("unit"), None)
                fxr = fx.rate(rates, f.get("currency"), fx.period_end(p))
                y, _, rest = p.partition("-")
                prev = by.get((code, f"{int(y) - 1}{'-' + rest if rest else ''}"))
                pm = (prev or {}).get("market") or {}
                g = (mk["premiums_yoy"] / 100 if mk.get("premiums_yoy") is not None
                     else (mk["premiums"] / pm["premiums"] - 1) if pm.get("premiums") and not _rounded(pm["premiums"]) else None)
                usd = lambda v: (v * mult / fxr["rate"]) if (v is not None and fxr and mult) else None
                rows.append({"code": code, "name": self.cfg["countries"][code]["name_ru"], "currency": f.get("currency"),
                             "unit": f.get("unit"), "premiums": mk["premiums"], "claims": mk.get("claims_paid"),
                             "fx": fxr, "premiums_usd": usd(mk["premiums"]), "claims_usd": usd(mk.get("claims_paid")),
                             "payout": (mk["claims_paid"] / mk["premiums"]) if mk.get("claims_paid") is not None else None,
                             "growth": g, "source": f["source"]})
            if len(rows) < 3:   # сравнение двух стран из пяти мало что говорит о регионе
                continue
            total = sum(r["premiums_usd"] or 0 for r in rows)
            top = max((r["premiums_usd"] or 0) for r in rows) or 1
            for r in rows:
                r["share"] = (r["premiums_usd"] / total) if r["premiums_usd"] and total else None
                r["bar"] = (r["premiums_usd"] or 0) / top
            rows.sort(key=lambda r: -(r["premiums_usd"] or 0))
            out.append({"period": p, "rows": rows, "n": len(rows), "end": fx.period_end(p)})
        return out

    def compare_page(self):
        data = self.compare_data()
        if not data:
            return
        full = max(d["n"] for d in data)
        default = next(d["period"] for d in data if d["n"] == full)
        title = "Страховые рынки Центральной Азии в долларах: сравнение стран"
        desc = ("Премии, выплаты, уровень выплат и рост рынков Казахстана, Узбекистана, Кыргызстана и Таджикистана "
                "за один период, в долларах США по официальным курсам центральных банков.")
        d0 = next(d for d in data if d["period"] == default)
        text = f"Сравнение рынков за {period_words(default)} в долларах США: " + " ".join(
            f"{r['name']} — премии {fmt(r['premiums_usd'])} млн USD, уровень выплат {pct(r['payout'])}." for r in d0["rows"])
        self.render("compare.html", "/ru/compare/", "ru", title, desc,
                    [{"@type": "BreadcrumbList", "itemListElement": [
                        {"@type": "ListItem", "position": 1, "name": "Главная", "item": self.base + "/"},
                        {"@type": "ListItem", "position": 2, "name": "Сравнение рынков", "item": self.base + "/ru/compare/"}]}],
                    alt={"ru": "/ru/compare/", "en": "/ru/compare/"}, text_for_ai=text,
                    data=data, default=default, period_words=period_words, **self.depth_table())

    def depth_table(self) -> dict:
        years = sorted({rows[0]["year"] for rows in self.depth.values() if rows}, reverse=True)
        if not years:
            return {"depth_rows": [], "depth_year": None, "missing_depth": ""}
        y = years[0]
        rows = [{**rr, "code": code, "name": self.cfg["countries"][code]["name_ru"]}
                for code, lst in self.depth.items() for rr in lst if rr["year"] == y and code in self.cfg["countries"]]
        rows.sort(key=lambda r: -(r["penetration"] or 0))
        have = {r["code"] for r in rows}
        miss = [c["name_ru"] for k, c in self.cfg["countries"].items() if k not in have and k in {f["country"] for f in self.facts}]
        return {"depth_rows": rows, "depth_year": y, "missing_depth": ", ".join(miss)}

    # ---------- поиск в шапке ----------
    def find_index(self):
        """Лёгкий индекс для поиска в шапке: страны, компании (кириллица и латиница), материалы."""
        items = [{"t": c["name_ru"], "s": "Страна", "u": f"/ru/{code}/", "k": f"{code} {c.get('name_en', '')} {c['regulator_ru']}"}
                 for code, c in self.cfg["countries"].items()]
        items.append({"t": "Сравнение рынков в долларах", "s": "Раздел", "u": "/ru/compare/", "k": "compare usd доллар сравнение"})
        items.append({"t": "Лицензии: выдача, приостановление, отзыв", "s": "Хроника", "u": "/ru/litsenzii/", "k": "лицензия отзыв приостановление выдача лишение license revoked suspended"})
        items.append({"t": "Обязательное страхование: виды и законы", "s": "Справочник", "u": "/ru/obyazatelnoe-strahovanie/", "k": "обязательное страхование осаго огпо втс закон compulsory insurance"})
        items.append({"t": "Сравнить страховые компании", "s": "Раздел", "u": "/ru/companies/compare/", "k": "сравнение компаний compare companies"})
        for r in self.directory:
            names = {r["name"], r.get("short_name") or "", r.get("name_en") or "", (r["ranked"] or {}).get("name_full") or ""}
            items.append({"t": r.get("short_name") or r["name"], "s": "Компания · " + self.cfg["countries"].get(r["country"], {}).get("name_ru", ""),
                          "u": f"/ru/companies/{r['id']}/", "k": " ".join(n for n in names if n)})
        for kind, label in (("news", "Новость"), ("reviews", "Обзор"), ("guides", "Гайд")):
            for a in self.articles[kind]:
                items.append({"t": a["meta"].get("title", ""), "s": f"{label} · {date_ru(a['meta'].get('date', ''))}",
                              "u": f"/ru/{kind}/{a['slug']}/", "k": ""})
        (OUT / "find.json").write_text(json.dumps(items, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    # ---------- мероприятия ----------
    def upcoming_events(self) -> list[dict]:
        today = date.today().isoformat()
        return [e for e in self.events if e.get("status") != "past" and (e.get("date_end") or e["sort"]) >= today[:7]]

    def events_page(self):
        today = date.today().isoformat()
        up = self.upcoming_events()
        past = [e for e in self.events if e not in up]
        past.sort(key=lambda e: e["sort"], reverse=True)
        months: dict[str, list] = {}
        for e in up:
            key = e["sort"][:7] if e["sort"] != "9999" else "later"
            months.setdefault(key, []).append(e)
        ld = [{"@type": "Event", "name": e["title_ru"], "startDate": e["date_start"],
               **({"endDate": e["date_end"]} if e.get("date_end") else {}),
               "location": {"@type": "Place", "name": e.get("city_ru") or "", "address": e.get("city_ru") or ""},
               "organizer": {"@type": "Organization", "name": e.get("organizer_ru") or ""},
               **({"url": e["url"]} if e.get("url") else {})}
              for e in up if e.get("date_start") and e.get("status") == "confirmed"]
        text = " ".join(f"{e['title_ru']}: {e.get('date_text_ru') or e.get('date_start')}, {e.get('city_ru') or ''}. {e.get('summary_ru') or ''}"
                        for e in self.events)
        self.render("events.html", "/ru/events/", "ru", "Страховые мероприятия Центральной Азии: календарь форумов и конференций",
                    "Форумы, конференции и вебинары страхового рынка Казахстана, Узбекистана, Кыргызстана, Таджикистана и Туркменистана.",
                    ld, alt={"ru": "/ru/events/", "en": "/ru/events/"}, text_for_ai=text,
                    months=months, past=past, today=today, month_ru=MONTH_RU)

    def partners_page(self):
        self.render("partners.html", "/ru/partners/", "ru", "Партнёрам: вебинары, спонсорские отчёты, карточки компаний",
                    "Форматы сотрудничества с Central Asia Insurance Market и правила, которые защищают независимость данных.",
                    [], alt={"ru": "/ru/partners/", "en": "/ru/partners/"},
                    text_for_ai="Форматы: вебинары, спонсорские отчёты, расширенные карточки компаний, конференции.")

    def about_page(self):
        self.render("about.html", "/ru/about/", "ru", "О проекте CAIM: редакционная политика и источники",
                    "Кто делает CAIM, откуда данные, как исправляются ошибки, как ресурс использует ИИ.", [],
                    alt={"ru": "/ru/about/", "en": "/ru/about/"},
                    text_for_ai=self.cfg["editorial"]["owner_disclosure_ru"], sources=_sources_public())

    def datasets(self, facts):
        d = OUT / "data"
        d.mkdir(exist_ok=True)
        by_c: dict[str, list] = {}
        for f in facts:
            by_c.setdefault(f["country"], []).append(f)
        rows_all = []
        for code, fs in by_c.items():
            rows = []
            for f in sorted(fs, key=lambda x: period_key(x["period"])):
                for comp in f["companies"]:
                    for k, v in (comp.get("metrics") or {}).items():
                        rows.append({"country": code, "period": f["period"], "period_type": f.get("period_type"),
                                     "company_id": comp.get("id"), "company": comp["name"], "metric": k, "value": v,
                                     "unit": f.get("unit"), "currency": f.get("currency"),
                                     "source_url": f["source"]["url"], "retrieved": f["source"]["retrieved"],
                                     "source_sha256": f["source"]["sha256"]})
            rows_all += rows
            (d / f"{code}.json").write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
            buf = io.StringIO()
            if rows:
                w = csv.DictWriter(buf, fieldnames=list(rows[0]))
                w.writeheader()
                w.writerows(rows)
            (d / f"{code}.csv").write_text(buf.getvalue(), encoding="utf-8")
        (d / "all.json").write_text(json.dumps(rows_all, ensure_ascii=False), encoding="utf-8")
        self.render("data.html", "/ru/data/", "ru", "Открытые данные о страховании в Центральной Азии (CSV, JSON)",
                    "Нормализованная статистика регуляторов по всем страховым компаниям региона. Лицензия CC BY 4.0.",
                    [{"@type": "DataCatalog", "@id": self.base + "/ru/data/#catalog",
                      "name": "Central Asia Insurance Market — open data",
                      "description": "Insurance statistics of Central Asian regulators by insurer, in CSV and JSON. CC BY 4.0.",
                      "url": self.base + "/ru/data/", "license": "https://creativecommons.org/licenses/by/4.0/",
                      "publisher": {"@id": self.base + "/#org"}, "inLanguage": ["ru", "en"],
                      "dataset": [{"@id": f"{self.base}/data/{code}.csv#dataset"} for code in sorted(by_c)
                                  if code in self.cfg["countries"] and (OUT / "ru" / code / "index.html").exists()]}],
                    alt={"ru": "/ru/data/", "en": "/ru/data/"}, codes=sorted(by_c))

    def seo_files(self):
        b = self.base
        # sitemap с hreflang
        urls = []
        for p in self.pages:
            alts = "".join(f'<xhtml:link rel="alternate" hreflang="{l}" href="{b}{u}"/>' for l, u in p["alt"].items())
            urls.append(f"<url><loc>{b}{html.escape(p['path'])}</loc>{alts}</url>")
        (OUT / "sitemap.xml").write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
            'xmlns:xhtml="http://www.w3.org/1999/xhtml">' + "".join(urls) + "</urlset>", encoding="utf-8")
        # robots: открыты все поисковые и ИИ-боты — нам нужно, чтобы нас цитировали
        bots = ["GPTBot", "OAI-SearchBot", "ChatGPT-User", "ClaudeBot", "Claude-SearchBot", "PerplexityBot",
                "Google-Extended", "Googlebot", "Bingbot", "YandexBot", "Applebot-Extended"]
        (OUT / "robots.txt").write_text("".join(f"User-agent: {x}\nAllow: /\nDisallow: /admin/\nDisallow: /api/\n\n" for x in bots) +
                                        f"User-agent: *\nAllow: /\nDisallow: /admin/\nDisallow: /api/\n\nSitemap: {b}/sitemap.xml\n", encoding="utf-8")
        # llms.txt — краткая карта для языковых моделей
        lines = [f"# {self.cfg['brand']}", "", f"> {self.cfg['tagline_en']}. {self.cfg['tagline_ru']}.", "",
                 "Data is normalized from official regulator publications; every figure links to its source document.",
                 f"Cite as: {self.cfg['brand']} ({b}), with the page URL and data period.", "", "## Key pages"]
        for p in self.pages:
            if p["lang"] == "ru" or p["path"] == "/en/":
                lines.append(f"- [{p['title']}]({b}{p['path']}): {p['description'][:160]}")
        lines += ["", "## Data", f"- [All data JSON]({b}/data/all.json)",
                  *[f"- [{c} CSV]({b}/data/{c}.csv)" for c in self.cfg["countries"]]]
        (OUT / "llms.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
        (OUT / "llms-full.txt").write_text("\n\n".join(f"# {c['title']}\nURL: {c['url']}\n\n{c['text']}" for c in self.chunks),
                                           encoding="utf-8")
        # RSS
        news = self.articles["news"][:30] + self.articles["reviews"][:10]
        items = "".join(f"<item><title>{html.escape(a['meta'].get('title', ''))}</title>"
                        f"<link>{b}/ru/{'news' if a in self.articles['news'] else 'reviews'}/{a['slug']}/</link>"
                        f"<pubDate>{a['meta'].get('date', '')}</pubDate></item>" for a in news)
        (OUT / "rss.xml").write_text(f'<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel>'
                                     f"<title>{self.cfg['brand']}</title><link>{b}/</link>"
                                     f"<description>{html.escape(self.cfg['tagline_ru'])}</description>{items}</channel></rss>",
                                     encoding="utf-8")
        # Ленты «Новый отчёт регулятора»: общая и по каждой стране — на них можно подписаться в любом RSS-ридере
        (OUT / "rss").mkdir(exist_ok=True)
        rep = sorted((f for f in self.facts if f["country"] in self.cfg["countries"]),
                     key=lambda f: (f["source"].get("retrieved") or "", period_key(f["period"])), reverse=True)
        def feed(fs, title, link):
            it = "".join(
                f"<item><title>{html.escape(self.cfg['countries'][f['country']]['name_ru'] + ': ' + period_words(f['period']) + ' — новые данные регулятора')}</title>"
                f"<link>{b}/ru/{f['country']}/</link><guid isPermaLink=\"false\">{f['country']}-{f['period']}-{f['source'].get('sha256', '')[:12]}</guid>"
                f"<description>{html.escape(f['source']['title'])}</description>"
                f"<pubDate>{_rfc822(f['source'].get('retrieved'))}</pubDate></item>" for f in fs[:40])
            return (f'<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>{html.escape(title)}</title>'
                    f"<link>{b}{link}</link><description>{html.escape(title)}</description>{it}</channel></rss>")
        (OUT / "rss" / "reports.xml").write_text(feed(rep, f"{self.cfg['brand']}: новые отчёты регуляторов", "/"), encoding="utf-8")
        for code, c in self.cfg["countries"].items():
            (OUT / "rss" / f"reports-{code}.xml").write_text(
                feed([f for f in rep if f["country"] == code], f"Новые отчёты регулятора: {c['name_ru']}", f"/ru/{code}/"),
                encoding="utf-8")
        # старые адреса страниц компаний внутри страны → единая карточка (301)
        (OUT / "_redirects").write_text("".join(f"{a} {b} 301\n" for a, b in self.redirects), encoding="utf-8")
        (OUT / "_headers").write_text("/*\n  X-Content-Type-Options: nosniff\n  Referrer-Policy: strict-origin-when-cross-origin\n"
                                      # не immutable: сразу после деплоя край CDN может на минуту отдать прежний файл
                                      # под новым ?v= — тогда ошибка живёт не год, а час
                                      "/static/*\n  Cache-Control: public, max-age=3600\n"
                                      "/admin/*\n  Cache-Control: no-store\n  X-Robots-Tag: noindex, nofollow\n"
                                      "/data/*\n  Access-Control-Allow-Origin: *\n", encoding="utf-8")


TYPE_RU = {"life": "страхование жизни", "nonlife": "общее страхование", "reinsurer": "перестраховщик",
           "broker": "страховой брокер", "state": "государственный страховщик", None: "страховая компания"}
MONTH_RU = ["январь", "февраль", "март", "апрель", "май", "июнь", "июль", "август", "сентябрь", "октябрь", "ноябрь", "декабрь"]
_STOP = re.compile(r"\b(ао|оао|зао|ооо|чсп|чск|сп|ск|стк|страховая|страховой|компания|компании|страхования|"
                   r"jsc|llc|insurance|company|corp|ic|группа|акционерное|общество|aj|qk|mqst|eisk|"
                   r"sugurta|kompaniyasi|tashkiloti|ojsc|cjsc|кСЖ|ксж|кк|зимс|дк|по|жизни|страхованию|дочерняя|организация)\b")


def _norm(name: str) -> str:
    n = re.sub(r"[‘’ʻʼ`']", "", (name or "").lower())
    n = re.sub(r"[«»\"“”.,()\-–]", " ", n)
    return re.sub(r"\s+", " ", _STOP.sub(" ", n)).strip()


def match_rows(regs: list[dict], ranked: list[dict]) -> dict:
    """Сопоставляет записи реестра с компаниями из отчётности: сначала точное совпадение имени,
    затем вхождение. Каждая компания отчётности достаётся одной записи реестра."""
    out, used = {}, set()
    names = lambda r: ({_norm(r.get("short_name") or ""), _norm(r.get("name") or "")}
                       | {_norm(a) for a in r.get("aliases") or []}) - {""}
    # страхование жизни и общее не путаются: «КСЖ Евразия» и «СК Евразия» — разные компании
    same_kind = lambda r, x: not (r.get("type") in ("life", "nonlife") and x.get("kind") in ("life", "nonlife")
                                  and r["type"] != x["kind"])
    for exact in (True, False):
        for r in regs:
            if r["id"] in out:
                continue
            best = None
            for x in ranked:
                if x["id"] in used or not same_kind(r, x):
                    continue
                a = _norm(x["name"])
                for b in names(r):
                    ok = a == b if exact else (len(b) >= 4 and (b in a.split() or b == a or a.startswith(b + " ")) or
                                               (len(a) >= 4 and (a in b.split() or b.startswith(a + " "))))
                    if ok and (best is None or abs(len(a) - len(b)) < best[0]):
                        best = (abs(len(a) - len(b)), x)
            if best:
                out[r["id"]] = best[1]
                used.add(best[1]["id"])
    return out


_GEO = {"казахстан", "узбекистан", "кыргызстан", "киргизия", "таджикистан", "туркменистан", "kazakhstan",
        "uzbekistan", "kyrgyzstan", "tajikistan", "turkmenistan", "азия", "central asia"}


def mentions(article: dict, reg: dict) -> bool:
    """Компания упомянута в материале: название целым словом, не совпадающее с названием страны
    («СК Кыргызстан» не должна находиться в каждой новости о Кыргызстане, Omad — в Nomad)."""
    ac = article["meta"].get("country")
    if ac and reg.get("country") and ac in ("kz", "uz", "kg", "tj", "tm") and ac != reg["country"]:
        return False  # материал о другой стране: одноимённые компании («НСК» есть в KZ и KG) не путаем
    text = None
    for raw in [reg.get("short_name") or reg.get("name") or "", *(reg.get("aliases") or [])]:
        b = _norm(raw)
        # аббревиатура из трёх заглавных («НСК») — тоже имя; прочие короткие слова слишком общие
        if b in _GEO or len(b) < 3 or (len(b) == 3 and (not ac or not re.fullmatch(r"[A-ZА-ЯЁ]{3}", raw.strip()))):
            continue
        if text is None:
            text = _norm(article["meta"].get("title", "") + " " + article["md"][:4000])
        if re.search(r"(?<![\w])" + re.escape(b) + r"(?![\w])", text):
            return True
    return False


def load_events() -> list[dict]:
    p = CONTENT / "events" / "events.yaml"
    if not p.exists():
        return []
    ev = (yaml.safe_load(p.read_text(encoding="utf-8")) or {}).get("events") or []
    stems = ["январ", "феврал", "март", "апрел", "ма[йя]", "июн", "июл", "август", "сентябр", "октябр", "ноябр", "декабр"]
    for e in ev:
        for k in ("date_start", "date_end"):
            if e.get(k) is not None:
                e[k] = str(e[k])[:10]
        txt = (e.get("date_text_ru") or "").lower()
        # Короткая подпись без пояснений в скобках: «июнь 2027, ожидается (…)» → «июнь 2027»
        e["when_ru"] = re.split(r"[,(]", e.get("date_text_ru") or "")[0].strip()
        if e.get("date_start"):
            e["year"], e["m"] = int(e["date_start"][:4]), int(e["date_start"][5:7])
        else:
            mi = next((i for i, st in enumerate(stems) if re.search(st, txt.split("(")[0])), None)
            yr = re.search(r"20\d\d", txt)
            e["m"] = mi + 1 if mi is not None else None
            e["year"] = int(yr.group()) if yr else None
        e["sort"] = e.get("date_start") or (f"{e['year']}-{e['m']:02d}-99" if e["year"] and e["m"] else "9999")
    ev.sort(key=lambda e: e["sort"])
    return ev


def load_registry() -> list[dict]:
    p = CONTENT / "companies" / "registry.yaml"
    if not p.exists():
        return []
    return (yaml.safe_load(p.read_text(encoding="utf-8")) or {}).get("companies") or []


LIC_KIND = {"issued": "Выдана лицензия", "extended": "Добавлены классы", "reissued": "Переоформлена",
            "suspended": "Приостановлена", "resumed": "Возобновлена", "revoked": "Отозвана или прекращена",
            "partial": "Отозвана в части"}


def load_licenses(known_ids: set | None = None) -> dict:
    """content/licenses.yaml: события по сообщениям регуляторов, новые сверху."""
    p = CONTENT / "licenses.yaml"
    if not p.exists():
        return {"events": []}
    d = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    ev = d.get("events") or []
    for e in ev:
        if e["kind"] not in LIC_KIND:
            raise ValueError(f"licenses.yaml: неизвестный kind {e['kind']}")
        if known_ids is not None and e.get("company_id") and e["company_id"] not in known_ids:
            raise ValueError(f"licenses.yaml: нет компании {e['company_id']} в реестре")
    ev.sort(key=lambda e: e["date"], reverse=True)
    d["events"] = ev
    return d


def _sources_public():
    from pipeline.common import sources
    return [s for s in sources() if s["trust"] in ("A", "B")]


if __name__ == "__main__":
    n = Site(demo="--demo" in sys.argv).build()
    print(f"Собрано страниц: {n} → {OUT}")
