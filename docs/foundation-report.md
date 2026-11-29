# 01 — Capital Atlas Foundation

## Что работает

- Дашборд получает демонстрационный портфель через FastAPI. На срезе 31 октября 2026 года активы составляют $296 450, обязательства $48 500, чистый капитал $247 950.
- В интерфейсе доступны восемь KPI, шесть периодов графика капитала, структуры по категориям и валютам, денежные потоки в графике и таблице, динамика пассивного дохода и его источники, цели и пояснения к факторам риска.
- Открываются все 11 разделов. Девять разделов зарезервированы под будущие модули и имеют отдельные страницы с обозначением статуса.
- Светлая и тёмная темы, состояние настольного меню, период и выбранные представления сохраняются в локальной SQLite. На телефоне используется выдвижное меню.

[Структура и запуск](../README.md) · [Архитектура, хранение и контракт API](architecture.md) · [Правила для следующих изменений](../AGENTS.md)

## Выполненные проверки

| Проверка | Результат |
| --- | --- |
| Восстановленное окружение `fintools` | Python 3.12.14, Node.js 24.22.3, npm 11.19.1, SQLite CLI 3.46.1, Playwright 1.65.1 и Chromium 156.0.8078.79. `pip check` и четыре smoke-теста среды прошли |
| Установка и запуск | Скрипты Bash собрали интерфейс и запустили Uvicorn на `127.0.0.1:4173` |
| HTTP и SQLite | Проверены HTML и три API чтения через запущенный сервер, `PRAGMA integrity_check` вернул `ok`, применена миграция `0001_preferences` |
| TypeScript и Vite | Проверка типов и production-сборка прошли |
| Python | 13 проверок pytest прошли. Среди них сверка сумм, периоды, Decimal, миграция, повторное открытие SQLite, параллельное обновление настроек и контракт API |
| Chromium | 14 сценариев Playwright прошли. Проверены навигация, элементы управления и подсказки графика, сохранение настроек, мобильное меню, повтор после ошибки API и отсутствие внешних запросов в базовом сценарии |
| Адаптивность | Проверены 1920 × 1080, 1440 × 900, 1280 × 720 и 390 × 844 в обеих темах. Проверки не обнаружили горизонтальной прокрутки документа, пересечений карточек или переполнения проверенных элементов |

## Скриншоты

Playwright сохраняет четыре полноразмерных скриншота страницы в `artifacts/screenshots/`. Настольный viewport — 1440 × 900, мобильный — 390 × 844. Файлы скриншотов — `desktop-dark.png`, `desktop-light.png`, `mobile-dark.png`, `mobile-light.png`.

## Ограничения и открытые проверки

- Данные синтетические, базовая валюта — USD. Выбор другой валюты станет доступен вместе с конвертацией. Описания факторов риска демонстрационные.
- Windows 10/11 и физический смартфон недоступны в окружении проверки. Мобильный сценарий выполнен в эмуляции Chromium. Workflow для Linux и Windows подготовлен, запуск GitHub Actions остаётся открытой проверкой.
- Репозиторий GitHub был пуст на момент подготовки. Изменения подготовлены в локальной ветке `work` для последующего ревью.

## Следующий этап

Утвердить финансовую методологию и правила сверки. В первую очередь определить модель активов и обязательств, представление валютных сумм и исторических оценок, правила округления и расчёта чистого капитала. Затем применить методологию к одному сквозному сценарию учёта с миграциями и проверкой согласованности.

## Файлы первого коммита

<details>
<summary>Полный список</summary>

```text
.env.example
.github/workflows/checks.yml
.gitignore
AGENTS.md
README.md
backend/__init__.py
backend/alembic.ini
backend/api/__init__.py
backend/api/routes.py
backend/api/schemas.py
backend/config.py
backend/main.py
backend/migrations/env.py
backend/migrations/script.py.mako
backend/migrations/versions/0001_preferences.py
backend/requirements-dev.txt
backend/requirements.txt
backend/services/__init__.py
backend/services/dashboard.py
backend/storage/__init__.py
backend/storage/database.py
backend/storage/preferences.py
backend/tests/test_dashboard.py
backend/tests/test_storage.py
demo/README.md
demo/portfolio.json
docs/architecture.md
docs/foundation-report.md
frontend/browser-test.ts
frontend/index.html
frontend/package-lock.json
frontend/package.json
frontend/playwright.config.ts
frontend/src/app/App.tsx
frontend/src/app/Header.tsx
frontend/src/app/Sidebar.tsx
frontend/src/app/Status.tsx
frontend/src/app/navigation.ts
frontend/src/components/SegmentedControl.tsx
frontend/src/components/ui/LICENSE.md
frontend/src/components/ui/button.tsx
frontend/src/components/ui/card.tsx
frontend/src/components/ui/tooltip.tsx
frontend/src/features/dashboard/AllocationCard.tsx
frontend/src/features/dashboard/CapitalCard.tsx
frontend/src/features/dashboard/Chart.tsx
frontend/src/features/dashboard/Dashboard.tsx
frontend/src/features/dashboard/FlowCards.tsx
frontend/src/features/dashboard/Metrics.tsx
frontend/src/features/dashboard/PlanningCards.tsx
frontend/src/features/dashboard/chartOptions.ts
frontend/src/features/dashboard/format.ts
frontend/src/features/dashboard/types.ts
frontend/src/features/settings/SettingsPage.tsx
frontend/src/features/settings/preferences.ts
frontend/src/lib/api.ts
frontend/src/lib/utils.ts
frontend/src/main.tsx
frontend/src/styles.css
frontend/tsconfig.json
frontend/vite.config.ts
scripts/install.ps1
scripts/install.sh
scripts/local.ps1
scripts/local.py
scripts/local.sh
scripts/run.ps1
scripts/run.sh
scripts/test.ps1
scripts/test.sh
tests/dashboard.spec.mts
tests/test_api.py
```

</details>
