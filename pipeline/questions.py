"""Петля роста: вопросы посетителей → новые гайды.

Раз в неделю забираем вопросы из Cloudflare KV, группируем похожие, и по самым частым темам,
на которые на сайте ещё нет ответа, готовим черновики гайдов. Гайды о законах и процедурах
пишутся с веб-поиском только по официальным источникам и всегда идут вам на одобрение
(юридические детали — зона повышенной ответственности).
"""
from __future__ import annotations

import json
import os

import requests

from . import llm
from .common import site_config, slugify
from .write import save_article

CF = "https://api.cloudflare.com/client/v4/accounts/{acc}/storage/kv/namespaces/{ns}"


def pull_questions(limit: int = 1000) -> list[dict]:
    acc, ns, tok = (os.environ.get(k) for k in ("CF_ACCOUNT_ID", "CF_KV_QUESTIONS_ID", "CLOUDFLARE_API_TOKEN"))
    if not all((acc, ns, tok)):
        return []
    h = {"Authorization": f"Bearer {tok}"}
    base = CF.format(acc=acc, ns=ns)
    keys = requests.get(f"{base}/keys?prefix=q:&limit={limit}", headers=h, timeout=30).json().get("result", [])
    out = []
    for k in keys:
        r = requests.get(f"{base}/values/{k['name']}", headers=h, timeout=30)
        if r.ok:
            out.append(json.loads(r.text))
    return out


def plan_guides(questions: list[dict], existing_titles: list[str], n: int = 3) -> list[dict]:
    if not questions:
        return []
    cfg = site_config()["llm"]
    qs = "\n".join(f"- {q['q']} (найдено материалов: {q.get('hits', 0)})" for q in questions[:500])
    return llm.ask_json(f"""Вот вопросы посетителей сайта о страховании в Центральной Азии.
Сгруппируй похожие. Выбери до {n} самых частых тем, на которые НЕТ хорошего ответа
(мало найденных материалов) и которых нет среди существующих гайдов.
Существующие гайды: {existing_titles}
Верни массив: [{{"title": "заголовок гайда-ответа", "country": "tj|uz|kz|kg|tm|all", "questions": ["..."]}}]

{qs}""", model=cfg["bulk_model"])


def draft_guide(topic: dict) -> str:
    cfg = site_config()["llm"]
    text = llm.ask(f"""Подготовь практический гайд: «{topic['title']}» (страна: {topic['country']}).
Используй веб-поиск ТОЛЬКО по официальным источникам: сайты регуляторов, правовые базы (lex.uz,
adilet.zan.kz, cbd.minjust.gov.kg), сайты страховых ассоциаций. После каждого утверждения о законе,
сроке или сумме ставь ссылку на источник. Если факт не подтверждён официальным источником — не пиши его.
Структура: короткий ответ (2–3 предложения) → пошаговая инструкция → документы → сроки → куда жаловаться →
раздел «## Вопросы и ответы» с 4 вопросами: {topic['questions'][:4]}.""",
                   model=cfg["write_model"], max_tokens=4000,
                   tools=[{"type": "web_search_20250305", "name": "web_search", "max_uses": 8}])
    return save_article("guides", slugify(topic["title"])[:70], topic["title"], text,
                        {"country": topic["country"], "status": "draft-needs-review"})
