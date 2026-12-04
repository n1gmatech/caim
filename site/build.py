"""Генератор статического сайта.

Почему статика: страницы отдаются с CDN за миллисекунды по всему миру, сайт нельзя «положить»
нагрузкой или взломать через базу данных, хостинг почти бесплатный, а ИИ-краулеры получают
чистый HTML без JavaScript.

Что генерируется для GEO (чтобы ИИ находил и цитировал):
  - JSON-LD: Organization, WebSite, Dataset, Article/NewsArticle, FAQPage, BreadcrumbList
  - /llms.txt и /llms-full.txt — карта сайта и полный текст для языковых моделей
  - открытые датасеты CSV/JSON с постоянными адресами и рекомендуемой формой цитирования
  - sitemap.xml с hreflang, rss.xml, robots.txt с разрешением для ИИ-ботов
  - search-index.json — база знаний для «Спросить CAIM»
"""
from __future__ import annotations

import csv
import html
import io
import json
import re
import shutil
import sys
from pathlib import Path

import markdown
from jinja2 import Environment, FileSystemLoader, select_autoescape

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pipeline import rank  # noqa: E402
from pipeline.common import CONTENT, all_facts, methodology, period_key, site_config  # noqa: E402

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "dist"

UNIT_RU = {"one": "", "thousand": "тыс.", "million": "млн", "billion": "млрд"}
UNIT_EN = {"one": "", "thousand": "thousand", "million": "million", "billion": "billion"}
METRIC = {
    "premiums": ("Страховые премии", "Gross premiums"),
    "claims_paid": ("Страховые выплаты", "Claims paid"),
    "assets": ("Активы", "Assets"),
    "liabilities": ("Обязательства", "Liabilities"),
    "equity": ("Собственный капитал", "Equity"),
    "charter_capital": ("Уставный капитал", "Charter capital"),
    "contracts": ("Договоров", "Contracts"),
    "reinsurance_ceded": ("Передано в перестрахование", "Reinsurance ceded"),
}
T = {
    "ru": {"home": "Главная", "countries": "Страны", "ranking": "Индекс надёжности", "company": "Компания",
           "market": "Рынок в цифрах", "source": "Источник", "retrieved": "Получено", "methodology": "Методология",
           "data": "Открытые данные", "news": "Новости", "reviews": "Аналитика", "guides": "Гайды",
           "about": "О проекте", "ask": "Спросить CAIM", "score": "Балл", "grade": "Класс",
           "period": "Период", "cite": "Как цитировать", "download": "Скачать", "updated": "Обновлено"},
    "en": {"home": "Home", "countries": "Countries", "ranking": "Reliability index", "company": "Company",
           "market": "Market in numbers", "source": "Source", "retrieved": "Retrieved", "methodology": "Methodology",
           "data": "Open data", "news": "News", "reviews": "Analysis", "guides": "Guides",
           "about": "About", "ask": "Ask CAIM", "score": "Score", "grade": "Grade",
           "period": "Period", "cite": "How to cite", "download": "Download", "updated": "Updated"},
}


def fmt(v, digits=1):
    if v is None:
        return "—"
    if isinstance(v, float) and not v.is_integer():
        return f"{v:,.{digits}f}".replace(",", " ")
    return f"{int(v):,}".replace(",", " ")


def pct(v):
    return "—" if v is None else f"{v * 100:.1f}%"


SAFE_HREF = re.compile(r'(href|src)="(?!https?://|/|#|mailto:)[^"]*"', re.I)


def safe_url(u) -> str:
    """Только http(s) и относительные ссылки: защита от javascript: и data: в адресах из внешних источников."""
    u = str(u or "").strip()
    return u if re.match(r"^(https?://|/)", u, re.I) else "#"


def render_md(body: str) -> str:
    """Markdown → HTML без сырого HTML: тексты частично строятся из внешних источников (RSS, ИИ),
    поэтому любые теги экранируются, а небезопасные ссылки обнуляются (защита от XSS)."""
    md = markdown.Markdown(extensions=["tables", "toc"])
    md.preprocessors.deregister("html_block")
    md.inlinePatterns.deregister("html")
    return SAFE_HREF.sub(lambda m: f'{m.group(1)}="#"', md.convert(body))


