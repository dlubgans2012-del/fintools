# Capital Atlas

Capital Atlas — локальный финансовый терминал для одного пользователя. Первая версия показывает синтетический портфель в USD и сохраняет настройки интерфейса на компьютере. На дашборде доступны восемь KPI, динамика капитала, структура активов и валют, денежные потоки, пассивный доход, финансовые цели и примеры факторов риска.

## Windows 10/11

1. Установите [Python 3.12](https://www.python.org/downloads/) и [Node.js 24 LTS](https://nodejs.org/). Откройте PowerShell в корне проекта.
2. Установите зависимости и соберите интерфейс.

   ```powershell
   powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\install.ps1
   ```
3. Запустите приложение и откройте [http://127.0.0.1:4173](http://127.0.0.1:4173) в браузере.

   ```powershell
   powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\run.ps1
   ```

Для остановки нажмите **Ctrl+C** в окне запуска. Первый запуск создаст `%LOCALAPPDATA%\CapitalAtlas\settings.sqlite3`. Работайте в каталоге, доступном вашей учётной записи. Установка приложения использует локальную `.venv`. Нужны Python 3.12 и Node.js с `npm.cmd` в PATH. Для запуска на другом локальном порту добавьте `-Port 4175` к команде запуска.

## Linux

Требуются Python 3.12 с `venv` и Node.js 24 LTS. Используйте уже активированное подготовленное окружение `fintools`, если оно доступно.

```bash
bash scripts/install.sh
bash scripts/run.sh
```

Откройте [http://127.0.0.1:4173](http://127.0.0.1:4173). Настройки хранятся в `$XDG_DATA_HOME/capital-atlas` или `~/.local/share/capital-atlas`. Чтобы выбрать свою папку, скопируйте `.env.example` в `.env` и задайте абсолютный `CAPITAL_ATLAS_DATA_DIR` за пределами репозитория. На Linux используйте приватный каталог с режимом `0700`.

## Проверки

Скрипт проверок запускает TypeScript, сборку, тесты Python и сценарии Chromium. Установите зависимости для тестов один раз.

**Windows**

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\install.ps1 -WithTests
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\test.ps1
```

**Linux**

```bash
bash scripts/install.sh --with-tests
bash scripts/test.sh
```

Для системного Chromium задайте `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH` перед установкой и тестированием. Если Chromium скачан Playwright и ему не хватает системных библиотек, установите их командой `npm --prefix frontend exec -- playwright install-deps chromium` на поддерживаемом дистрибутиве. Playwright использует временную SQLite и записывает скриншоты в `artifacts/screenshots/`.

## Разработка

| Путь | Что здесь находится |
| --- | --- |
| `frontend/` | React + TypeScript, маршруты, настройки и аналитический интерфейс |
| `backend/` | FastAPI, Pydantic, расчёты, SQLAlchemy и миграции Alembic |
| `backend/tests/` | Проверки расчётов и SQLite |
| `demo/` | Версионируемый синтетический набор |
| `tests/` | Интеграционные проверки API и сценарии Playwright |
| `scripts/` | Установка, запуск и тестирование в PowerShell и Bash |
| `docs/` | Архитектура и отчёт по первой версии |
| `.github/workflows/` | Проверки на Linux и Windows |

[Архитектура](docs/architecture.md) · [Отчёт по первой версии](docs/foundation-report.md)


## Данные и публикация

Демонстрационный портфель хранится в `demo/portfolio.json`. Реальные выгрузки, журналы, резервные копии, выписки и настройки размещайте в личном каталоге данных за пределами репозитория. Перед публикацией запустите `python scripts/check_repository.py`. Проверка читает индекс Git, находит запрещённые пути и типовые сигнатуры базы, архивов и секретов. GitHub Actions выполняет её для каждого PR. Для новых синтетических JSON-фикстур добавляйте точечное исключение в `.gitignore` и проверяйте содержимое индекса. Произвольный текст может содержать конфиденциальные данные, поэтому сверяйте изменённые файлы перед коммитом.
