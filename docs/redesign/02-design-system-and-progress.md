# CAIM Glass Horizon — design system, progress and test results

Status: Phases 2–3 are implemented in a working copy, and Phase 5 is started (Regulation Monitor). **Nothing is deployed.** The live site is unchanged.

## Design system (as implemented)
All tokens live in `:root` in `site/static/style.css`. Components take colours only from these tokens.

| Token | Value | Use |
|---|---|---|
| `--navy` / `--ink` | #0B1930 | Text, headings |
| `--blue` / `--lapis` | #174B86 | Links, nav, primary controls, selected tab |
| `--glass-blue` | #3CA6FF | Chart bars, focus ring, map |
| `--cyan` | #00C2FF | Map highlight |
| `--ice` / `--sunken` | #E6F4FF / #EAF3FC | Soft surfaces, table headers |
| `--bg` | #F4F8FC | Page background |
| `--orange` | #FF7A00 | Logo slash, eyebrow, active-nav underline, chart line |
| CTA orange | #E86E00 → #D45F00 | Large CTA, white 19px bold text (≥3:1, AA large) |
| Small orange | #C25400 → #B94F00 | Small orange buttons (≥4.6:1) |
| `--good` / `--bad` | #16845B / #C74646 | Up/down changes (also marked ▲/▼, so colour is not the only cue) |
| `--ink-2` / `--ink-3` | #3A4A61 / #56657C | Secondary text (8.0:1 / 5.5:1 on background) |
| Radii | 10 / 14 / 20 px | Controls / cards / panels |

**Typography.** Inter (OFL), self-hosted with Latin, Latin-ext and Cyrillic subsets (~180 KB for all four, loaded by unicode-range). Google Fonts are removed, and so is their CSP allowance. H1 is 54 px on the homepage (36 px on mobile) and 40 px on internal pages. Figures use tabular numerals.

**Glass.** `rgba(255,255,255,.72)` with `blur(14px)`. Without `backdrop-filter` support it falls back to `rgba(255,255,255,.88)`. Blur sits only behind larger containers; small text sits on near-opaque surfaces.

**Components.** Glass header, nav dropdowns, mobile drawer, bottom mobile nav, buttons (CTA / primary / secondary / ghost / small), KPI card, country button, map pin, data panel, tabs, filter chips, chart container, donut and legend, news and event rows, section shortcuts, and a filter form. Existing templates keep their class names and are restyled, so every existing page works unchanged.

**Strings.** All new UI text is in `site/i18n.yaml` (ru, en), merged into the central `T` dictionary. tg/uz/kk/ky slots are ready but need native-speaker review.

## What is implemented
| Item | State | Data source |
|---|---|---|
| Header | Done. Nav is Home · Markets ▾ · Companies · Statistics · Analytics · News · Regulation · Events · About ▾, plus search, language and Subscribe. Active state has an orange underline. Burger drawer at ≤1180 px | — |
| Interactive map | Done. Natural Earth 1:50m borders in an Albers projection (`scripts/build_map.py` → `site/static/map-ca.json`). Hover/focus syncs with the country list; click opens the country page. Pins show real insurer counts from the regulator registers | Natural Earth (public domain) |
| Country list | Done. Each country shows its latest reporting period; Turkmenistan shows "No open statistics" | regulator facts |
| KPIs | Done. Premiums, claims (USD, latest period reported by all 4 open markets, YoY in USD), claims ratio (pp change), insurer count, and penetration and density by country (2025). Each card shows its period and scope; sources and FX notes sit below | NBK, NAPP, Госфиннадзор, NBT; central-bank FX; national statistics offices |
| Market dynamics | Done. Premiums / Claims / Assets / Growth tabs × country chips. Each country uses its own longest series of one period type. Shows "regulator does not publish this indicator" where missing. An accessible data table is included | regulator facts |
| Market share | Done. Donut for the common USD period; Turkmenistan listed as "No data available" | `/compare/` data |
| News / events | Done. RU: latest news. EN: latest regulator licence decisions, built from structured fields with no translation of text. Events use the 6 upcoming entries; EN names were added to `events.yaml` (translations of names, marked as such) | content files |
| Section shortcuts | Done (5) | — |
| Regulation Monitor | Done: `/ru/regulation/` (52 entries: 31 licence decisions + 21 compulsory-insurance laws) and `/en/regulation/` (licence decisions). Filters by country, type and text. Shows the official link per entry and a disclaimer that only the original text is binding | `licenses.yaml`, `compulsory.yaml` |
| Internal pages | Restyled via tokens (all 299 pages). Country illustration recoloured to the blue palette | — |

No mockup figures are used anywhere. Example of real values on the homepage right now: Q1 2026, KZ+UZ+KG+TJ premiums USD 1.35 bn (+22.2% vs Q1 2025 in USD), claims USD 327 m, claims ratio 24.2%.

## Test results (working copy, 25 Dec 2026)
| Check | Result |
|---|---|
| pytest | 48 passed |
| node tests | 17 passed, 0 failed |
| Build | 299 pages (+2 new: `/ru/regulation/`, `/en/regulation/`) |
| Internal links | 0 broken across 326 HTML files |
| JSON-LD | 0 parse errors |
| Cyrillic on EN pages | 0 |
| Horizontal overflow | 0 across 35 page types × 320 / 390 / 768 / 1440 px; homepage also checked at 375, 430, 1024, 1100, 1180, 1280, 1366, 1600 |
| JS errors | 0 |
| Contrast (WCAG AA, computed per text node) | 0 failures on home RU/EN, regulation, country, companies, compare; desktop and mobile |
| Keyboard | Tabs move with arrow keys; drawer and "More" move focus into the menu; visible focus ring |
| Regulation filters | TJ + Law → 6 rows; text "брокер" → 7 rows |
| CLS (mobile home) | 0 |
| Home weight | 10 requests, 285 KB uncompressed (Cloudflare compresses CSS/JS/HTML) |

## Not done yet (next phases)
- Phase 4: country pages and company directory in the new layout. They are restyled but keep the old structure, so there are no new filters yet. Analytics page with indicator and period selectors plus CSV export.
- Phase 5: news filters (country/category/search); EN news listing.
- Phase 6: admin editing for regulation entries.
- Phase 8: deploy. This needs a staging preview first (approval requested).
