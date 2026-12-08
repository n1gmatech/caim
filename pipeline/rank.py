"""Расчёт индекса надёжности строго по config/methodology.yaml. Детерминированно, без ИИ:
один и тот же вход всегда даёт один и тот же рейтинг — это важно для доверия и споров с компаниями."""
from __future__ import annotations

import math

from .common import all_facts, methodology, period_key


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


def indicator_score(name: str, cfg: dict, value: float, group: str | None = None) -> float:
    if name == "payout_ratio":
        # У страховщиков жизни большая часть премий уходит в резервы на будущие выплаты
        # (накопительные полисы, аннуитеты), поэтому их нормальный уровень выплат ниже
        lo, hi = cfg.get("best_band_life", cfg["best_band"]) if group == "life" else cfg["best_band"]
        if lo <= value <= hi:
            return 100.0
        dist = (lo - value) / lo if value < lo else (value - hi) / hi
        return max(0.0, 100.0 * (1 - dist))
    if cfg.get("log_scale"):
        return max(0.0, min(100.0, 100.0 * (1 + math.log10(max(value, 1e-4)) / 3)))  # 0.1%→0, 100%→100
    cap = cfg.get("cap", 1.0)
    if name == "growth":
        return max(0.0, min(100.0, 50.0 + 50.0 * value / cap))
    return max(0.0, min(100.0, 100.0 * value / cap))


def peer_groups(companies: list[dict]) -> dict:
    """Компании жизни и общего страхования сравниваются каждая со своими, если регулятор
    указывает тип (по Казахстану). Где тип неизвестен — одна общая группа."""
    kinds = {c.get("kind") for c in companies}
    if kinds == {"life", "nonlife"}:
        return {k: [c for c in companies if c.get("kind") == k] for k in ("nonlife", "life")}
    return {None: companies}


def rank_country(f: dict, prev_year: dict | None, meth: dict) -> list[dict]:
    rows = []
    groups = peer_groups(f["companies"])
    for group, comps in groups.items():
        rows += _rank_group(f, comps, group, prev_year, meth, len(groups) > 1)
    return rows


def _rank_group(f: dict, companies: list[dict], group, prev_year: dict | None, meth: dict, split: bool) -> list[dict]:
    # доля — внутри своей группы, если рынок разделён; иначе — от всего рынка
    market_prem = (None if split else _n((f.get("market") or {}).get("premiums"))) or \
        sum(_n((c.get("metrics") or {}).get("premiums")) or 0 for c in companies)
    prev = {c.get("id"): c for c in (prev_year or {}).get("companies", [])}
    rows = []
    for c in companies:
        m = c.get("metrics") or {}
        if any(_n(m.get(k)) is None for k in meth["min_required"]):
            continue
        prem, claims = _n(m.get("premiums")), _n(m.get("claims_paid"))
        cap = _n(m.get("equity")) or _n(m.get("charter_capital"))
        liab = _n(m.get("liabilities")) or _n(m.get("reserves"))  # где обязательства не публикуются
        raw = {
            "payout_ratio": claims / prem if prem and claims is not None else None,
            "capital_strength": cap / liab if cap and liab else None,
            "scale": prem / market_prem if prem and market_prem else None,
            "growth": None,
        }
        pp = _n(((prev.get(c.get("id")) or {}).get("metrics") or {}).get("premiums"))
        if pp and prem:
            raw["growth"] = prem / pp - 1
        parts, wsum = {}, 0.0
        for name, cfg in meth["indicators"].items():
            if raw[name] is None:
                continue
            parts[name] = round(indicator_score(name, cfg, raw[name], group), 1)
            wsum += cfg["weight"]
        if not parts:
            continue
        score = sum(parts[k] * meth["indicators"][k]["weight"] for k in parts) / wsum
        grade = next(g for g in meth["grades"] if score >= g["min"])
        rows.append({"id": c["id"], "name": c["name"], "kind": c.get("kind"), "group": group or "",
                     "group_ru": GROUP_RU.get(group), "score": round(score, 1),
                     "grade": grade["label"], "grade_ru": grade["ru"],
                     "raw": {k: (round(v, 4) if v is not None else None) for k, v in raw.items()},
                     "parts": parts,
                     "missing": [k for k in meth["indicators"] if k not in parts],
                     "metrics": m})
    # Сайт не выставляет оценок: место в списке = место по премиям. Баллы считаются только для
    # внутренней аналитики и на страницах не показываются.
    rows.sort(key=lambda r: -(_n(r["metrics"].get("premiums")) or 0))
    for i, r in enumerate(rows, 1):
        r["rank"] = i
        r["of"] = len(rows)
    return rows


def compute() -> dict:
    facts = all_facts()
    meth = methodology()
    out = {}
    for country, f in latest_by_country(facts).items():
        out[country] = {"period": f["period"], "facts": f,
                        "rows": rank_country(f, same_period_last_year(facts, f), meth)}
    return out
