"""Проверки валидации фактов."""


def test_market_only_report_not_penalized():
    from pipeline.validate import check_facts
    f = {"period": "2026-Q3", "companies": [], "market": {"premiums": 349.9, "claims_paid": 23.0}}
    r = check_facts(f)
    assert r["score"] == 1.0
    bad = {"period": "2026-Q3", "companies": [], "market": {}}
    assert check_facts(bad)["score"] <= 0.6


def test_scale_mismatch_between_passes_is_reconciled():
    from pipeline.validate import agreement
    a = {"period": "2026-Q1", "market": {"liabilities": 4415.0},
         "companies": [{"name": "Apex", "metrics": {"liabilities": 942305.893}}]}
    b = {"period": "2026-Q1", "market": {"liabilities": 4415.0},
         "companies": [{"name": "Apex", "metrics": {"liabilities": 942.305893}}]}
    r = agreement(a, b)
    assert r["ratio"] == 1.0
    assert a["companies"][0]["metrics"]["liabilities"] == 942.305893


def test_negative_growth_is_not_an_error():
    from pipeline.validate import check_facts
    f = {"period": "2026-Q1", "market": {"premiums": 100.0},
         "companies": [{"name": "A", "id": "a", "metrics": {"premiums": 10.0, "premiums_yoy": -22.5}}]}
    assert not any("отрицательное" in i for i in check_facts(f)["issues"])
