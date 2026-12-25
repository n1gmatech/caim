# CAIM Glass Horizon — Phase 1 Audit

Audited: production site https://centralasiainsurance.org and repo `n1gmatech/caim` at `2e08b62` (25 Dec 2026).
Status: live site is healthy. The last deploy succeeded, and the CSP, HSTS, 404 page and new catalogue pages all work.

## 1. Technical and content audit

### Stack (as built, not assumed)
| Layer | What it is |
|---|---|
| Site generator | Python 3.12 + Jinja2. `site/build.py` (class `Site`) renders 28 templates into static HTML (`dist/`) |
| Frontend | Static HTML with one CSS file (`site/static/style.css`, 58 KB) and one vanilla JS file (`app.js`, 22 KB). No framework, no npm build |
| Backend | Cloudflare Pages Functions: `functions/_middleware.js`, `/api/ask` (Claude Q&A over site content), `/api/hit` (view stats), `/api/admin/*` |
| Storage | No database. Facts are JSON in git (`data/facts/<country>/<period>.json`), content is YAML/Markdown in git, and counters live in Cloudflare KV (`QUESTIONS`, `RATE`) |
| CMS | Own admin at `/admin/` (`site/admin/*`, `lib/admin.js`). It edits YAML/Markdown under `content/`, commits through the GitHub API and merges bot PRs. Login is password + signed session (4 h, revocable) |
| Data pipeline | `pipeline/*` runs as a daily GitHub Action. It fetches regulator reports (`config/sources.yaml`), extracts tables with Claude, validates, opens a PR, and auto-merges above confidence 0.9. It also collects news |
| Hosting/deploy | GitHub Actions `deploy.yml`: on push to `main` it runs pytest, builds, deploys with `wrangler pages deploy`, then IndexNow and Telegram |
| Tests | 48 pytest + 17 node tests, all passing |
| SEO | Sitemap with lastmod/hreflang, canonical URLs, JSON-LD (Organization, Dataset, FAQPage, NewsArticle), llms.txt, RSS, OG images |
| Languages | `ru` (default, full) and `en` (data pages, about, methodology). News, reviews, guides and events are RU-only |

