import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "site"))
import build  # noqa: E402


def test_display_name():
    assert build.display_name('ЗАО СК "Кыргызстан"') == "СК «Кыргызстан»"
    assert build.display_name('ЗАО "СК "Арсеналъ-Кыргызстан"') == "СК «Арсеналъ-Кыргызстан»"
    assert build.display_name('ОАО "Государственная страховая организация"') == "Государственная страховая организация"
    assert build.display_name("СК «Евразия»") == "СК «Евразия»"


def _f(p, prem, cl):
    return {"period": p, "market": {"premiums": prem, "claims_paid": cl}}


def test_chart_same_period_by_year():
    h = [_f("2025-Q1", 10, 2), _f("2025-H1", 20, 5), _f("2025-Q3", 30, 8), _f("2026-Q1", 12, 3),
         _f("2026-H1", 25, 6), _f("2026-Q3", 36, 9)]
    c = build.comparable_chart(h)
    assert [b["label"] for b in c["bars"]] == ["9 мес. 2025", "9 мес. 2026"]


def test_chart_quarters_when_one_year():
    c = build.comparable_chart([_f("2026-Q1", 10, 2), _f("2026-H1", 25, 6)])
    assert [b["p"] for b in c["bars"]] == [10, 15]
    assert c["bars"][1]["label"] == "2 кв. 2026"


def test_fx_period_end():
    from pipeline.fx import period_end
    assert period_end("2026-Q1") == "2026-03-31"
    assert period_end("2025-H1") == "2025-06-30"
    assert period_end("2025-Q3") == "2025-09-30"
    assert period_end("2024") == "2024-12-31"


def test_fx_cache_has_rates_for_common_periods():
    from pipeline.fx import load, rate
    c = load()
    for ccy in ("KZT", "UZS", "KGS", "TJS"):
        r = rate(c, ccy, "2026-03-31")
        assert r and r["rate"] > 0 and r["url"].startswith("https://")


def test_nice_ceiling():
    from build import nice_ceiling
    assert nice_ceiling(898) == 1000
    assert nice_ceiling(175) == 200
    assert nice_ceiling(2.3) == 2.5


def test_quarterly_series_and_rolling():
    from build import quarterly_series
    h = lambda p, v: {"period": p, "market": {"premiums": v, "claims_paid": v / 10}}
    q = quarterly_series([h("2024-Q3", 300), h("2024", 400), h("2025-Q1", 120), h("2025-H1", 250), h("2025-Q3", 390)])
    rows = {r["key"]: r for r in q["rows"]}
    assert rows["2024-Q4"]["p"] == 100
    assert rows["2025-Q2"]["p"] == 130 and rows["2025-Q3"]["p"] == 140
    assert rows["2025-Q3"]["roll"] == 400 - 300 + 390   # год(t−1) − итог(t−1) + итог(t)
    assert "2025-Q2" in rows and rows["2025-Q1"]["roll"] is None
