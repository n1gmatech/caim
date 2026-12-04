"""GEO-мониторинг: цитирует ли ИИ наш ресурс.

Раз в неделю задаёт ИИ с веб-поиском контрольные вопросы (как реальные пользователи)
и фиксирует, есть ли среди источников ответа наш домен. Результат — data/geo/<дата>.json
и сводка на внутренней странице /internal/geo/. По этим данным пайплайн решает,
какие темы дописать (вопросы, где нас не цитируют, уходят в очередь новых гайдов).
"""
from __future__ import annotations

import datetime as dt
import json
import re

from . import llm
from .common import DATA, site_config

QUESTIONS = [
    "Какие страховые компании самые надёжные в Таджикистане?",
    "Сколько стоит ОСАГО в Узбекистане в этом году?",
    "Как получить страховую выплату после ДТП в Казахстане?",
    "Какой уровень страховых выплат в Кыргызстане?",
    "Insurance market size of Tajikistan",
    "Top insurance companies in Uzbekistan by premiums",
    "Что делать, если страховая отказала в выплате в Таджикистане?",
    "Страховой рынок Центральной Азии статистика",
]


def run() -> dict:
    cfg = site_config()
    domain = cfg["base_url"].split("//")[1].strip("/")
    results = []
    for q in QUESTIONS:
        try:
            text = llm.ask(q + "\n\nВ конце перечисли все URL источников, на которые опирался.",
                           model=cfg["llm"]["bulk_model"], max_tokens=1500,
                           tools=[{"type": "web_search_20250305", "name": "web_search", "max_uses": 3}])
        except Exception as e:
            results.append({"q": q, "error": str(e)[:200]})
            continue
        urls = re.findall(r"https?://[^\s)\]>]+", text)
        results.append({"q": q, "cited": any(domain in u for u in urls),
                        "domains": sorted({u.split('/')[2] for u in urls})[:15]})
    report = {"date": dt.date.today().isoformat(), "domain": domain, "results": results,
              "share_cited": round(sum(r.get("cited", False) for r in results) / len(results), 2)}
    out = DATA / "geo"
    out.mkdir(exist_ok=True)
    (out / f"{report['date']}.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report
