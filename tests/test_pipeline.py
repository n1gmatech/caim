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


def test_market_scale_mismatch_uses_premiums_as_anchor():
    from pipeline.validate import agreement
    a = {"period": "2026-Q1", "market": {"premiums": 4017000.0, "liabilities": 4411618637.0},
         "companies": [{"name": "Apex", "metrics": {"liabilities": 942305.893, "premiums": None}}]}
    b = {"period": "2026-Q1", "market": {"premiums": 4017000.0, "liabilities": 4411618.637},
         "companies": [{"name": "Apex", "metrics": {"liabilities": 942305893.0, "premiums": 0}}]}
    r = agreement(a, b)
    assert r["ratio"] == 1.0, r["mismatches"]
    assert a["market"]["liabilities"] == 4411618.637
    assert a["companies"][0]["metrics"]["liabilities"] == 942305.893


def test_company_follows_market_unit_fix():
    from pipeline.validate import agreement
    a = {"period": "2025-H1", "market": {"premiums": 8019000.0, "liabilities": 2978673333.0},
         "companies": [{"name": "TBC", "metrics": {"liabilities": 542628.0}}]}
    b = {"period": "2025-H1", "market": {"premiums": 8019000.0, "liabilities": 2978673.333},
         "companies": [{"name": "TBC", "metrics": {"liabilities": 542.628}}]}
    assert agreement(a, b)["ratio"] == 1.0
    assert a["companies"][0]["metrics"]["liabilities"] == 542.628


def test_balance_table_in_thousands_is_normalized():
    from pipeline.common import normalize_units
    d = {"market": {"premiums": 13463491.0, "liabilities": 3813112659.0},
         "companies": [{"name": "A", "metrics": {"liabilities": 542628.0}}]}
    normalize_units(d)
    assert round(d["market"]["liabilities"], 3) == 3813112.659
    assert round(d["companies"][0]["metrics"]["liabilities"], 3) == 542.628
    ok = {"market": {"premiums": 349.9, "assets": 1332.9}}
    normalize_units(ok)
    assert ok["market"]["assets"] == 1332.9
