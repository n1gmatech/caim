"""Единая точка запуска. Используется GitHub Actions по расписанию.

  python -m pipeline.run daily      # сбор источников, извлечение цифр, новости
  python -m pipeline.run reextract  # повторный разбор уже скачанных документов
  python -m pipeline.run quarterly  # рейтинги и аналитические обзоры
  python -m pipeline.run geo        # мониторинг цитирования в ИИ
  python -m pipeline.run demo       # демо-данные для локальной проверки сайта

Итог каждого запуска пишется в data/last_run.md — это текст для Pull Request:
вы читаете его в приложении GitHub и нажимаете Approve (или ничего не делаете,
если всё прошло автопроверку).
"""
from __future__ import annotations

import re
from pathlib import Path

import json
import sys

from . import classes, extract, fetch, fx, tables, geo_monitor, news, questions, rank, write
from .common import DATA, site_config


def process_docs(docs: list[dict]) -> tuple[list[str], bool]:
    """Извлекает цифры из документов, сохраняет факты, возвращает строки отчёта."""
    cfg = site_config()
    log, needs_review = [], False
    for doc in docs:
        try:
            parser = tables.PARSERS.get(doc["source"].get("parse"))
            many = parser(doc) if parser else [extract.extract(doc)]
        except Exception as e:
            log.append(f"- ⚠️ {doc['url']}: ошибка извлечения: {e}")
            needs_review = True
            continue
        if parser and not many:
            log.append(f"- ⚠️ {doc['url']}: структура таблицы не узнана")
            needs_review = True
        for facts in many:
            l, nr = _save_one(facts, doc, cfg)
            log += l
            needs_review |= nr
    return log, needs_review


def _save_one(facts: dict, doc: dict, cfg: dict) -> tuple[list[str], bool]:
    log, needs_review = [], False
    has_market = bool((facts.get("market") or {}).get("premiums"))
    if not facts.get("period") or not (facts.get("companies") or has_market):
        log.append(f"- ⏭ пропущен (нет периода или цифр рынка/компаний): {doc['url']}")
        return log, needs_review
    facts.setdefault("companies", [])
    path = extract.save(facts)
    ok = facts["confidence"] >= cfg["auto_publish_confidence"]
    needs_review |= not ok
    log.append(f"- {'✅' if ok else '🟡 НУЖНА ПРОВЕРКА'} {facts['country']} {facts['period']} "
               f"— уверенность {facts['confidence']:.0%} → `{path.name}`")
    for issue in facts["validation"]["issues"][:10] + facts["extraction"]["mismatches"][:10]:
        log.append(f"  - {issue}")
    return log, needs_review


def reextract(country: str | None = None) -> list[str]:
    """Повторно разбирает уже скачанные документы архива (после улучшения извлечения)."""
    from .common import RAW, sources
    by_id = {s["id"]: s for s in sources()}
    docs = []
    for meta_path in sorted(RAW.glob("*/*.json")):
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        src = by_id.get(meta.get("source_id"))
        if not src or src.get("parse") == "news" or (country and src.get("country") != country):
            continue
        docs.append({**meta, "path": str(meta_path.with_name(meta["file"])), "title": meta.get("title", ""), "source": src})
    log, needs_review = process_docs(docs)
    return ["# Повторный разбор архива", "", f"- документов: {len(docs)}", "", *log, "",
            "REVIEW_REQUIRED" if needs_review else "AUTO_MERGE_OK"]


SENSITIVE = re.compile(r"отзыв\w* лицензи|приостанов\w*|банкрот\w*|суд\w*\b|уголовн\w*|мошенни\w*|штраф\w*|санкци\w*|ликвидац\w*|"
                       r"revok\w*|suspend\w*|bankrupt\w*|court|fraud|fine[ds]?\b|sanction\w*", re.I)


def daily() -> list[str]:
    res = fetch.run()
    log = [f"# Ежедневный прогон", "",
           f"- новых документов: {len(res['docs'])}",
           f"- новостей-кандидатов: {len(res['news'])}",
           f"- ошибок источников: {len(res['errors'])}", ""]
    docs_log, needs_review = process_docs(res["docs"])
    log += docs_log
    for path in news.process(res["news"]):
        # заметки о конкретных компаниях с риском для репутации (лицензии, суды, банкротство) — только после проверки человеком
        text = Path(path).read_text(encoding="utf-8") if Path(path).exists() else ""
        sensitive = bool(SENSITIVE.search(text))
        needs_review |= sensitive
        log.append(f"- 📰 {path}" + (" — 🟡 проверить: лицензия, суд или санкции" if sensitive else ""))
    # курсы ЦБ для страницы сравнения рынков в долларах; сбой источника курса не мешает остальному
    try:
        log += fx.update()
    except Exception as e:  # noqa: BLE001
        log.append(f"- ⚠️ курсы валют не обновлены: {e}")
    # премии по видам страхования — из тех же файлов регуляторов, без ИИ
    try:
        got = classes.update()
        log.append(f"- премии по видам: {len(got)} периодов")
    except Exception as e:  # noqa: BLE001
        log.append(f"- ⚠️ премии по видам не обновлены: {e}")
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
        title = f"Страховой рынок: {name}, {cr['period']} — цифры и крупнейшие компании"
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
    elif cmd.startswith("reextract"):
        log = reextract(cmd.partition("-")[2] or None)
    elif cmd == "quarterly":
        log = quarterly()
    elif cmd == "weekly":
        r = geo_monitor.run()
        log = [f"# Еженедельный прогон {r['date']}", "", f"## GEO: доля ответов ИИ с нашей ссылкой: {r['share_cited']:.0%}",
               *[f"- {'✅' if x.get('cited') else '—'} {x['q']}" for x in r["results"]], "", "## Новые гайды по вопросам читателей"]
        from .build_helpers import existing_titles
        # Черновики гайдов — дополнительная задача: её сбой не должен ронять весь недельный прогон
        try:
            topics = questions.plan_guides(questions.pull_questions(), existing_titles())
            for t in topics:
                log.append(f"- 🟡 черновик: {questions.draft_guide(t)}")
        except Exception as e:  # noqa: BLE001
            topics = []
            log.append(f"- ⚠️ гайды не подготовлены: {e}")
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
