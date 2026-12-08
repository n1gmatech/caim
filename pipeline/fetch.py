"""Сбор первоисточников.

Каждый скачанный файл архивируется навсегда (data/raw/<source>/<sha256>.<ext>) вместе
с метаданными: откуда, когда, контрольная сумма. Это даёт проверяемость каждой цифры:
на сайте у каждого показателя есть ссылка на исходный документ и дату получения.
"""
from __future__ import annotations

import json
import re
import time
import xml.etree.ElementTree as ET
from urllib.parse import urljoin

import requests

from .common import RAW, load_state, now_iso, save_state, sha256_bytes, site_config, sources

UA = "CAIMBot/1.0 (+https://centralasiainsurance.org/about#bot; editor@centralasiainsurance.org)"
ASSET = re.compile(r"\.(css|js|png|jpe?g|gif|svg|ico|woff2?|ttf|mp4|zip)(\?|$)", re.I)
MAX_SECONDS = 180  # предел на скачивание одного файла
MAX_DOCS_PER_RUN = 8  # новые отчёты за один прогон: архив догружается постепенно, расходы на ИИ ровные
MAX_DOCS_PER_COUNTRY = 3  # доля одной страны: архив крупного рынка не должен занимать все места
HREF = re.compile(r"""href=["']([^"'#]+)["'][^>]*>(.*?)</a>""", re.I | re.S)
TAG = re.compile(r"<[^>]+>")


MAX_BYTES = 60 * 1024 * 1024  # отчёт больше 60 МБ — подозрительно, не скачиваем


def get(url: str) -> requests.Response:
    if not url.lower().startswith(("https://", "http://")):
        raise ValueError(f"недопустимая схема адреса: {url[:80]}")
    r = requests.get(url, headers={"User-Agent": UA}, timeout=(20, 60), stream=True)
    r.raise_for_status()
    size = int(r.headers.get("content-length") or 0)
    if size > MAX_BYTES:
        raise ValueError(f"файл слишком большой: {size} байт")
    body, started = b"", time.monotonic()
    for chunk in r.iter_content(1 << 20):
        body += chunk
        # медленный сайт не должен держать весь прогон: таймаут requests — на каждое чтение, не на файл
        if time.monotonic() - started > MAX_SECONDS:
            raise TimeoutError(f"загрузка дольше {MAX_SECONDS} с")
        if len(body) > MAX_BYTES:
            raise ValueError("файл слишком большой")
    r._content = body
    return r


def find_links(html: str, base: str, pattern: str | None, keywords: list[str] | None) -> list[dict]:
    out, seen = [], set()
    for href, label in HREF.findall(html):
        url = urljoin(base, href.strip())
        if ASSET.search(url) or not url.startswith(("http://", "https://")):
            continue
        text = TAG.sub(" ", label).strip()
        hay = f"{url} {text}".lower()
        if pattern and not re.search(pattern, hay, re.I):
            continue
        if keywords and not any(k.lower() in hay for k in keywords):
            continue
        if url not in seen:
            seen.add(url)
            out.append({"url": url, "title": text[:300]})
    return out


ROMAN = {1: "I", 2: "II", 3: "III", 4: "IV"}


def template_links(src: dict) -> list[dict]:
    """Адреса отчётов, которые регулятор публикует по постоянной схеме имени файла.
    Проверяются последние кварталы; несуществующие адреса пропускаются без ошибки."""
    from datetime import date
    out, today = [], date.today()
    for back in range(0, 6):
        y, q = today.year, (today.month - 1) // 3 + 1 - back
        while q < 1:
            y, q = y - 1, q + 4
        for t in src.get("url_templates", []):
            url = t.format(y=y, q=q, R=ROMAN[q])
            try:
                h = requests.head(url, headers={"User-Agent": UA}, timeout=20, allow_redirects=True)
                if h.status_code == 200:
                    out.append({"url": url, "title": f"{src['title']} — {ROMAN[q]} кв. {y}"})
                    break
            except requests.RequestException:
                continue
    return out


def parse_rss(xml_text: str, keywords: list[str] | None) -> list[dict]:
    items = []
    root = ET.fromstring(xml_text)
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        link = (it.findtext("link") or "").strip()
        desc = TAG.sub(" ", it.findtext("description") or "")
        hay = f"{title} {desc}".lower()
        if keywords and not any(k.lower() in hay for k in keywords):
            continue
        items.append({"url": link, "title": title, "summary": desc[:1000],
                      "published": it.findtext("pubDate")})
    return items


