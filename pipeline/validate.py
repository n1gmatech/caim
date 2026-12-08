"""Автоматический контроль качества данных — замена живого редактора-аналитика.

Проверки:
  - совпадение двух независимых извлечений (agreement)
  - сумма по компаниям ≈ итог по рынку
  - отрицательные и невозможные значения
  - уровень выплат в разумных пределах
  - резкие скачки относительно прошлого периода той же компании
Итог: score 0..1. Ниже порога из config — публикация ждёт ручного одобрения.
"""
from __future__ import annotations

import json

from .common import FACTS, period_key


def _num(x):
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) else None


def _reconcile_scale(a: dict, b: dict, fa: dict, fb: dict) -> None:
    """Отчёты регуляторов часто смешивают единицы (таблицы в тыс. и в млн).
    Если проходы разошлись ровно в 1000 раз, верным считается значение, которое не больше
    итога по рынку из первого прохода; оно записывается в первый проход."""
    scale = (1000, 0.001, 1_000_000, 0.000001)
    is_scaled = lambda r: any(abs(r - f) <= f * 0.001 for f in scale)
    # 1) Итоги рынка: верна та версия, что соизмерима с премиями рынка (не больше чем в 60 раз)
    mk = a.setdefault("market", {})
    fixed = {}
    prem = _num(mk.get("premiums")) or _num((b.get("market") or {}).get("premiums"))
    for k in list(fa):
        if k[0] != "__market__" or k[1] == "premiums" or k[1].endswith("_yoy"):
            continue
        x, y = _num(fa.get(k)), _num(fb.get(k))
        if not x or not y or not prem or not is_scaled(x / y):
            continue
        fit = lambda v: 0.005 <= abs(v) / prem <= 60
        if fit(y) and not fit(x):
            fa[k] = mk[k[1]] = y
            fixed[k[1]] = "b"  # таблица этого показателя в первом проходе в другой единице
        elif fit(x) and not fit(y):
            fb[k] = x
            fixed[k[1]] = "a"
    # 2) Компании: верна та версия, что не больше итога по рынку
    totals = {k: _num(v) for k, v in mk.items()}
    by_key = {}
    for c in a.get("companies", []):
        key = c["name"].lower().replace("«", "").replace("»", "").replace('"', "").strip()
        by_key[key] = c
    for k in list(fa):
        x, y = _num(fa.get(k)), _num(fb.get(k))
        if not x or not y or k[0] == "__market__":
            continue
        if not is_scaled(x / y):
            continue
        total = totals.get(k[1])
        if not total:
            continue
        ok_x, ok_y = abs(x) <= abs(total) * 1.001, abs(y) <= abs(total) * 1.001
        if ok_x and ok_y and k[1] in fixed:
            # обе версии меньше итога: верит тому проходу, чья единица подтвердилась на итоге рынка
            ok_x, ok_y = fixed[k[1]] == "a", fixed[k[1]] == "b"
        if ok_y and not ok_x:
            fa[k] = y
            by_key[k[0]].setdefault("metrics", {})[k[1]] = y
        elif ok_x and not ok_y:
            fb[k] = x


def agreement(a: dict, b: dict) -> dict:
    """Доля чисел, совпавших в двух проходах (по компании и показателю)."""
    def flat(d):
        out = {}
        for k, v in (d.get("market") or {}).items():
            out[("__market__", k)] = v
        for c in d.get("companies", []):
            key = c["name"].lower().replace("«", "").replace("»", "").replace('"', "").strip()
            for k, v in (c.get("metrics") or {}).items():
                out[(key, k)] = v
        return out
    fa, fb = flat(a), flat(b)
    _reconcile_scale(a, b, fa, fb)
    keys = set(fa) | set(fb)
    if not keys:
        return {"ratio": 0.0, "mismatches": ["пустое извлечение"]}
    ok, bad = 0, []
    for k in keys:
        x, y = _num(fa.get(k)), _num(fb.get(k))
        if (x is None or x == 0) and (y is None or y == 0):
            ok += 1  # «0» и прочерк в таблице — одно и то же
        elif x is not None and y is not None and abs(x - y) <= max(abs(x), abs(y)) * 0.001:
            ok += 1
        else:
            bad.append(f"{k[0]} / {k[1]}: {fa.get(k)} vs {fb.get(k)}")
    if a.get("period") != b.get("period"):
        bad.append(f"период: {a.get('period')} vs {b.get('period')}")
    return {"ratio": round(ok / len(keys), 3) * (0.5 if a.get("period") != b.get("period") else 1),
            "mismatches": bad}


