"""Профили компаний: content/companies/profiles/<id реестра>.yaml.

Две ступени:
- confirmed — «Подтверждённая карточка», бесплатно: компания подтверждает сведения о себе с корпоративной почты.
- extended — «Расширенный профиль», платно до paid_until: руководство, продукты, рейтинги, отчётность, контакты.

Профиль ничего не меняет в цифрах регулятора и в порядке компаний. Истёкший расширенный профиль
показывается как подтверждённая карточка; сведения старше 12 месяцев теряют пометку «подтверждены».
"""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import yaml

TIERS = ("confirmed", "extended")
CONFIRMED_DAYS = 365
LIMITS = {"description_ru": {"confirmed": 300, "extended": 1500}, "description_en": {"confirmed": 400, "extended": 2000}}
BIO_LIMIT = 400
MAX_PRODUCTS = 10
BANNED = ("гарантированн", "лучш", "№1", "номер один", "самая надёжн", "самая надежн", "доходность до")


class ProfileError(ValueError):
    pass


def _url(v, field, pid):
    if v and not str(v).startswith(("https://", "http://", "/")):
        raise ProfileError(f"{pid}: {field} — нужна ссылка https://")


def _d(v, field, pid) -> date | None:
    if v in (None, ""):
        return None
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v))
    except ValueError:
        raise ProfileError(f"{pid}: {field} — дата в виде ГГГГ-ММ-ДД")


def validate(pid: str, p: dict) -> dict:
    """Проверяет профиль и приводит поля к одному виду. Ошибка — исключение: сборка не пропустит профиль с нарушением."""
    tier = p.get("tier")
    if tier not in TIERS:
        raise ProfileError(f"{pid}: tier — confirmed или extended")
    p["confirmed"] = _d(p.get("confirmed"), "confirmed", pid)
    if not p["confirmed"]:
        raise ProfileError(f"{pid}: confirmed — дата подтверждения компанией")
    p["paid_until"] = _d(p.get("paid_until"), "paid_until", pid)
    if tier == "extended" and not p["paid_until"]:
        raise ProfileError(f"{pid}: у расширенного профиля нужен paid_until")
    for f in ("website", "logo", "disclosure_url"):
        _url(p.get(f), f, pid)
    for s in p.get("social") or []:
        _url(s.get("url"), "social.url", pid)
    for f, lim in LIMITS.items():
        if p.get(f) and len(p[f]) > lim["extended"]:
            raise ProfileError(f"{pid}: {f} длиннее {lim['extended']} знаков")
    text = " ".join(str(p.get(f) or "") for f in ("description_ru", "description_en")).lower()
    text += " " + " ".join(str(x.get("name", "")) + " " + str(x.get("note_ru", "")) for x in p.get("products") or []).lower()
    for w in BANNED:
        if w in text:
            raise ProfileError(f"{pid}: недопустимое утверждение «{w}…» — только проверяемые факты, без превосходных степеней и обещаний доходности")
    for m in p.get("management") or []:
        if m.get("photo") and m.get("consent") is not True:
            raise ProfileError(f"{pid}: фото {m.get('name')} — только с письменным согласием (consent: true)")
        if m.get("bio_ru") and m.get("consent") is not True:
            raise ProfileError(f"{pid}: биография {m.get('name')} — только с письменным согласием (consent: true)")
        if len(m.get("bio_ru") or "") > BIO_LIMIT:
            raise ProfileError(f"{pid}: биография {m.get('name')} длиннее {BIO_LIMIT} знаков")
        _url(m.get("photo"), "management.photo", pid)
    if len(p.get("products") or []) > MAX_PRODUCTS:
        raise ProfileError(f"{pid}: продуктов больше {MAX_PRODUCTS}")
    for x in p.get("products") or []:
        _url(x.get("url"), "products.url", pid)
    for r in p.get("ratings") or []:
        for f in ("agency", "rating", "date", "url"):
            if not r.get(f):
                raise ProfileError(f"{pid}: у рейтинга нужны agency, rating, date, url")
        r["date"] = _d(r["date"], "ratings.date", pid)
        _url(r["url"], "ratings.url", pid)
    for r in p.get("reports") or []:
        if not r.get("url"):
            raise ProfileError(f"{pid}: у документа отчётности нужна ссылка")
        _url(r["url"], "reports.url", pid)
    for r in p.get("company_data") or []:
        if not r.get("source_url"):
            raise ProfileError(f"{pid}: у данных компании нужен source_url (аудированная отчётность)")
        _url(r["source_url"], "company_data.source_url", pid)
    return p


def view(p: dict, today: date | None = None) -> dict:
    """Что показывать сегодня: ступень с учётом срока оплаты и давности подтверждения."""
    today = today or date.today()
    tier = p["tier"]
    if tier == "extended" and p["paid_until"] < today:
        tier = "confirmed"
    fresh = today - p["confirmed"] <= timedelta(days=CONFIRMED_DAYS)
    out = {k: p.get(k) for k in ("logo", "website", "phone", "email", "address", "founded", "social",
                                  "disclosure_url", "description_en", "confirmed")}
    out["tier"], out["fresh"] = tier, fresh
    lim = LIMITS["description_ru"][tier]
    d = (p.get("description_ru") or "").strip()
    out["description_ru"] = d if len(d) <= lim else d[:lim].rsplit(" ", 1)[0] + "…"
    if tier == "confirmed":
        out["description_en"] = None
    if tier == "extended":
        for k in ("management", "products", "ratings", "reinsurance_ru", "reports", "contacts", "company_data"):
            out[k] = p.get(k)
        out["ratings"] = [r for r in (p.get("ratings") or []) if not r.get("withdrawn")]
    return out


def load(folder: Path, known_ids: set | None = None) -> dict[str, dict]:
    """Все профили папки: id → проверенный профиль. Неизвестный id или ошибка формата останавливают сборку."""
    out = {}
    if not folder.exists():
        return out
    for f in sorted(folder.glob("*.yaml")):
        pid = f.stem
        if known_ids is not None and pid not in known_ids:
            raise ProfileError(f"{pid}: такой компании нет в реестре")
        p = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
        if p.get("hidden"):
            continue
        out[pid] = validate(pid, p)
    return out


def json_ld(p: dict) -> dict:
    """Поля Organization из профиля — для поисковиков и ИИ-ассистентов."""
    o = {}
    for k_src, k_ld in (("logo", "logo"), ("phone", "telephone"), ("email", "email"), ("founded", "foundingDate")):
        if p.get(k_src):
            o[k_ld] = str(p[k_src])
    if p.get("address"):
        o["address_text"] = p["address"]
    same = [s["url"] for s in p.get("social") or [] if s.get("url")]
    if same:
        o["sameAs"] = same
    return o
