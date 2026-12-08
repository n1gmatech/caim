"""Общие пути, загрузка конфигов, работа с фактами."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config"
DATA = ROOT / "data"
RAW = DATA / "raw"
FACTS = DATA / "facts"
COMPANIES = DATA / "companies"
CONTENT = ROOT / "content"
STATE = DATA / "state.json"


def load_yaml(path: Path):
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def site_config() -> dict:
    return load_yaml(CONFIG / "site.yaml")


def sources() -> list[dict]:
    return load_yaml(CONFIG / "sources.yaml")["sources"]


def methodology() -> dict:
    return load_yaml(CONFIG / "methodology.yaml")


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def slugify(text: str) -> str:
    table = str.maketrans({
        "а": "a", "б": "b", "в": "v", "г": "g", "ғ": "g", "д": "d", "е": "e", "ё": "e",
        "ж": "zh", "з": "z", "и": "i", "ӣ": "i", "й": "y", "к": "k", "қ": "q", "л": "l",
        "м": "m", "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
        "ӯ": "u", "ф": "f", "х": "kh", "ҳ": "h", "ц": "ts", "ч": "ch", "ҷ": "j", "ш": "sh",
        "щ": "sch", "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
        "ә": "a", "ө": "o", "ү": "u", "ң": "n", "і": "i",
    })
    s = text.lower().translate(table)
    s = re.sub(r"[«»\"'“”]", "", s)
    s = re.sub(r"\b(ooo|zao|oao|ao|ojsc|llc|jsc|gup|ao|so|sk|ск|со)\b", " ", s)
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s or "company"


def load_state() -> dict:
    if STATE.exists():
        return json.loads(STATE.read_text(encoding="utf-8"))
    return {"seen": {}, "spend_usd": {}, "news_seen": []}


def save_state(state: dict) -> None:
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


BALANCE_METRICS = ("assets", "liabilities", "equity", "charter_capital")


def normalize_units(d: dict) -> None:
    """Регуляторы печатают балансовые таблицы в тысячах, а премии — в миллионах. Если итог
    по рынку больше премий в 60+ раз и ровно в 1000 раз меньшее значение правдоподобно, показатель
    приводится к единице премий — и у рынка, и у каждой компании."""
    mk = d.get("market") or {}
    prem = mk.get("premiums")
    if not isinstance(prem, (int, float)) or prem <= 0:
        return
    for k in BALANCE_METRICS:
        v = mk.get(k)
        if not isinstance(v, (int, float)) or v <= 0:
            continue
        for f in (1000, 1_000_000):
            if v / prem > 60 and 0.005 <= v / f / prem <= 60:
                mk[k] = v / f
                for c in d.get("companies", []):
                    m = c.get("metrics") or {}
                    if isinstance(m.get(k), (int, float)):
                        m[k] = m[k] / f
                break


MONEY_METRICS = ("premiums", "claims_paid", "reinsurance_ceded", "assets", "liabilities", "equity", "reserves",
                 "net_premiums", "net_claims", "net_profit", "charter_capital")


def to_millions(d: dict) -> None:
    """Суммы в сомах или тысячах (Госфиннадзор КР печатает до тийына) показываются в миллионах,
    как у остальных стран: «866,2 млн», а не «866 198 958,9»."""
    f = {"one": 1e6, "thousand": 1e3}.get(d.get("unit"))
    if not f:
        return
    for m in [d.get("market") or {}] + [c.get("metrics") or {} for c in d.get("companies", [])]:
        for k in MONEY_METRICS:
            if isinstance(m.get(k), (int, float)):
                m[k] = round(m[k] / f, 1)
    d["unit"] = "million"


MIN_CONFIDENCE = 0.5  # ниже — цифры не показываются на сайте и не участвуют в расчётах


def all_facts() -> list[dict]:
    """Все нормализованные факты, отсортированные по стране и периоду."""
    out = []
    for p in sorted(FACTS.glob("*/*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(d.get("period"), str) or period_key(d["period"]) == (0, 0):
            continue  # повреждённый или неполный файл фактов не должен ломать сайт
        if (d.get("confidence") or 0) < MIN_CONFIDENCE:
            continue  # проходы не сошлись или проверки не пройдены: файл ждёт проверки и не публикуется
        normalize_units(d)
        to_millions(d)
        d["_path"] = str(p.relative_to(ROOT))
        out.append(d)
    return out


def period_key(period: str) -> tuple:
    """'2026-Q3' -> (2026, 3); '2026' -> (2026, 4); '2026-H1' -> (2026, 2)."""
    m = re.match(r"(\d{4})(?:-(Q|H)(\d))?", period)
    if not m:
        return (0, 0)
    y = int(m.group(1))
    if not m.group(2):
        return (y, 4)
    n = int(m.group(3))
    return (y, n * 2 if m.group(2) == "H" else n)
