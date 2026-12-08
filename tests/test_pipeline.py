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


def test_nbk_kz_table(tmp_path):
    """Excel Нацбанка РК: лист на дату -> период, тыс. тенге -> млн, итог -> рынок, короткие имена."""
    import openpyxl
    from pipeline import tables
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for sheet in ("01.01.26", "01.07.26", "Лист1"):
        ws = wb.create_sheet(sheet)
        ws.append(["по состоянию на дату"])
        ws.append([None] * 8 + ["(в тысячах тенге)"])
        ws.append(["№", "Наименование страховой (перестраховочной) организации",
                   "Активы, сформированные с учетом пруденциальных нормативов (регуляторные активы)",
                   "Страховые резервы", "Капитал (регуляторный капитал)",
                   "Чистая прибыль (убыток) после уплаты налогов", "Страховые премии",
                   "Чистая сумма страховых премий", "Расходы по осуществлению страховых выплат",
                   "Чистые расходы по осуществлению страховых выплат"])
        ws.append(list(range(1, 11)))
        ws.append([1, 'АО "КСЖ "Евразия"', 3000, 2000, 500, -100, 1000, 900, 300, 280])
        ws.append([2, 'АО "CК "Евразия"', 6000, 3000, 2500, 400, 2000, 1800, 900, 850])
        ws.append([None, "Итого по СО", 9000, 5000, 3000, 300, 3000, 2700, 1200, 1130])
    path = tmp_path / "nbk.xlsx"
    wb.save(path)
    doc = {"path": str(path), "url": "u", "sha256": "0", "retrieved": "t", "file": "nbk.xlsx",
           "source": {"id": "kz_nbk_companies", "country": "kz", "title": "t", "trust": "A"}}
    facts = {f["period"]: f for f in tables.parse_nbk(doc)}
    assert set(facts) == {"2025", "2026-H1"}
    f = facts["2026-H1"]
    assert f["unit"] == "million" and f["market"]["premiums"] == 3.0
    life, nonlife = f["companies"]
    assert (life["id"], life["kind"], life["name"]) == ("kszh-evraziya", "life", "КСЖ «Евразия»")
    assert (nonlife["id"], nonlife["kind"], nonlife["name"]) == ("evraziya", "nonlife", "СК «Евразия»")
    # уверенность зависит и от уже лежащих в репозитории периодов (сравнение с прошлым), поэтому — порог
    assert life["metrics"]["net_profit"] == -0.1 and f["confidence"] >= 0.8


def test_life_and_nonlife_ranked_separately():
    """Где тип известен, жизнь и общее страхование — разные группы со своими местами и коридором выплат."""
    from pipeline import rank
    meth = rank.methodology()
    comp = lambda i, kind, prem, claims: {"id": i, "name": i, "kind": kind,
                                          "metrics": {"premiums": prem, "claims_paid": claims, "equity": 50, "reserves": 100}}
    f = {"country": "kz", "period": "2026-Q3", "market": {"premiums": 1000},
         "companies": [comp("a", "nonlife", 600, 300), comp("b", "nonlife", 200, 20),
                       comp("c", "life", 150, 30), comp("d", "life", 50, 2)]}
    rows = rank.rank_country(f, None, meth)
    by = {r["id"]: r for r in rows}
    assert [by[x]["rank"] for x in "abcd"] == [1, 2, 1, 2]
    assert by["c"]["group"] == "life" and by["c"]["of"] == 2
    assert by["c"]["parts"]["payout_ratio"] == 100.0      # 20% выплат — норма для жизни
    assert abs(by["c"]["raw"]["scale"] - 0.75) < 1e-9     # доля внутри группы жизни
    single = rank.rank_country({**f, "companies": [comp("x", None, 100, 50)]}, None, meth)
    assert single[0]["group"] == "" and single[0]["rank"] == 1
