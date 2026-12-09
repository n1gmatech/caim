"""Профили компаний: проверка формата, сроки, образец."""
import sys
from datetime import date
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "site"))
import profiles  # noqa: E402

BASE = {"tier": "confirmed", "confirmed": "2026-12-01", "website": "https://x.kz", "description_ru": "Страхование с 2001 года."}


def test_confirmed_ok_and_view():
    p = profiles.validate("x", dict(BASE))
    v = profiles.view(p, today=date(2026, 12, 9))
    assert v["tier"] == "confirmed" and v["fresh"] and v["description_en"] is None


def test_confirmed_goes_stale_after_year():
    p = profiles.validate("x", dict(BASE))
    assert not profiles.view(p, today=date(2028, 1, 1))["fresh"]


def test_extended_expires_to_confirmed_and_trims_text():
    p = profiles.validate("x", {**BASE, "tier": "extended", "paid_until": "2027-01-31", "description_ru": "слово " * 100,
                                "management": [{"name": "А", "role": "CEO", "consent": True}]})
    assert profiles.view(p, today=date(2027, 1, 1))["management"]
    v = profiles.view(p, today=date(2027, 2, 1))
    assert v["tier"] == "confirmed" and "management" not in v and len(v["description_ru"]) <= 301


@pytest.mark.parametrize("bad", [
    {"tier": "gold"},
    {"confirmed": None},
    {"tier": "extended"},  # нет paid_until
    {"website": "x.kz"},
    {"description_ru": "Лучшая страховая компания"},
    {"tier": "extended", "paid_until": "2027-01-01", "management": [{"name": "А", "photo": "https://x/a.jpg"}]},
    {"tier": "extended", "paid_until": "2027-01-01", "ratings": [{"agency": "S&P", "rating": "BB"}]},
])
def test_rejects(bad):
    with pytest.raises(profiles.ProfileError):
        profiles.validate("x", {**BASE, **bad})


def test_unknown_company_rejected(tmp_path):
    (tmp_path / "zz-nope.yaml").write_text(yaml.safe_dump(BASE), encoding="utf-8")
    with pytest.raises(profiles.ProfileError):
        profiles.load(tmp_path, {"kz-halyk-life"})


def test_sample_profile_is_valid():
    d = yaml.safe_load((ROOT / "content" / "companies" / "sample.yaml").read_text(encoding="utf-8"))
    p = profiles.validate("obrazec", d["profile"])
    assert profiles.view(p, today=date(2026, 12, 9))["tier"] == "extended"
