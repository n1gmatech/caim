"""Проверки валидации фактов."""


def test_market_only_report_not_penalized():
    from pipeline.validate import check_facts
    f = {"period": "2026-Q3", "companies": [], "market": {"premiums": 349.9, "claims_paid": 23.0}}
    r = check_facts(f)
    assert r["score"] == 1.0
    bad = {"period": "2026-Q3", "companies": [], "market": {}}
    assert check_facts(bad)["score"] <= 0.6
