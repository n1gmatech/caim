"""Глубина рынка и премии по видам: расчёт и разбор файлов регуляторов."""
import shutil
from pathlib import Path

import pytest

from pipeline import classes, depth

RAW = Path(__file__).resolve().parents[1] / "data" / "raw"


def test_depth_formula():
    facts = [{"country": "xx", "period": "2025", "unit": "million", "currency": "AAA",
              "market": {"premiums": 200.0}, "source": {}},
             {"country": "xx", "period": "2024", "unit": "million", "currency": "AAA",
              "market": {"premiums": 160.0}, "source": {}}]
    macro = {"xx": {"2025": {"gdp_million": 20000, "population": 1_000_000, "cpi_dec_dec": 10.0}}}
    rates = {"rates": {"AAA": {"2025-12-31": {"date": "2025-12-31", "rate": 10.0, "url": "u"}}}}
    r = depth.compute(facts, macro, rates)["xx"][0]
    assert r["penetration"] == pytest.approx(0.01)
    assert r["density"] == pytest.approx(200.0)          # 200 млн / 1 млн жителей
    assert r["density_usd"] == pytest.approx(20.0)
    assert r["growth"] == pytest.approx(0.25)
    assert r["real_growth"] == pytest.approx(1.25 / 1.10 - 1)


def test_depth_skips_years_without_annual_report():
    macro = {"xx": {"2025": {"gdp_million": 1, "population": 1, "cpi_dec_dec": 1}}}
    assert depth.compute([], macro, {"rates": {}}) == {}


def test_checked_rejects_mismatch():
    rec = {"items": [{"key": "a", "premiums": 50}, {"key": "b", "premiums": 30}], "total": 100}
    assert classes._checked(rec) is None
    ok = classes._checked({"items": [{"key": "a", "premiums": 60}, {"key": "b", "premiums": 40}], "total": 100})
    assert ok["items"][0]["share"] == pytest.approx(0.6)


def test_kz_release_parsed_and_sums():
    files = sorted((RAW / "kz_ardfm_review").glob("*.html"))
    if not files:
        pytest.skip("нет файлов АРРФР")
    got = [classes._checked(classes.kz_release(p)) for p in files]
    got = [g for g in got if g]
    assert got, "ни один релиз АРРФР не разобрался"
    for g in got:
        assert {i["key"] for i in g["items"]} == {"compulsory", "vol_personal", "vol_property"}
        assert abs(sum(i["share"] for i in g["items"]) - 1) < 1e-9


@pytest.mark.skipif(not shutil.which("pdftotext"), reason="нет poppler-utils")
def test_uz_table_matches_market_total():
    import json
    facts = Path(__file__).resolve().parents[1] / "data" / "facts" / "uz" / "2025.json"
    files = sorted((RAW / "uz_napp_opendata").glob("*.pdf"))
    recs = [r for r in (classes._checked(classes.uz_report(p)) for p in files) if r]
    fy = next((r for r in recs if r["period"] == "2025"), None)
    if not fy or not facts.exists():
        pytest.skip("нет годового отчёта НАПП")
    assert fy["total"] == pytest.approx(json.loads(facts.read_text(encoding="utf-8"))["market"]["premiums"], abs=2)
