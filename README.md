# Central Asia Insurance Market (CAIM) — Страховой рынок Центральной Азии

Автоматическое медиа: само собирает отчёты регуляторов пяти стран, извлекает цифры,
проверяет их, раскладывает по компаниям в порядке премий, пишет аналитику и новости,
отвечает на вопросы посетителей и публикует всё так, чтобы ИИ-поисковики цитировали ресурс.

## Как это работает

```
Регуляторы и СМИ ──► fetch (архив + SHA-256) ──► extract (2 независимых ИИ-прохода)
      ──► validate (сверка, арифметика, скачки) ──► rank (таблица по премиям, без оценок)
      ──► write (тексты; каждое число сверяется с данными) ──► Pull Request
      ──► авто-слияние, если всё чисто / ваше «Approve», если нет
      ──► build (статический сайт + JSON-LD + llms.txt + датасеты) ──► Cloudflare CDN
      ──► IndexNow + Telegram ──► GEO-мониторинг цитирования ──► новые гайды по вопросам читателей
```

| Модуль | Что делает |
|---|---|
| `pipeline/fetch.py` | Скачивает новые отчёты и новости по реестру `config/sources.yaml`, архивирует навсегда |
| `pipeline/extract.py` | Извлекает цифры из PDF/Excel/HTML двумя проходами ИИ |
| `pipeline/validate.py` | Совпадение проходов, сумма = итог, невозможные значения, скачки → оценка уверенности |
| `pipeline/rank.py` | Таблица компаний по премиям: доля, уровень выплат, рост. Оценок и баллов нет |
| `pipeline/write.py` | Обзоры; текст с неподтверждённым числом не публикуется |
| `pipeline/news.py` | Отбор и короткие заметки со ссылкой на первоисточник |
| `pipeline/geo_monitor.py` | Еженедельно проверяет, цитирует ли ИИ ресурс |
| `pipeline/questions.py` | Вопросы посетителей → черновики новых гайдов |
| `site/build.py` | Генерация сайта, разметки, датасетов, sitemap, llms.txt |
| `.github/workflows/security.yml` | Проверка безопасности каждого PR (anthropics/claude-code-security-review) |
| `functions/api/ask.js` | «Спросить CAIM» — ответы только по данным сайта, со ссылками |

## Запуск с нуля (один раз, ~2 часа, без программирования)

1. **Домен.** Купите домен (например, centralasiainsurance.org) и впишите его в `config/site.yaml` → `base_url`.
2. **GitHub.** Создайте аккаунт и приватный репозиторий, загрузите туда эту папку
   (Add file → Upload files). Установите приложение GitHub на телефон — через него вы будете одобрять публикации.
3. **Cloudflare.** Бесплатный аккаунт → Workers & Pages → Create → Pages → проект `caim`.
   Подключите домен. Создайте два KV-хранилища: `QUESTIONS` и `RATE`, привяжите их к проекту
   (Settings → Functions → KV bindings). В Settings → Environment variables добавьте `ANTHROPIC_API_KEY`.
4. **Ключ Claude API.** console.anthropic.com → API Keys. Поставьте лимит расходов в консоли (рекомендую $150/мес).
5. **Telegram.** Создайте канал и бота через @BotFather, добавьте бота администратором канала.
6. **Секреты в GitHub** (Settings → Secrets and variables → Actions):
   `ANTHROPIC_API_KEY`, `CLOUDFLARE_API_TOKEN`, `CF_ACCOUNT_ID`, `CF_KV_QUESTIONS_ID`,
   `TELEGRAM_BOT_TOKEN`, `INDEXNOW_KEY` (любая строка из 32 букв и цифр).
7. **Разрешения.** Settings → Actions → General → «Allow GitHub Actions to create and approve pull requests».
8. **Первый прогон.** Actions → pipeline → Run workflow → `daily`. Через 10–20 минут придёт Pull Request с отчётом.
9. **Поисковики.** Добавьте сайт в Google Search Console, Bing Webmaster Tools и Яндекс Вебмастер, отправьте `sitemap.xml`.

## Ваша работа после запуска (≈1–2 часа в неделю)

- Получили уведомление «🟡 Нужна проверка» → открыли PR в приложении GitHub → прочитали отчёт
  (там прямо написано, какая цифра вызвала сомнение) → сверили с документом по ссылке → Approve.
- Раз в квартал — просмотреть обзоры перед публикацией и ответить на письма компаний (право ответа).
- Черновики гайдов о законах всегда приходят на одобрение — это осознанное решение: юридическая ошибка дороже минуты проверки.

## Проверка локально

```bash
pip install -r requirements.txt
python -m pytest -q                 # тесты защит
python -m pipeline.run demo         # вымышленные демо-данные
python site/build.py --demo         # сборка в папку dist/
rm -rf data/facts/tj content/reviews  # удалить демо перед боевым запуском
```

## Расширение

- Новый источник — одна запись в `config/sources.yaml`.
- Новый язык — добавить код в `languages` в `config/site.yaml` (тексты данных уже двуязычные).
- Изменение того, как собираются и проверяются данные, — правка `pipeline/` и страницы `/ru/methodology/`; история изменений хранится в Git.
