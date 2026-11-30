# 07. ER-диаграммы

Версия 1.0, 30.11.2026. Диаграммы показывают ключевые связи целевой модели из `06_data_model.md`. Они разбиты по предметным областям, чтобы оставаться читаемыми. Полный список полей, дополнительных FK, ограничений и индексов находится в документе 06; отсутствие связи на схеме не отменяет соответствующий FK. `||` — ровно один, `o|` — ноль или один, `o{` — ноль или много, `|{` — один или много.

## Журнал

```mermaid
erDiagram
    direction TB
    books ||--o{ accounts : contains
    books ||--o{ financial_events : records
    financial_events ||--|{ journal_lines : posts
    accounts ||--o{ journal_lines : receives
    currencies ||--o{ accounts : denominates
```

У проведённого события не менее двух ненулевых проводок. В каждой валюте сумма знаковых сумм равна нулю. `books` — отдельная книга; demo и реальные данные дополнительно разведены физически. Income/expense — классы счетов, а не независимые денежные факты.

## Версии и классификация

```mermaid
erDiagram
    direction TB
    accounts ||--o{ account_versions : versions
    institutions o|--o{ account_versions : services
    categories ||--o{ category_versions : versions
    categories o|--o{ account_versions : classifies
    category_versions o|--o{ journal_lines : classifies
```

Счёт и категория имеют стабильный ID; название и аналитические свойства меняются новыми версиями. Отчёт фиксирует версию, известную на `known_at`. Неизвестный банк или категория не заменяются выдуманным значением.

## Инструменты и лоты

```mermaid
erDiagram
    direction TB
    instruments ||--o{ holdings : held
    holdings ||--o{ cost_lots : owns
    financial_events ||--o{ cost_lots : acquires
    cost_lots ||--o{ lot_movements : changes
    financial_events ||--o{ lot_movements : causes
```

Количество и себестоимость восстанавливаются из приобретений и движений. `holdings` также ссылается на custody account и cost account. Цена не хранится в `holdings.current_value`; она выбирается из наблюдений. Split меняет количество и сохраняет совокупную себестоимость, если нет отдельного денежного события.

## Договоры и начисления

```mermaid
erDiagram
    direction TB
    contracts ||--o{ contract_versions : versions
    contracts ||--o{ rate_observations : fixes
    contracts ||--o{ accrual_observations : accrues
    financial_events o|--o{ accrual_observations : recognizes
    contracts ||--o{ contract_cashflow_schedule : projects
```

Прогнозный график не проводит деньги. Признанное начисление связано с событием. Выплата и капитализация погашают receivable/payable через journal и `settlement_allocations`; второй доход не возникает.

## Наблюдения и оценки

```mermaid
erDiagram
    direction TB
    data_sources ||--o{ fx_observations : supplies
    data_sources ||--o{ price_observations : supplies
    calculation_runs ||--o{ valuation_lines : produces
    price_observations o|--o{ valuation_lines : prices
    fx_observations }o--o{ valuation_lines : manifests
```

Связь FX ↔ valuation lines — логическая many-to-many: путь прямого/обратного/кросс-курса хранит ID в `fx_path` и `calculation_inputs`. Это не несуществующий прямой FK. Если потребуется реляционная проверка каждого ребра, заменить JSON-путь дочерней таблицей `valuation_fx_legs`; не хранить оба варианта независимо. Цена имущества вместо биржевой цены берётся из `asset_appraisals`.

## Воспроизводимость и показатели

```mermaid
erDiagram
    direction TB
    settings_versions ||--o{ calculation_runs : configures
    calculation_runs ||--|{ calculation_inputs : freezes
    calculation_runs ||--o{ metric_results : calculates
    calculation_runs ||--o{ valuation_lines : values
    calculation_runs o|--o{ simulation_runs : seeds
```

`calculation_inputs` закрепляет конкретные immutable записи и версии, а не только хеш. Метрики и оценки можно удалить как кэш и восстановить; оригинальные наблюдения и события нельзя терять при обновлении текущего значения.

## Импорт

```mermaid
erDiagram
    direction TB
    import_profile_versions ||--o{ import_batches : maps
    import_batches ||--o{ import_rows : stages
    import_rows ||--o{ import_event_links : links
    financial_events ||--o{ import_event_links : originates
    financial_events o|--o| financial_events : reverses
```

Одна строка может связываться с несколькими событиями, а несколько банковских строк — с одним matched переводом. Поэтому не требовать one-to-one row/event. Полная отмена события имеет единственное `reversal_of_id`; исходное событие остаётся в истории. Отмена импорта проверяет зависимости проданных лотов и закрытых начислений.

## Цели и сценарии

```mermaid
erDiagram
    direction TB
    goals ||--o{ goal_versions : versions
    goal_versions ||--o{ goal_allocations : allocates
    assumption_sets ||--o{ simulation_runs : configures
    simulation_runs ||--o{ simulation_points : projects
    calculation_runs o|--o{ simulation_runs : starts
```

`goal_allocations` ссылается ровно на один account либо holding. Одна и та же денежная подушка не может автоматически финансировать несколько целей полностью. Допущения, текущая оценка и прогнозные точки — разные слои; прогноз не становится фактическим активом.

## ИИ и разрешения

```mermaid
erDiagram
    direction TB
    books ||--o{ external_transfer_consents : approves
    books ||--o{ calculation_runs : calculates
    calculation_runs ||--o{ ai_analysis_records : explains
    external_transfer_consents o|--o{ ai_analysis_records : permits
    books ||--o{ audit_log : audits
```

Для локального анализа consent не нужен. Для внешнего требуются явное разрешение на конкретный payload, проверка срока/отзыва и журнал передачи. AI analysis не имеет связи, позволяющей создавать проводки или переводить деньги. Доступ к journal — только через проверенный read-only аналитический API.

## История доли владения

```mermaid
erDiagram
    direction TB
    holdings ||--o{ holding_versions : versions
    calculation_runs ||--o{ valuation_lines : values
    holding_versions ||--o{ calculation_inputs : selected
    calculation_runs ||--o{ calculation_inputs : freezes
```

Связь holding_versions→calculation_inputs логическая через input_kind/entity_id/version_id с проверкой ссылки приложением. Валютная/рыночная оценка использует долю, действовавшую на дату, а не текущую.