### Visual system today
- Warm "paper" palette (#f7f5f0 background, lapis-blue accent). Fonts are Source Serif 4 + IBM Plex loaded from Google Fonts.
- The homepage has a decorative landscape panorama (`site/art.py`), **not a geographic map**. There is no interactive map anywhere.
- Charts are CSS bar charts on country pages (RU only).

### URL inventory (324 HTML files)
| Section | URLs | Count |
|---|---|---|
| Home | `/`, `/en/` | 2 |
| Country pages | `/ru|en/{kz,uz,kg,tj,tm}/` | 10 |
| Company directory and cards | `/ru/companies/…`, `/en/companies/…`, incl. `/companies/{code}/`, `/companies/compare/`, `/companies/podtverdit/`, `/companies/obrazec/` | 247 |
| News | `/ru/news/…` | 32 |
| Reviews / guides | `/ru/reviews/…`, `/ru/guides/…` | 14 |
| Analytics | `/ru|en/compare/` (USD comparison) | 2 |
| Data | `/ru|en/data/` + CSV/JSON downloads | 2 + files |
| Reference | `/ru/litsenzii/` (licence events), `/ru/obyazatelnoe-strahovanie/` (compulsory lines) | 2 |
| Events | `/ru/events/` | 1 |
| About, methodology, partners | `/ru|en/about/`, `/ru|en/methodology/`, `/ru/partners/` | 5 |
| Widgets | `/embed/{kz,uz,kg,tj}/` | 4 |
| System | `/admin/`, `/404.html`, `/en/404.html`, `/sitemap.xml`, `/rss.xml`, `/llms.txt`, `/search-index.json` | — |

### Issues found that the brief targets
1. The interface does not follow Glass Horizon (palette, type, surfaces).
2. There is no geographic map. The current panorama is decorative.
3. The navigation lacks Statistics, Analytics and Regulation entries. Analytics (`/compare/`) and Statistics (`/data/`) exist but are hidden in a dropdown.
4. There is no Regulation Monitor page, although verified regulatory records already exist (`content/licenses.yaml`, `content/compulsory.yaml`).
5. EN users get RU-only news, events and reviews.
6. Fonts come from Google, which costs an extra origin and is a privacy point. Self-hosted Inter fits the brief better.

## 2. Functionality that must be preserved
- All 324 URLs above, unchanged. New sections get new URLs; nothing is renamed without a redirect.
- Data pipeline, auto-PRs, the "Нужна проверка" review label, and auto-merge rules.
- Admin panel: login, content editing, bot-PR merge, attention list, stats.
- `/api/ask` site Q&A, site search (`search-index.json`, Latin/Cyrillic), view stats.
- Open data downloads (CSV/JSON) and Dataset markup; embed widgets.
- JSON-LD, sitemap, hreflang, canonical URLs, RSS, llms.txt, IndexNow, Telegram announcements.
- Security headers (CSP, HSTS, Permissions-Policy), rate limits, admin session rules.
- Editorial rules: no ratings or verdicts, regulator figures only with source links, companies ordered by premiums, market share instead of rank.
- Company card "confirm" flow and sample profile.

## 3. Data availability by market
| Market | Regulator source (trust A) | Periods held | Market metrics | Company-level data | Gaps |
|---|---|---|---|---|---|
| Kazakhstan | National Bank of Kazakhstan, per-company Excel; ARDFM reviews | 2023 → 2026-Q3 (12 files) | premiums, net premiums, claims, net claims, assets, reserves, equity, net profit | 25 insurers | Life/non-life split only via company type |
| Uzbekistan | NAPP quarterly open-data PDFs | 2024-H1 → 2026-Q1 (6) | premiums, claims, liabilities, charter capital, contracts, reinsurance ceded, YoY | 37 insurers | No assets; 2026-H1 company file not yet published in the form the parser expects |
| Kyrgyzstan | Financial Market Regulation and Supervision Service (Госфиннадзор), premiums and claims by company | 2024-H1 → 2026-H1 (8) | premiums, claims, reinsurance ceded | 17 insurers | **No 2025 full-year file**; no assets |
| Tajikistan | National Bank of Tajikistan quarterly reviews | 2020-H1 → 2026-Q3 (23) | premiums, claims, assets, liabilities, charter capital, contracts | Market totals only (NBT publishes no per-company figures) | Company figures |
| Turkmenistan | None public. State monopoly (Türkmengosstrakh), Ministry of Finance and Economy | — | — | — | **No open statistics**. The page shows "No data available" |

Macro data (`config/macro.yaml`): GDP and population from the national statistics offices. These allow penetration and density where years match.

**Comparability rules this forces:**
- A regional premium total exists only for a period every market reports. Right now none qualifies, because KG has no 2025 annual figure. The homepage therefore shows per-country KPIs, each with its own period.
- Cross-country comparison stays in USD on `/compare/` with the documented FX source.
- Turkmenistan is never shown with figures.

## 4. Phased implementation plan
| Phase | Scope | Where |
|---|---|---|
| 2 Design system | Glass Horizon tokens, self-hosted Inter, glass header, buttons, cards, tables, tabs, forms, chart containers, mobile drawer; applied site-wide by restyling existing classes, so all templates keep working | working copy → staging |
| 3 Homepage | New hero, an interactive SVG map built from Natural Earth (public domain) boundaries, country cards synced with the map, per-country KPIs with source/period/updated date, a dynamics chart from the real fact files, news, events, shortcuts | working copy → staging |
| 4 Market pages | Country pages and the directory in the new system; analytics page with country, indicator and period filters plus CSV export | staging |
| 5 Editorial/regulatory | `/ru/regulation/` and `/en/regulation/` built from the existing verified licence events and compulsory-insurance laws; news/events filters; EN listings | staging |
| 6 CMS | Admin editing for regulation entries; source fields required on save | staging |
| 7 QA | Playwright at 320/375/390/430/768/1280/1440; contrast, keyboard, link check, JSON-LD, Lighthouse | staging |
| 8 Deploy | Checklist, rollback (`git revert` of one merge commit), production deploy only after your approval | production |

## 5. Risks, missing information, decisions
### Need your approval
1. **Staging environment.** Add a `staging` branch that deploys to a Cloudflare preview URL with `noindex` and no IndexNow or Telegram posts. This needs one change to `deploy.yml` on `main`. It does not touch the live pages.
2. **Navigation change on the live site (when released).** The top menu becomes Markets · Companies · Statistics · Analytics · News · Regulation · Events · About. Reviews and Guides move under News. Partners moves to the footer. All URLs are kept.
3. **New public section** Regulation Monitor (`/ru/regulation/`, `/en/regulation/`), seeded only from verified records already on the site.

### Missing information
- **The approved Glass Horizon mockup image is not available in this session.** Implementation follows the brief's written tokens and rules; please attach the Desktop + Mobile mockup to match exact layout.
- A CAIM logo file (the brief mentions orange accents "inspired by the CAIM logo"). The repo only has a "CA" mark.
- Kyrgyzstan 2025 annual premiums (needed for any regional 2025 total).
- Decision on owner disclosure on About (you deferred it; untouched).

### Risks
- Natural Earth borders are generalised: Fergana valley enclaves are simplified, and the 2025 KG–TJ border agreement may not be reflected at this scale. Mitigation: label the map as a schematic with the source credited.
- Glass effects on low-end phones. Mitigation: blur only on the header and overlays, with an opaque fallback where `backdrop-filter` is unsupported.
- RU-only editorial content on EN pages until translations are reviewed by people (the brief forbids unreviewed machine translation of legal text).
- Kazakh, Uzbek, Kyrgyz and Tajik interfaces need human reviewers; they are planned, not built.
- A stray `data/facts/ru/` (Russia, CBR) file exists. It is not published and is left as is.
