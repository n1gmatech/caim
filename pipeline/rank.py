"""Таблица компаний по последнему отчёту регулятора: место = место по размеру премий.

Сайт не ставит компаниям оценок, баллов и классов. Здесь считаются только простые доли,
которые прямо следуют из цифр регулятора: доля в премиях, уровень выплат (выплаты ÷ премии)
и рост премий к тому же периоду прошлого года. Детерминированно, без ИИ."""
from __future__ import annotations

from .common import all_facts, period_key


def _n(x):
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) else None


def latest_by_country(facts: list[dict]) -> dict[str, dict]:
    out = {}
    for f in facts:
        c = f["country"]
        if c not in out or period_key(f["period"]) > period_key(out[c]["period"]):
            out[c] = f
    return out


def same_period_last_year(facts: list[dict], f: dict) -> dict | None:
    y, n = period_key(f["period"])
    for g in facts:
        if g["country"] == f["country"] and period_key(g["period"]) == (y - 1, n) \
                and g.get("period_type") == f.get("period_type") and g.get("unit") == f.get("unit"):
            return g
    return None


GROUP_RU = {"nonlife": "Общее страхование", "life": "Страхование жизни"}


def peer_groups(companies: list[dict]) -> dict:
    """Если регулятор указывает тип компании (Казахстан), страхование жизни и общее показываются
    отдельными таблицами: у страховщиков жизни премии копятся в резервах, и доли удобнее считать
    внутри своей группы. Где тип неизвестен — одна общая таблица."""
    kinds = {c.get("kind") for c in companies}
    if kinds == {"life", "nonlife"}:
        return {k: [c for c in companies if c.get("kind") == k] for k in ("nonlife", "life")}
    return {None: companies}


def rank_country(f: dict, prev_year: dict | None = None) -> list[dict]:
    rows = []
    groups = peer_groups(f["companies"])
    for group, comps in groups.items():
        rows += _table(f, comps, group, prev_year, len(groups) > 1)
    return rows


def _table(f: dict, companies: list[dict], group, prev_year: dict | None, split: bool) -> list[dict]:
    # доля — внутри своей группы, если рынок разделён; иначе — от всего рынка
    market_prem = (None if split else _n((f.get("market") or {}).get("premiums"))) or \
        sum(_n((c.get("metrics") or {}).get("premiums")) or 0 for c in companies)
    prev = {c.get("id"): c for c in (prev_year or {}).get("companies", [])}
    rows = []
    for c in companies:
        m = c.get("metrics") or {}
        prem, claims = _n(m.get("premiums")), _n(m.get("claims_paid"))
        if prem is None:
            continue  # компания без премий за период в таблицу не попадает
        pp = _n(((prev.get(c.get("id")) or {}).get("metrics") or {}).get("premiums"))
        raw = {
            "payout_ratio": claims / prem if prem and claims is not None else None,
            "scale": prem / market_prem if prem and market_prem else None,
            "growth": prem / pp - 1 if pp and prem else None,
        }
        rows.append({"id": c["id"], "name": c["name"], "kind": c.get("kind"), "group": group or "",
                     "group_ru": GROUP_RU.get(group),
                     "raw": {k: (round(v, 4) if v is not None else None) for k, v in raw.items()},
                     "metrics": m})
    rows.sort(key=lambda r: -(_n(r["metrics"].get("premiums")) or 0))
    for i, r in enumerate(rows, 1):
        r["rank"] = i
        r["of"] = len(rows)
    return rows


def compute() -> dict:
    facts = all_facts()
    out = {}
    for country, f in latest_by_country(facts).items():
        out[country] = {"period": f["period"], "facts": f,
                        "rows": rank_country(f, same_period_last_year(facts, f))}
    return out
