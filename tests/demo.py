"""Демо-данные с ВЫМЫШЛЕННЫМИ компаниями — только для проверки сайта. Помечены demo: true,
сборка боевого сайта с ними невозможна."""
import json

from pipeline.common import CONTENT, FACTS, slugify


def _facts(period, k):
    comps = [("Демо Страхование Альфа", 52000, 21000, 90000, 40000, 30000),
             ("Демо Сугурта Бета", 31000, 6000, 45000, 20000, 15000),
             ("Демо Иншуранс Гамма", 12000, 9500, 15000, 11000, 3000)]
    companies = [{"id": slugify(n), "name": n,
                  "metrics": {"premiums": round(p * k), "claims_paid": round(c * k), "assets": a,
                              "liabilities": l, "charter_capital": cap}} for n, p, c, a, l, cap in comps]
    return {"demo": True, "country": "tj", "period": period, "period_type": "cumulative",
            "currency": "TJS", "unit": "thousand",
            "market": {"premiums": sum(c["metrics"]["premiums"] for c in companies),
                       "claims_paid": sum(c["metrics"]["claims_paid"] for c in companies)},
            "companies": companies, "notes": "ДЕМО-ДАННЫЕ, не настоящие компании.",
            "source": {"id": "demo", "title": "Демо-источник", "url": "https://example.org/demo.pdf",
                       "trust": "A", "sha256": "0" * 64, "retrieved": "2026-12-03T00:00:00+00:00"},
            "confidence": 1.0}


def make_demo():
    (FACTS / "tj").mkdir(parents=True, exist_ok=True)
    for period, k in (("2025-Q3", 0.8), ("2026-Q3", 1.0)):
        (FACTS / "tj" / f"{period}.json").write_text(json.dumps(_facts(period, k), ensure_ascii=False, indent=2), encoding="utf-8")
    (CONTENT / "reviews" / "ru").mkdir(parents=True, exist_ok=True)
    (CONTENT / "reviews" / "ru" / "tj-2026-Q3.md").write_text(
        '---\ntitle: "ДЕМО: Страховой рынок Таджикистана, 2026-Q3"\ndate: "2026-12-03"\nverified: true\n---\n\n'
        "## Краткий вывод\n- Демо-текст.\n\n## Вопросы и ответы\n\n**Сколько компаний в рейтинге?**\n\nТри демо-компании.\n",
        encoding="utf-8")