def json_ld(d) -> str:
    """JSON для <script>: экранируем < > &, чтобы заголовок с '</script>' не мог выйти из блока."""
    return (json.dumps(d, ensure_ascii=False)
            .replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026"))


def read_md(folder: Path) -> list[dict]:
    items = []
    for p in sorted(folder.glob("*.md"), reverse=True):
        text = p.read_text(encoding="utf-8")
        meta, body = {}, text
        m = re.match(r"---\n(.*?)\n---\n(.*)", text, re.S)
        if m:
            for line in m.group(1).splitlines():
                k, _, v = line.partition(":")
                try:
                    meta[k.strip()] = json.loads(v.strip())
                except json.JSONDecodeError:
                    meta[k.strip()] = v.strip().strip('"')
            body = m.group(2)
        items.append({"slug": p.stem, "meta": meta, "md": body,
                      "html": render_md(body), "excerpt": excerpt(body)})
    # Свежие сверху: по дате публикации, затем по имени файла
    items.sort(key=lambda a: (str(a["meta"].get("date", "")), a["slug"]), reverse=True)
    return items


def _rounded(v) -> bool:
    """Итог, округлённый регулятором до сотен (например, «1,2 трлн» = 1200 млрд), не годится для расчёта роста."""
    try:
        return abs(v) >= 1000 and float(v) % 100 == 0
    except (TypeError, ValueError):
        return False


def excerpt(md: str, limit: int = 220) -> str:
    """Первый содержательный абзац без разметки — для карточек и слайдера."""
    for block in re.split(r"\n\s*\n", md):
        b = block.strip()
        if not b or b[0] in "#|>-" or b.startswith("Источник:"):
            continue
        b = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", b)
        b = re.sub(r"[*_`]", "", b)
        b = re.sub(r"\s+", " ", b).strip()
        if len(b) <= limit:
            return b[:-1] + "…" if b.endswith(":") else b
        cut = b[:limit].rsplit(" ", 1)[0].rstrip(",;:—-")
        return cut + "…"
    return ""


def faq_from_md(md: str) -> list[dict]:
    """Вопросы-ответы из раздела «Вопросы и ответы» → JSON-LD FAQPage."""
    sec = re.split(r"\n##\s+[^\n]*(?:Вопросы и ответы|FAQ)[^\n]*\n", md, flags=re.I)
    if len(sec) < 2:
        return []
    block = re.split(r"\n##\s", sec[1])[0]
    pairs = re.findall(r"(?:\*\*|###\s*)(.+?\?)(?:\*\*)?\s*\n+(.+?)(?=\n\s*(?:\*\*|###)|\Z)", block, re.S)
    return [{"q": q.strip(" *#"), "a": re.sub(r"\s+", " ", a).strip()} for q, a in pairs]


class Site:
    def __init__(self, demo: bool = False):
        self.cfg = site_config()
        self.base = self.cfg["base_url"].rstrip("/")
        self.demo = demo
        self.env = Environment(loader=FileSystemLoader(HERE / "templates"),
                               autoescape=select_autoescape(["html"]))
        self.env.filters.update(fmt=fmt, pct=pct, tojson_ld=json_ld, url=safe_url)
        # Версия статики: /static/* кэшируется навсегда, поэтому меняем адрес при каждом изменении файлов.
        import hashlib
        self.env.globals["asset_v"] = hashlib.sha256(b"".join(
            p.read_bytes() for p in sorted((HERE / "static").iterdir()) if p.is_file())).hexdigest()[:10]
        self.pages: list[dict] = []        # для sitemap / llms.txt
        self.chunks: list[dict] = []       # для search-index.json

    # ---------- инфраструктура ----------
    def write(self, path: str, content: str):
        dest = OUT / path.lstrip("/")
        if path.endswith("/"):
            dest = dest / "index.html"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(content, encoding="utf-8")

    def render(self, tpl: str, path: str, lang: str, title: str, description: str, ld: list,
               alt: dict | None = None, text_for_ai: str = "", **ctx):
        url = self.base + path
        org = {"@type": "Organization", "@id": self.base + "/#org", "name": self.cfg["brand"],
               "url": self.base + "/", "email": self.cfg["contact_email"]}
        graph = [org, *ld]
        html_out = self.env.get_template(tpl).render(
            cfg=self.cfg, lang=lang, t=T[lang], title=title, description=description, url=url,
            path=path, alt=alt or {}, ld={"@context": "https://schema.org", "@graph": graph},
            cnames={**{k: v["name_ru"] for k, v in self.cfg["countries"].items()}, "all": "Регион"},
            countries=self.cfg["countries"], **ctx)
        self.write(path, html_out)
        self.pages.append({"path": path, "lang": lang, "title": title, "description": description, "alt": alt or {}})
        if text_for_ai:
            self.chunks.append({"url": url, "title": title, "lang": lang, "text": text_for_ai[:6000]})

    # ---------- сборка ----------
    def build(self):
        facts = all_facts()
        if any(f.get("demo") for f in facts) and not (self.demo or self.cfg.get("allow_demo_data")):
            raise SystemExit("В data/facts есть демо-данные. Удалите их или соберите с флагом --demo.")
        if OUT.exists():
            shutil.rmtree(OUT)
        shutil.copytree(HERE / "static", OUT / "static")
        self.ranks = rank.compute()
        self.meth = methodology()
        self.articles = {k: read_md(CONTENT / k / "ru") for k in ("reviews", "news", "guides")}
        for lang in self.cfg["languages"]:
            self.home(lang)
            for code in self.cfg["countries"]:
                self.country(lang, code, facts)
        self.methodology_page()
        self.articles_pages()
        self.about_page()
        self.datasets(facts)
        self.seo_files()
        (OUT / "search-index.json").write_text(json.dumps(self.chunks, ensure_ascii=False), encoding="utf-8")
        return len(self.pages)

    def alt(self, path_ru: str) -> dict:
        return {"ru": path_ru, "en": path_ru.replace("/ru/", "/en/", 1) if path_ru.startswith("/ru/") else "/en/"}

    def home(self, lang):
        path = "/" if lang == "ru" else "/en/"
        cards = []
        for code, c in self.cfg["countries"].items():
            r = self.ranks.get(code)
            cards.append({"code": code, "name": c[f"name_{lang}"], "period": r and r["period"],
                          "premiums": r and (r["facts"].get("market") or {}).get("premiums"),
                          "unit": r and r["facts"].get("unit"), "currency": c["currency"],
                          "leader": r and r["rows"] and r["rows"][0]["name"]})
        title = f"{self.cfg['brand']} — " + self.cfg[f"tagline_{lang}"]
        ld = [{"@type": "WebSite", "@id": self.base + "/#site", "name": self.cfg["brand"], "url": self.base + "/",
               "inLanguage": self.cfg["languages"], "publisher": {"@id": self.base + "/#org"}}]
        text = " ".join(f"{c['name']}: премии {fmt(c['premiums'])} {UNIT_RU.get(c['unit'] or '', '')} {c['currency']} "
                        f"за {c['period']}, лидер индекса — {c['leader']}." for c in cards if c["period"])
        self.render("home.html", path, lang, title, self.cfg[f"tagline_{lang}"], ld,
                    alt={"ru": "/", "en": "/en/"}, text_for_ai=text, cards=cards,
                    latest={k: v[:16] for k, v in self.articles.items()},
                    keyfig=self.key_figures(),
                    regulators=sorted(_sources_public(), key=lambda s: list(self.cfg["countries"]).index(s["country"])
                                      if s["country"] in self.cfg["countries"] else 99))

    def key_figures(self) -> dict | None:
        """Полоса ключевых цифр: последний отчёт регулятора и сравнение с тем же периодом год назад."""
        facts = all_facts()
        # Крупнейший рынок, по которому есть данные (порядок стран в конфиге = объём рынка)
        for code in self.cfg["countries"]:
            r = self.ranks.get(code)
            if not r:
                continue
            f = r["facts"]
            mk = f.get("market") or {}
            if not mk.get("premiums"):
                continue
            y, _, rest = r["period"].partition("-")
            prev_p = f"{int(y) - 1}{'-' + rest if rest else ''}"
            prev = next((g for g in facts if g["country"] == code and g["period"] == prev_p), None)
            pm = (prev or {}).get("market") or {}
            ch = lambda a, b: (a / b - 1) if a and b and not _rounded(b) else None
            pr = lambda m: (m["claims_paid"] / m["premiums"]) if m.get("claims_paid") is not None and m.get("premiums") else None
            return {"code": code, "name": self.cfg["countries"][code]["name_ru"], "period": r["period"],
                    "unit": UNIT_RU.get(f.get("unit"), ""), "currency": f.get("currency"), "source": f["source"],
                    "premiums": mk.get("premiums"),
                    # Рост, опубликованный регулятором, точнее нашего расчёта по округлённым итогам
                    "premiums_ch": (mk["premiums_yoy"] / 100 if mk.get("premiums_yoy") is not None
                                    else ch(mk.get("premiums"), pm.get("premiums"))),
                    "payout": pr(mk), "payout_prev": pr(pm) if pm and not _rounded(pm.get("premiums")) else None,
                    "assets": mk.get("assets"), "assets_ch": ch(mk.get("assets"), pm.get("assets")),
                    "claims": mk.get("claims_paid"), "claims_ch": ch(mk.get("claims_paid"), pm.get("claims_paid"))}
        return None

    def country(self, lang, code, facts):
        c = self.cfg["countries"][code]
        r = self.ranks.get(code)
        p = f"/{lang}/{code}/"
        name = c[f"name_{lang}"]
        history = sorted([f for f in facts if f["country"] == code], key=lambda f: period_key(f["period"]))
        units = UNIT_RU if lang == "ru" else UNIT_EN
        title = (f"Страховой рынок: {name} — премии, выплаты, рейтинг надёжности страховых компаний"
                 if lang == "ru" else f"{name} insurance market — premiums, claims, insurer reliability index")
        desc = (f"Официальные данные регулятора ({c['regulator_ru']}) по каждой страховой компании: {name}."
                if lang == "ru" else f"Official regulator data on every insurer in {name}.")
        ld = [{"@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": T[lang]["home"], "item": self.base + "/"},
            {"@type": "ListItem", "position": 2, "name": name, "item": self.base + p}]}]
        text = ""
        if r:
            f = r["facts"]
            ld.append(self.dataset_ld(f, name, lang))
            mk = f.get("market") or {}
            text = (f"{name}, {r['period']}: премии {fmt(mk.get('premiums'))}, выплаты {fmt(mk.get('claims_paid'))} "
                    f"{units.get(f.get('unit'), '')} {f.get('currency')}. Источник: {f['source']['title']} ({f['source']['url']}). "
                    + " ".join(f"{x['rank']}. {x['name']} — индекс {x['score']} ({x['grade']}), уровень выплат "
                               f"{pct(x['raw']['payout_ratio'])}." for x in r["rows"]))
        self.render("country.html", p, lang, title, desc, ld, alt=self.alt(f"/ru/{code}/"), text_for_ai=text,
                    code=code, c=c, name=name, r=r, history=history, METRIC=METRIC, units=units, meth=self.meth)
        if not r:
            return
        for row in r["rows"]:
            cp = f"/{lang}/{code}/{row['id']}/"
            series = []
            for f in history:
                for comp in f["companies"]:
                    if comp.get("id") == row["id"]:
                        series.append({"period": f["period"], "m": comp.get("metrics") or {}})
            t = (f"{row['name']} ({name}): надёжность, выплаты, премии — индекс CAIM"
                 if lang == "ru" else f"{row['name']} ({name}): reliability, claims, premiums")
            d = (f"{row['name']}: индекс надёжности {row['score']} из 100 ({row['grade']}), место {row['rank']} "
                 f"из {len(r['rows'])}, уровень выплат {pct(row['raw']['payout_ratio'])} за {r['period']}.")
            ld = [{"@type": "Organization", "name": row["name"], "address": {"@type": "PostalAddress", "addressCountry": code.upper()}},
                  {"@type": "BreadcrumbList", "itemListElement": [
                      {"@type": "ListItem", "position": 1, "name": T[lang]["home"], "item": self.base + "/"},
                      {"@type": "ListItem", "position": 2, "name": name, "item": self.base + p},
                      {"@type": "ListItem", "position": 3, "name": row["name"], "item": self.base + cp}]}]
            self.render("company.html", cp, lang, t, d, ld, alt=self.alt(f"/ru/{code}/{row['id']}/"),
                        text_for_ai=d + f" Источник: {r['facts']['source']['title']}.", row=row, r=r, name=name,
                        code=code, series=series, METRIC=METRIC, units=units, meth=self.meth, c=c)

    def dataset_ld(self, f, country_name, lang):
        return {"@type": "Dataset", "name": f"Insurance market data — {country_name}, {f['period']}",
                "description": f"Company-level insurance statistics for {country_name} ({f['period']}), normalized from "
                               f"official regulator publication: {f['source']['title']}.",
                "url": f"{self.base}/{lang}/{f['country']}/", "license": "https://creativecommons.org/licenses/by/4.0/",
                "creator": {"@id": self.base + "/#org"}, "isBasedOn": f["source"]["url"],
                "temporalCoverage": f["period"], "spatialCoverage": country_name,
                "dateModified": f["source"]["retrieved"][:10],
                "distribution": [{"@type": "DataDownload", "encodingFormat": "text/csv",
                                  "contentUrl": f"{self.base}/data/{f['country']}.csv"},
                                 {"@type": "DataDownload", "encodingFormat": "application/json",
                                  "contentUrl": f"{self.base}/data/{f['country']}.json"}]}

    def methodology_page(self):
        md = self.meth
        text = " ".join(f"{v['title_ru']} ({v['formula']}, вес {v['weight']}): {v['why_ru']}" for v in md["indicators"].values())
        self.render("methodology.html", "/ru/methodology/", "ru", "Методология индекса надёжности CAIM",
                    "Как считается индекс надёжности страховых компаний Центральной Азии: формулы, веса, источники.",
                    [], alt={"ru": "/ru/methodology/", "en": "/ru/methodology/"}, text_for_ai=text, m=md)

    def articles_pages(self):
        kinds = {"reviews": ("Article", "Аналитика"), "news": ("NewsArticle", "Новости"), "guides": ("Article", "Гайды")}
        for kind, (schema, label) in kinds.items():
            items = self.articles[kind]
            for a in items:
                p = f"/ru/{kind}/{a['slug']}/"
                desc = re.sub(r"\s+", " ", re.sub(r"[#*_>\[\]()]", "", a["md"])).strip()[:200]
                ld = [{"@type": schema, "headline": a["meta"].get("title"), "datePublished": a["meta"].get("date"),
                       "dateModified": a["meta"].get("updated", a["meta"].get("date")), "inLanguage": "ru",
                       "author": {"@id": self.base + "/#org"}, "publisher": {"@id": self.base + "/#org"},
                       "mainEntityOfPage": self.base + p,
                       **({"isBasedOn": a["meta"]["source_url"]} if a["meta"].get("source_url") else {})}]
                faq = faq_from_md(a["md"])
                if faq:
                    ld.append({"@type": "FAQPage", "mainEntity": [
                        {"@type": "Question", "name": x["q"], "acceptedAnswer": {"@type": "Answer", "text": x["a"]}} for x in faq]})
                self.render("article.html", p, "ru", a["meta"].get("title", a["slug"]), desc, ld,
                            alt={"ru": p, "en": p}, text_for_ai=a["md"], a=a, kind=kind, label=label)
            self.render("list.html", f"/ru/{kind}/", "ru", label, f"{label} CAIM", [],
                        alt={"ru": f"/ru/{kind}/", "en": f"/ru/{kind}/"}, items=items, kind=kind, label=label)

    def about_page(self):
        self.render("about.html", "/ru/about/", "ru", "О проекте CAIM: редакционная политика и источники",
                    "Кто делает CAIM, откуда данные, как исправляются ошибки, как ресурс использует ИИ.", [],
                    alt={"ru": "/ru/about/", "en": "/ru/about/"},
                    text_for_ai=self.cfg["editorial"]["owner_disclosure_ru"], sources=_sources_public())

    def datasets(self, facts):
        d = OUT / "data"
        d.mkdir(exist_ok=True)
        by_c: dict[str, list] = {}
        for f in facts:
            by_c.setdefault(f["country"], []).append(f)
        rows_all = []
        for code, fs in by_c.items():
            rows = []
            for f in sorted(fs, key=lambda x: period_key(x["period"])):
                for comp in f["companies"]:
                    for k, v in (comp.get("metrics") or {}).items():
                        rows.append({"country": code, "period": f["period"], "period_type": f.get("period_type"),
                                     "company_id": comp.get("id"), "company": comp["name"], "metric": k, "value": v,
                                     "unit": f.get("unit"), "currency": f.get("currency"),
                                     "source_url": f["source"]["url"], "retrieved": f["source"]["retrieved"],
                                     "source_sha256": f["source"]["sha256"]})
            rows_all += rows
            (d / f"{code}.json").write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
            buf = io.StringIO()
            if rows:
                w = csv.DictWriter(buf, fieldnames=list(rows[0]))
                w.writeheader()
                w.writerows(rows)
            (d / f"{code}.csv").write_text(buf.getvalue(), encoding="utf-8")
        (d / "all.json").write_text(json.dumps(rows_all, ensure_ascii=False), encoding="utf-8")
        self.render("data.html", "/ru/data/", "ru", "Открытые данные о страховании в Центральной Азии (CSV, JSON)",
                    "Нормализованная статистика регуляторов по всем страховым компаниям региона. Лицензия CC BY 4.0.",
                    [], alt={"ru": "/ru/data/", "en": "/ru/data/"}, codes=sorted(by_c))

    def seo_files(self):
        b = self.base
        # sitemap с hreflang
        urls = []
        for p in self.pages:
            alts = "".join(f'<xhtml:link rel="alternate" hreflang="{l}" href="{b}{u}"/>' for l, u in p["alt"].items())
            urls.append(f"<url><loc>{b}{html.escape(p['path'])}</loc>{alts}</url>")
        (OUT / "sitemap.xml").write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
            'xmlns:xhtml="http://www.w3.org/1999/xhtml">' + "".join(urls) + "</urlset>", encoding="utf-8")
        # robots: открыты все поисковые и ИИ-боты — нам нужно, чтобы нас цитировали
        bots = ["GPTBot", "OAI-SearchBot", "ChatGPT-User", "ClaudeBot", "Claude-SearchBot", "PerplexityBot",
                "Google-Extended", "Googlebot", "Bingbot", "YandexBot", "Applebot-Extended"]
        (OUT / "robots.txt").write_text("".join(f"User-agent: {x}\nAllow: /\n\n" for x in bots) +
                                        f"User-agent: *\nAllow: /\n\nSitemap: {b}/sitemap.xml\n", encoding="utf-8")
        # llms.txt — краткая карта для языковых моделей
        lines = [f"# {self.cfg['brand']}", "", f"> {self.cfg['tagline_en']}. {self.cfg['tagline_ru']}.", "",
                 "Data is normalized from official regulator publications; every figure links to its source document.",
                 f"Cite as: {self.cfg['brand']} ({b}), with the page URL and data period.", "", "## Key pages"]
        for p in self.pages:
            if p["lang"] == "ru" or p["path"] == "/en/":
                lines.append(f"- [{p['title']}]({b}{p['path']}): {p['description'][:160]}")
        lines += ["", "## Data", f"- [All data JSON]({b}/data/all.json)",
                  *[f"- [{c} CSV]({b}/data/{c}.csv)" for c in self.cfg["countries"]]]
        (OUT / "llms.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
        (OUT / "llms-full.txt").write_text("\n\n".join(f"# {c['title']}\nURL: {c['url']}\n\n{c['text']}" for c in self.chunks),
                                           encoding="utf-8")
        # RSS
        news = self.articles["news"][:30] + self.articles["reviews"][:10]
        items = "".join(f"<item><title>{html.escape(a['meta'].get('title', ''))}</title>"
                        f"<link>{b}/ru/{'news' if a in self.articles['news'] else 'reviews'}/{a['slug']}/</link>"
                        f"<pubDate>{a['meta'].get('date', '')}</pubDate></item>" for a in news)
        (OUT / "rss.xml").write_text(f'<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel>'
                                     f"<title>{self.cfg['brand']}</title><link>{b}/</link>"
                                     f"<description>{html.escape(self.cfg['tagline_ru'])}</description>{items}</channel></rss>",
                                     encoding="utf-8")
        (OUT / "_headers").write_text("/*\n  X-Content-Type-Options: nosniff\n  Referrer-Policy: strict-origin-when-cross-origin\n"
                                      "/static/*\n  Cache-Control: public, max-age=31536000, immutable\n"
                                      "/data/*\n  Access-Control-Allow-Origin: *\n", encoding="utf-8")


def _sources_public():
    from pipeline.common import sources
    return [s for s in sources() if s["trust"] in ("A", "B")]


if __name__ == "__main__":
    n = Site(demo="--demo" in sys.argv).build()
    print(f"Собрано страниц: {n} → {OUT}")