def archive(source_id: str, url: str, content: bytes, ctype: str) -> dict:
    # Тип по содержимому: многие сайты отдают файлы как application/octet-stream без расширения
    ext = "pdf" if content[:4] == b"%PDF" else \
          "xlsx" if content[:2] == b"PK" else \
          "xls" if content[:4] == b"\xd0\xcf\x11\xe0" else \
          "pdf" if "pdf" in ctype or url.lower().endswith(".pdf") else \
          "xlsx" if "sheet" in ctype or re.search(r"\.xlsx?$", url, re.I) else "html"
    h = sha256_bytes(content)
    folder = RAW / source_id
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{h[:16]}.{ext}"
    path.write_bytes(content)
    meta = {"source_id": source_id, "url": url, "sha256": h, "retrieved": now_iso(),
            "content_type": ctype, "file": str(path.name)}
    (folder / f"{h[:16]}.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return {**meta, "path": str(path)}


def run(only: str | None = None) -> dict:
    """Проходит по всем источникам, возвращает новые документы и новости."""
    state = load_state()
    seen = state["seen"]
    new_docs, news, errors = [], [], []
    # Крупные рынки первыми: лимит документов за прогон тратится по порядку объёма рынка
    order = list(site_config()["countries"])
    for src in sorted(sources(), key=lambda s: order.index(s["country"]) if s.get("country") in order else len(order)):
        if only and src["id"] != only:
            continue
        try:
            if src["fetch"] == "rss":
                for item in parse_rss(get(src["url"]).text, src.get("keywords")):
                    if item["url"] not in seen:
                        seen[item["url"]] = now_iso()
                        news.append({**item, "source": src})
                continue
            if src["fetch"] == "wp_media":
                # Сайты на WordPress (Госфиннадзор КР): файлы ищутся через открытый API медиатеки,
                # потому что ссылки на них спрятаны в отдельных новостях
                items = get(src["url"]).json()
                links = [{"url": it["source_url"], "title": (it.get("title") or {}).get("rendered") or src["title"]}
                         for it in items if isinstance(it, dict) and it.get("source_url")
                         and re.search(src.get("link_pattern") or ".", it["source_url"], re.I)]
                links += [{"url": u, "title": src["title"]} for u in src.get("urls", []) if u not in {l["url"] for l in links}]
            elif src["fetch"] == "file":
                links = [{"url": src["url"], "title": src["title"]}]
            elif src["fetch"] == "urls":
                # Явный список документов (архив прошлых периодов) + шаблоны адресов будущих отчётов
                links = [{"url": u, "title": src["title"]} for u in src.get("urls", [])]
                links += [l for l in template_links(src) if l["url"] not in seen]
                if src.get("link_pattern"):  # и свежие выпуски со страницы-списка
                    links += find_links(get(src["url"]).text, src["url"], src["link_pattern"], src.get("keywords"))
            else:
                page = get(src["url"])
                links = find_links(page.text, src["url"], src.get("link_pattern"), src.get("keywords"))
            hashes = state.setdefault("hashes", {})
            for link in links[:30]:
                # refetch: файл обновляется по тому же адресу (Нацбанк РК дописывает в книгу новый лист
                # каждый квартал), поэтому адрес проверяется каждый раз, а новым считается изменённое содержимое
                if link["url"] in seen and not src.get("refetch"):
                    continue
                if src["parse"] != "news" and (len(new_docs) >= MAX_DOCS_PER_RUN or
                        sum(d["source"].get("country") == src.get("country") for d in new_docs) >= MAX_DOCS_PER_COUNTRY):
                    break  # остальное заберём в следующие прогоны (ссылка не помечается просмотренной)
                if src["parse"] == "news":
                    seen[link["url"]] = now_iso()
                    news.append({**link, "source": src})
                    continue
                r = get(link["url"])
                seen[link["url"]] = now_iso()
                if src.get("refetch"):
                    h = sha256_bytes(r.content)
                    if hashes.get(link["url"]) == h:
                        continue
                    hashes[link["url"]] = h
                doc = archive(src["id"], link["url"], r.content, r.headers.get("content-type", ""))
                new_docs.append({**doc, "title": link["title"], "source": src})
        except Exception as e:  # один сломанный сайт не должен останавливать остальные
            errors.append({"source": src["id"], "error": str(e)[:300]})
    save_state(state)
    return {"docs": new_docs, "news": news, "errors": errors}
