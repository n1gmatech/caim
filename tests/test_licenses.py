"""Лицензионные события: данные из content/licenses.yaml согласованы с реестром компаний."""
import re
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "site"))
import build  # noqa: E402

REG = yaml.safe_load((ROOT / "content" / "companies" / "registry.yaml").read_text(encoding="utf-8"))["companies"]
IDS = {c["id"] for c in REG}
D = build.load_licenses(IDS)


def test_events_are_complete_and_sourced():
    assert D["events"]
    for e in D["events"]:
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", e["date"]), e
        assert D["since"] <= e["date"] <= D["checked"], e
        assert e["country"] in ("kz", "uz", "kg", "tj"), e
        assert e["kind"] in build.LIC_KIND, e
        assert e["url"].startswith("https://"), e
        assert e["text_ru"].strip().endswith("."), e
        assert e["country"] in D["sources"], e


def test_sorted_newest_first():
    ds = [e["date"] for e in D["events"]]
    assert ds == sorted(ds, reverse=True)


def test_company_ids_exist_and_country_matches():
    by_id = {c["id"]: c for c in REG}
    for e in D["events"]:
        if e.get("company_id"):
            assert by_id[e["company_id"]]["country"] == e["country"], e


def test_registry_status_matches_latest_event():
    """Последнее событие по компании не противоречит статусу в реестре."""
    by_id = {c["id"]: c for c in REG}
    seen = set()
    for e in D["events"]:  # новые сверху
        cid = e.get("company_id")
        if not cid or cid in seen:
            continue
        seen.add(cid)
        st = by_id[cid]["status"]
        if e["kind"] == "revoked":
            assert st == "revoked", (cid, st)
        if e["kind"] == "resumed":
            assert st == "active", (cid, st)


def test_unknown_company_id_rejected(tmp_path, monkeypatch):
    p = tmp_path / "licenses.yaml"
    p.write_text(yaml.safe_dump({"events": [{"date": "2026-01-01", "country": "kz", "kind": "issued",
                                             "company": "X", "company_id": "kz-nope", "text_ru": "Т.", "url": "https://x"}]},
                                allow_unicode=True), encoding="utf-8")
    monkeypatch.setattr(build, "CONTENT", tmp_path)
    with pytest.raises(ValueError):
        build.load_licenses(IDS)
