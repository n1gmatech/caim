"""Новостная лента: отбор, проверка, короткая заметка со ссылкой на первоисточник.

СМИ (уровень C) используются только как сигнал: заметка обязательно ссылается на источник,
а цифры из СМИ не попадают в базу фактов и рейтинги.
"""
from __future__ import annotations

import datetime as dt
import json
import re

from . import llm
from .common import site_config, slugify
from .write import save_article

TRIAGE = """Ниже список новостей. Отбери только те, что действительно про страхование в странах
Центральной Азии (рынок, законы, регулятор, крупные выплаты, новые продукты, лицензии).
Для каждой отобранной верни объект:
{{"i": номер, "importance": 1-5, "country": "tj|uz|kz|kg|tm|all", "title_ru": "заголовок до 90 знаков"}}
Новость отбирается, только если страхование — её ГЛАВНАЯ тема (страховые компании, полисы, выплаты,
регулирование страхования, страховая статистика). Уголовные дела, ДТП, банки, кредиты и прочее,
где страхование не главная тема, — не отбирать. Реклама и дубли — не отбирать. Сомневаешься — не отбирай.
Не отбирай новость, если это же событие уже есть среди опубликованных ниже.
Верни JSON-массив (может быть пустым).

Уже опубликовано:
{published}

Новые:
{items}"""

WRITE = """Напиши новостную заметку на 80–150 слов по материалу ниже. Только факты из материала,
без домыслов. Первая фраза — суть новости. Укажи источник в конце в формате
«Источник: [название](ссылка)». Если в материале мало данных — коротко, но точно. Не пиши о самом материале
(что он короткий, что есть только заголовок) — только о событии.

Название источника: {source}
Ссылка: {url}
Заголовок: {title}
Текст: {summary}"""


def recent_titles(n: int) -> list[dict]:
    """Заголовки последних опубликованных новостей — чтобы одно событие не попадало в ленту дважды."""
    from .common import ROOT
    out = []
    for p in sorted((ROOT / "content" / "news" / "ru").glob("*.md"), reverse=True)[:n]:
        m = re.search(r'^title:\s*"?(.*?)"?\s*$', p.read_text(encoding="utf-8"), re.M)
        if m:
            out.append({"title": m.group(1)})
    return out


def process(news: list[dict], limit: int = 10) -> list[str]:
    if not news:
        return []
    cfg = site_config()["llm"]
    listing = "\n".join(f"{i}. [{n['source']['title']}] {n['title']} — {n.get('summary', '')[:300]}"
                        for i, n in enumerate(news))
    published = "\n".join(f"- {a['title']}" for a in recent_titles(40)) or "—"
    picked = llm.ask_json(TRIAGE.format(items=listing, published=published), model=cfg["bulk_model"])
    picked = sorted([p for p in picked if p.get("importance", 0) >= 3], key=lambda p: -p["importance"])[:limit]
    saved = []
    for p in picked:
        n = news[p["i"]]
        body = llm.ask(WRITE.format(source=n["source"]["title"], url=n["url"], title=n["title"],
                                    summary=n.get("summary", "")), model=cfg["bulk_model"], max_tokens=800)
        # Пустая или почти пустая заметка (модель вернула только заголовок) не публикуется: страница без текста
        # вредит сайту в поиске. Новость останется в очереди и может пройти в следующий запуск.
        text = re.sub(r"^Источник:.*$", "", body or "", flags=re.M)
        if len(re.findall(r"\w+", re.sub(r"\]\([^)]*\)", "]", text))) < 40:
            continue
        base = slugify(p["title_ru"])
        cut = base[:60]
        if len(base) > 60 and "-" in cut:
            cut = cut.rsplit("-", 1)[0]   # не резать слово посередине
        slug = f"{dt.date.today().isoformat()}-{cut.strip('-')}"
        saved.append(save_article("news", slug, p["title_ru"], body,
                                  {"country": p["country"], "source_url": n["url"],
                                   "source_title": n["source"]["title"], "importance": p["importance"]}))
    return saved


def dump_pending(news: list[dict], path) -> None:
    path.write_text(json.dumps(news, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
