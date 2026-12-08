"""ИИ-редакция с защитой от выдуманных цифр.

Главный риск автоматического финансового медиа — ИИ «придумает» число. Поэтому:
  1) модель получает только проверенные факты (JSON) и пишет текст строго по ним;
  2) grounding_check() извлекает из текста ВСЕ числа и сверяет каждое с фактами
     (с учётом округления, процентов и единиц);
  3) текст с хотя бы одним неподтверждённым числом не публикуется — модель переписывает,
     а после 3 неудач материал уходит вам на одобрение.
"""
from __future__ import annotations

import datetime as dt
import json
import re

from . import llm
from .common import CONTENT, site_config

NUM = re.compile(r"(?<![\w.])(\d{1,3}(?:[   ]\d{3})+|\d+)(?:[.,](\d+))?\s*(%|процент\w*)?")
ALLOWED_FREE = {str(y) for y in range(2000, 2041)} | {str(i) for i in range(0, 13)}


def _values(obj) -> list[float]:
    out = []
    if isinstance(obj, dict):
        for v in obj.values():
            out += _values(v)
    elif isinstance(obj, list):
        for v in obj:
            out += _values(v)
    elif isinstance(obj, (int, float)) and not isinstance(obj, bool):
        out.append(float(obj))
    return out


def derived_values(facts: dict) -> list[float]:
    """Все числа, которые допустимо упоминать: исходные + производные (доли, коэффициенты, изменения)."""
    money = _values({k: facts.get(k) for k in ("market", "companies", "previous")})
    other = _values({k: facts.get(k) for k in ("ranking_by_premiums", "derived")})
    vals = set(money) | set(other)
    for v in money:  # перевод тыс./млн./млрд. — только для денежных сумм, не для баллов и долей
        for scale in (1e-3, 1e-6, 1e-9, 1e3, 1e6):
            vals.add(v * scale)
    for v in list(_values(facts.get("derived", {}))):
        vals.add(v * 100)  # доли → проценты
    return sorted(vals)


def grounding_check(text: str, facts: dict) -> list[str]:
    allowed = derived_values(facts)
    bad = []
    body = re.sub(r"\[[^\]]*\]\([^)]*\)", "", text)  # ссылки не проверяем
    for m in NUM.finditer(body):
        intpart = re.sub(r"[   ]", "", m.group(1))
        raw = intpart + ("." + m.group(2) if m.group(2) else "")
        if raw in ALLOWED_FREE and not m.group(3):
            continue
        x = float(raw)
        decimals = len(m.group(2) or "")
        tol = max(0.5 * 10 ** -decimals, abs(x) * 0.005)
        if not any(abs(x - a) <= tol for a in allowed):
            bad.append(m.group(0).strip())
    return bad


def enrich(country_rank: dict) -> dict:
    """Готовит факты для текста, включая заранее посчитанные производные показатели."""
    f = country_rank["facts"]
    market = f.get("market") or {}
    derived = {}
    if market.get("premiums") and market.get("claims_paid"):
        derived["market_payout_ratio_pct"] = round(market["claims_paid"] / market["premiums"] * 100, 1)
    rows = country_rank["rows"]
    if rows and market.get("premiums"):
        top3 = sum(r["metrics"].get("premiums") or 0 for r in rows[:3])
        derived["top3_share_pct"] = round(top3 / market["premiums"] * 100, 1)
    for r in rows:
        if r["raw"]["payout_ratio"] is not None:
            derived[f"payout_pct::{r['id']}"] = round(r["raw"]["payout_ratio"] * 100, 1)
        if r["raw"]["growth"] is not None:
            derived[f"growth_pct::{r['id']}"] = round(r["raw"]["growth"] * 100, 1)
        if r["raw"]["scale"] is not None:
            derived[f"share_pct::{r['id']}"] = round(r["raw"]["scale"] * 100, 1)
    return {
        "country": f["country"], "period": f["period"], "currency": f.get("currency"), "unit": f.get("unit"),
        "market": market,
        "companies": [{"name": c["name"], "metrics": c.get("metrics")} for c in f["companies"]],
        "ranking_by_premiums": [{"rank": r["rank"], "name": r["name"]} for r in rows],
        "derived": derived,
        "source": f["source"],
    }


SYSTEM = """Ты — редактор независимого аналитического издания о страховании в Центральной Азии.
Пишешь сухо, точно и полезно, как Reuters или Bloomberg. Без оценочных эпитетов и рекламы.
Не ставишь компаниям оценок и не называешь их надёжными или ненадёжными — только цифры регулятора.
Используешь ТОЛЬКО числа из переданных фактов, ничего не досчитываешь сам: все проценты и доли
уже посчитаны в поле derived. Если данных нет — так и пишешь. Не даёшь инвестиционных советов."""


def quarterly_review(country_rank: dict, country_name: str, max_attempts: int = 3) -> dict:
    facts = enrich(country_rank)
    cfg = site_config()["llm"]
    prompt = f"""Напиши аналитический обзор страхового рынка ({country_name}) за период {facts['period']}.
Структура (Markdown, заголовки ##):
1. Краткий вывод — 3 пункта с главными цифрами (это блок, который будут цитировать ИИ-поисковики).
2. Рынок в цифрах — премии, выплаты, уровень выплат.
3. Крупнейшие компании и концентрация рынка (по премиям, без оценок надёжности).
4. Что это значит для клиентов — 3 практических совета без цифр.
5. Вопросы и ответы — 4 коротких вопроса, которые люди задают поисковикам, с ответами из фактов.
В конце строка: «Источник данных: {facts['source']['title']}».
Единица измерения сумм: {facts['unit']} {facts['currency']} — пиши явно (например, «тыс. сомони»).

Факты (JSON):
{json.dumps(facts, ensure_ascii=False)}"""
    feedback = ""
    for attempt in range(max_attempts):
        text = llm.ask(prompt + feedback, model=cfg["write_model"], system=SYSTEM, max_tokens=5000)
        bad = grounding_check(text, facts)
        if not bad:
            return {"text": text, "approved": True, "attempts": attempt + 1}
        feedback = ("\n\nВ прошлой версии были числа, которых нет в фактах: " + ", ".join(bad[:20]) +
                    ". Убери их или замени на числа из фактов.")
    return {"text": text, "approved": False, "unverified_numbers": bad, "attempts": max_attempts}


def save_article(kind: str, slug: str, title: str, body: str, meta: dict, lang: str = "ru") -> str:
    folder = CONTENT / kind / lang
    folder.mkdir(parents=True, exist_ok=True)
    fm = {"title": title, "date": dt.date.today().isoformat(), **meta}
    head = "---\n" + "\n".join(f"{k}: {json.dumps(v, ensure_ascii=False)}" for k, v in fm.items()) + "\n---\n\n"
    path = folder / f"{slug}.md"
    path.write_text(head + body.strip() + "\n", encoding="utf-8")
    return str(path)
