"""Единая точка запуска. Используется GitHub Actions по расписанию.

  python -m pipeline.run daily      # сбор источников, извлечение цифр, новости
  python -m pipeline.run quarterly  # рейтинги и аналитические обзоры
  python -m pipeline.run geo        # мониторинг цитирования в ИИ
  python -m pipeline.run demo       # демо-данные для локальной проверки сайта

Итог каждого запуска пишется в data/last_run.md — это текст для Pull Request:
вы читаете его в приложении GitHub и нажимаете Approve (или ничего не делаете,
если всё прошло автопроверку).
"""
from __future__ import annotations

import json
import sys

from . import extract, fetch, geo_monitor, news, questions, rank, write
from .common import DATA, site_config


def daily() -> list[str]:
    cfg = site_config()
    res = fetch.run()
    log = [f"# Ежедневный прогон", "",
           f"- новых документов: {len(res['docs'])}",
           f"- новостей-кандидатов: {len(res['news'])}",
           f"- ошибок источников: {len(res['errors'])}", ""]
    needs_review = False
    for doc in res["docs"]:
        try:
            facts = extract.extract(doc)
        except Exception as e:
            log.append(f"- ⚠️ {doc['url']}: ошибка извлечения: {e}")
            needs_review = True
            continue
        if not facts.get("period") or not facts.get("companies"):
            log.append(f"- ⏭ пропущен (не статистический отчёт или нет данных по компаниям): {doc['url']}")
            continue
        path = extract.save(facts)
        ok = facts["confidence"] >= cfg["auto_publish_confidence"]
        needs_review |= not ok
        log.append(f"- {'✅' if ok else '🟡 НУЖНА ПРОВЕРКА'} {facts['country']} {facts['period']} "
                   f"— уверенность {facts['confidence']:.0%} → `{path.name}`")
        for issue in facts["validation"]["issues"][:10] + facts["extraction"]["mismatches"][:10]:
            log.append(f"  - {issue}")
    for path in news.process(res["news"]):
        log.append(f"- 📰 {path}")
    for e in res["errors"]:
        log.append(f"- ❌ источник {e['source']}: {e['error']}")
    log.append("")
    log.append("REVIEW_REQUIRED" if needs_review else "AUTO_MERGE_OK")
    return log


def quarterly() -> list[str]:
    cfg = site_config()
    log = ["# Квартальные обзоры", ""]
    needs_review = False
    for country, cr in rank.compute().items():
        name = cfg["countries"].get(country, {}).get("name_ru", country)
        res = write.quarterly_review(cr, name)
        title = f"Страховой рынок: {name}, {cr['period']} — цифры, лидеры, индекс надёжности"
        path = write.save_article("reviews", f"{country}-{cr['period']}", title, res["text"],
                                  {"country": country, "period": cr["period"], "verified": res["approved"]})
        needs_review |= not res["approved"]
        mark = "✅" if res["approved"] else f"🟡 непроверенные числа: {res.get('unverified_numbers')}"
        log.append(f"- {mark} {path}")
    log += ["", "REVIEW_REQUIRED" if needs_review else "AUTO_MERGE_OK"]
    return log


def main() -> None:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "daily"
    if cmd == "daily":
        log = daily()
    elif cmd == "quarterly":
        log = quarterly()
    elif cmd == "weekly":
        r = geo_monitor.run()
        log = [f"# Еженедельный прогон {r['date']}", "", f"## GEO: доля ответов ИИ с нашей ссылкой: {r['share_cited']:.0%}",
               *[f"- {'✅' if x.get('cited') else '—'} {x['q']}" for x in r["results"]], "", "## Новые гайды по вопросам читателей"]
        from .build_helpers import existing_titles
        topics = questions.plan_guides(questions.pull_questions(), existing_titles())
        for t in topics:
            log.append(f"- 🟡 черновик: {questions.draft_guide(t)}")
        log += ["", "REVIEW_REQUIRED" if topics else "AUTO_MERGE_OK"]
    elif cmd == "demo":
        from tests.demo import make_demo
        make_demo()
        log = ["demo data written"]
    else:
        raise SystemExit(f"unknown command {cmd}")
    (DATA / "last_run.md").write_text("\n".join(log) + "\n", encoding="utf-8")
    print("\n".join(log))


if __name__ == "__main__":
    main()
