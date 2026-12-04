# Маркетинговые навыки агентов (coreyhaines31/marketingskills, лицензия MIT)

Навыки — это файлы SKILL.md со знаниями и порядком работы по конкретной задаче. Агент Claude Code
подгружает навык, когда задача ему соответствует, или по прямому вызову `/имя-навыка`.
Перед работой каждый навык читает `.agents/product-marketing.md` — контекст CAIM.

## Установка (один раз, в корне репозитория на сервере агентов)
```bash
bash scripts/install_skills.sh
```

## Приоритет
`agents/_shared/EDITORIAL_RULES.md` и `.agents/product-marketing.md` (раздел «Запрещено»)
**главнее** любых советов навыков. Навыки написаны для роста SaaS-продуктов; если навык предлагает
давление на клиента, покупку ссылок, накрутку, попапы или массовые страницы без данных — не делать.

## Кому какие навыки

| Агент | Навыки | Для чего |
|---|---|---|
| Главный редактор | content-strategy, competitor-profiling, marketing-plan, marketing-council | План тем, досье конкурентов, годовой план продвижения издания, взвешивание спорных решений |
| Аналитики стран | content-strategy, copy-editing | Темы по своей стране, вычитка комментариев |
| Фактчекер | copy-editing | Вычитка формулировок (цифры и факты — по редакционным правилам) |
| Инженер источников | schema, seo-audit, site-architecture, programmatic-seo, analytics | Разметка JSON-LD, технический аудит, структура адресов, страницы компаний/стран из данных, счётчики |
| Автор гайдов и переводчик | copywriting, copy-editing, free-tools, ai-seo | Понятные гайды, калькуляторы и помощники как полезные инструменты, блоки «короткий ответ» для ИИ |
| Аналитик GEO и СМИ | ai-seo, public-relations, link-building, social, analytics, marketing-loops | Цитирование в ИИ, работа со СМИ, честные ссылки, Telegram/LinkedIn, метрики, регулярные отчёты |
| Составитель Fact Book | launch, public-relations, image, copy-editing | Выпуск Fact Book к форуму, пресс-релиз, обложки и графики, вычитка |

Не устанавливаются (не соответствуют целям сейчас): ads, ad-creative, pricing, paywalls, popups,
churn-prevention, cold-email, prospecting, revops, sales-enablement, signup, referrals, offers,
aso, sms, onboarding, attribution, ab-testing, cro, lead-magnets, influencer-marketing,
directory-submissions, marketing-psychology.
