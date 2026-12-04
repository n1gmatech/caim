"""Тесты ключевых защит: сверка двух извлечений, арифметика, рейтинг, защита от выдуманных цифр."""
from pipeline.rank import indicator_score, rank_country
from pipeline.common import methodology, slugify, period_key
from pipeline.validate import agreement, check_facts
from pipeline.write import grounding_check, enrich


def facts():
    return {"country": "zz", "period": "2026-Q3", "unit": "thousand", "currency": "TJS",
            "market": {"premiums": 300.0, "claims_paid": 120.0},
            "companies": [
                {"id": "a", "name": "A", "metrics": {"premiums": 200.0, "claims_paid": 100.0, "charter_capital": 50.0, "liabilities": 100.0}},
                {"id": "b", "name": "B", "metrics": {"premiums": 60.0, "claims_paid": 10.0}},
                {"id": "c", "name": "C", "metrics": {"premiums": 40.0, "claims_paid": 10.0}}],
            "source": {"title": "t", "url": "u", "retrieved": "2026-12-03"}}


def test_agreement_detects_mismatch():
    a = facts()
    b = facts()
    b["companies"][1]["metrics"]["premiums"] = 61.0
    assert agreement(a, a)["ratio"] == 1.0
    r = agreement(a, b)
    assert r["ratio"] < 1.0 and any("premiums" in m for m in r["mismatches"])


def test_sum_check():
    f = facts()
    assert check_facts(f)["score"] == 1.0
    f["market"]["premiums"] = 400.0
    rep = check_facts(f)
    assert rep["score"] < 1.0 and any("сумма" in i for i in rep["issues"])


def test_ranking_is_deterministic_and_ordered():
    rows = rank_country(facts(), None, methodology())
    assert [r["rank"] for r in rows] == [1, 2, 3]
    assert rows == rank_country(facts(), None, methodology())
    assert all(0 <= r["score"] <= 100 for r in rows)


def test_payout_band():
    cfg = methodology()["indicators"]["payout_ratio"]
    assert indicator_score("payout_ratio", cfg, 0.5) == 100
    assert indicator_score("payout_ratio", cfg, 0.05) < 30


def test_grounding_blocks_invented_numbers():
    cr = {"facts": facts(), "rows": rank_country(facts(), None, methodology())}
    f = enrich(cr)
    ok = "Премии составили 300 тыс. сомони, выплаты 120, уровень выплат 40%. Лидер — A с долей 66.7% в 2026 году."
    assert grounding_check(ok, f) == []
    bad = "Премии выросли на 23,4% и составили 315 тыс."
    assert set(grounding_check(bad, f)) == {"23,4%", "315"}
    # баллы индекса не должны «масштабироваться» в денежные суммы (балл 73.9 ≠ 73 900)
    assert grounding_check("Сборы составили 77 000.", f) == ["77 000"]


def test_helpers():
    assert slugify("ООО «СО Муин»") == "muin"
    assert period_key("2026-Q3") > period_key("2026-H1") > period_key("2025")


def test_xss_is_neutralized():
    import sys
    sys.path.insert(0, "site")
    from build import json_ld, render_md, safe_url
    html = render_md("Текст <img src=x onerror=alert(1)> [x](javascript:alert(2))\n\n<script>alert(3)</script>")
    assert "<img" not in html and "<script" not in html and "javascript:" not in html
    assert "</script>" not in json_ld({"t": "</script><script>alert(1)</script>"})
    assert safe_url("javascript:alert(1)") == "#" and safe_url("https://nbt.tj/x") == "https://nbt.tj/x"
