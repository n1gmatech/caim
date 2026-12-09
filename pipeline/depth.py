"""Глубина страхового рынка: проникновение, плотность, рост с поправкой на инфляцию.

Проникновение = премии за год / номинальный ВВП того же года.
Плотность     = премии за год / население на конец года (в национальной валюте и в долларах
                по официальному курсу центрального банка на конец года).
Реальный рост = (1 + номинальный рост премий) / (1 + инфляция декабрь к декабрю) − 1.
                Это приближение: премии собираются весь год, а инфляция взята на конец года.

Считается только за полные годы, где у регулятора есть годовые премии, а у статведомства —
ВВП, население и инфляция (config/macro.yaml). Прочие страны и годы не показываются.
"""
from __future__ import annotations

from . import fx
from .common import CONFIG, load_yaml

MULT = {"one": 1e-6, "thousand": 1e-3, "million": 1.0, "billion": 1e3}


def load() -> dict:
    p = CONFIG / "macro.yaml"
    return (load_yaml(p) or {}).get("years", {}) if p.exists() else {}


def _growth(cur: dict, prev: dict | None) -> float | None:
    mk = cur.get("market") or {}
    if mk.get("premiums_yoy") is not None:
        return mk["premiums_yoy"] / 100
    pm = (prev or {}).get("market") or {}
    if pm.get("premiums") and mk.get("premiums") and prev.get("unit") == cur.get("unit"):
        return mk["premiums"] / pm["premiums"] - 1
    return None


def compute(facts: list[dict], macro: dict | None = None, rates: dict | None = None) -> dict:
    """{страна: [{year, penetration, density, density_usd, growth, real_growth, ...}, ...]} — новые годы первыми."""
    macro = load() if macro is None else macro
    rates = fx.load() if rates is None else rates
    by = {(f["country"], f["period"]): f for f in facts}
    out: dict[str, list[dict]] = {}
    for code, years in macro.items():
        for year, m in sorted(years.items(), reverse=True):
            year = str(year)
            f = by.get((code, year))
            mk = (f or {}).get("market") or {}
            mult = MULT.get((f or {}).get("unit"))
            if not mk.get("premiums") or mult is None:
                continue
            prem_m = mk["premiums"] * mult          # млн в национальной валюте
            row = {"year": year, "currency": f.get("currency"), "premiums_million": prem_m,
                   "source": f.get("source") or {}, "macro": m,
                   "penetration": None, "density": None, "density_usd": None, "fx": None,
                   "growth": _growth(f, by.get((code, str(int(year) - 1)))), "real_growth": None}
            if m.get("gdp_million"):
                row["penetration"] = prem_m / m["gdp_million"]
            if m.get("population"):
                row["density"] = prem_m * 1e6 / m["population"]
                r = fx.rate(rates, f.get("currency"), f"{year}-12-31")
                if r and r.get("rate"):
                    row["fx"] = r
                    row["density_usd"] = row["density"] / r["rate"]
            if row["growth"] is not None and m.get("cpi_dec_dec") is not None:
                row["real_growth"] = (1 + row["growth"]) / (1 + m["cpi_dec_dec"] / 100) - 1
            out.setdefault(code, []).append(row)
    return out