def previous(country: str, period: str) -> dict | None:
    folder = FACTS / country
    if not folder.exists():
        return None
    older = [p for p in folder.glob("*.json") if period_key(p.stem) < period_key(period)]
    if not older:
        return None
    return json.loads(max(older, key=lambda p: period_key(p.stem)).read_text(encoding="utf-8"))


def check_facts(f: dict) -> dict:
    issues, penalty = [], 0.0
    comps = f.get("companies", [])
    if not f.get("period"):
        issues.append("не определён период")
        penalty += 0.5
    # 1. Невозможные значения
    for c in comps:
        for k, v in (c.get("metrics") or {}).items():
            v = _num(v)
            if v is not None and v < 0 and k not in ("equity", "net_profit", "net_claims") and not k.endswith("_yoy"):
                issues.append(f"{c['name']}: отрицательное {k}={v}")
                penalty += 0.1
        m = c.get("metrics") or {}
        p, cl = _num(m.get("premiums")), _num(m.get("claims_paid"))
        if p and cl is not None and cl / p > 3:
            issues.append(f"{c['name']}: выплаты в {cl / p:.1f} раза больше премий — проверить")
            penalty += 0.05
    # 2. Сумма по компаниям против итога
    for k, total in (f.get("market") or {}).items():
        if k.endswith("_yoy") or k.endswith("_ratio"):
            continue  # проценты не складываются
        total = _num(total)
        vals = [_num((c.get("metrics") or {}).get(k)) for c in comps]
        vals = [v for v in vals if v is not None]
        if total and len(vals) >= 3:
            s = sum(vals)
            diff = abs(s - total) / total
            if diff > 0.02:
                issues.append(f"сумма по компаниям ({s:,.1f}) отличается от итога ({total:,.1f}) "
                              f"по '{k}' на {diff:.1%}")
                penalty += min(0.3, diff)
    # 3. Скачки против прошлого периода
    prev = previous(f.get("country", ""), f.get("period") or "0000")
    if prev and prev.get("unit") == f.get("unit"):
        prev_by_id = {c.get("id"): c for c in prev.get("companies", [])}
        for c in comps:
            pc = prev_by_id.get(c.get("id"))
            if not pc:
                continue
            for k in ("assets", "charter_capital"):
                a, b = _num((pc.get("metrics") or {}).get(k)), _num((c.get("metrics") or {}).get(k))
                if a and b and (b / a > 4 or b / a < 0.25):
                    issues.append(f"{c['name']}: {k} изменился в {b / a:.1f} раза — проверить")
                    penalty += 0.05
    if not comps:
        mk = f.get("market") or {}
        p, cl = _num(mk.get("premiums")), _num(mk.get("claims_paid"))
        if not p:
            issues.append("нет данных ни по компаниям, ни по рынку")
            penalty += 0.4
        else:
            # Обзор регулятора только с итогами рынка — нормальный документ, без штрафа,
            # но с арифметическими проверками итогов.
            issues.append("только итоги рынка, без разбивки по компаниям")
            if p < 0 or (cl is not None and (cl < 0 or cl / p > 3)):
                issues.append(f"рынок: невозможные итоги (премии {p}, выплаты {cl})")
                penalty += 0.3
    return {"score": round(max(0.0, 1.0 - penalty), 3), "issues": issues}
