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


def indicator_score(name: str, cfg: dict, value: float) -> float:
    if name == "payout_ratio":
        lo, hi = cfg["best_band"]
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


def rank_country(f: dict, prev_year: dict | None, meth: dict) -> list[dict]:
    market_prem = _n((f.get("market") or {}).get("premiums")) or \
        sum(_n((c.get("metrics") or {}).get("premiums")) or 0 for c in f["companies"])
    prev = {c.get("id"): c for c in (prev_year or {}).get("companies", [])}
    rows = []
    for c in f["companies"]:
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
            parts[name] = round(indicator_score(name, cfg, raw[name]), 1)
            wsum += cfg["weight"]
        if not parts:
            continue
        score = sum(parts[k] * meth["indicators"][k]["weight"] for k in parts) / wsum
        grade = next(g for g in meth["grades"] if score >= g["min"])
        rows.append({"id": c["id"], "name": c["name"], "kind": c.get("kind"), "score": round(score, 1),
                     "grade": grade["label"], "grade_ru": grade["ru"],
                     "raw": {k: (round(v, 4) if v is not None else None) for k, v in raw.items()},
                     "parts": parts,
                     "missing": [k for k in meth["indicators"] if k not in parts],
                     "metrics": m})
    rows.sort(key=lambda r: -r["score"])
    for i, r in enumerate(rows, 1):
        r["rank"] = i
    return rows


def compute() -> dict:
    facts = all_facts()
    meth = methodology()
    out = {}
    for country, f in latest_by_country(facts).items():
        out[country] = {"period": f["period"], "facts": f,
                        "rows": rank_country(f, same_period_last_year(facts, f), meth)}
    return out
