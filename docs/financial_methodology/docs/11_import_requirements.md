# 11. Импорт Excel и CSV

Версия CA-FM-1.1 · 30.11.2026 · целевая спецификация, не реализованный импорт. Все примеры синтетические. Автоматическое подключение банков не предполагается.

## 1. Назначение и принцип

Импорт преобразует строки файла в те же `financial_events`, которые создаёт ручная форма. Собственного второго расчётного механизма у импорта нет. Суммы проходят общий денежный валидатор; операции — общий posting service; курсы и оценки попадают в наблюдения, а не в журнал доходов. Исходный файл никогда не исполняется как программа.

Пользовательский процесс: выбрать файл → выбрать лист и диапазон → сопоставить столбцы → подтвердить форматы → проверить предпросмотр и контрольные суммы → разрешить проведение выбранных строк → получить протокол. До последнего шага баланс не меняется. Неоднозначные строки можно исправить в staging или пропустить с причиной; ошибка не превращается в ноль.

Обязательные входные форматы MVP: `.csv` и `.xlsx`. `.xls`, `.xlsb`, `.xlsm`, ODS, защищённые паролем книги и ZIP-архивы выписок не поддерживаются без отдельного адаптера. Пользователю объясняется, какой нейтральный формат требуется; приложение не запускает Excel COM, макросы или автоматическую переконвертацию неизвестных файлов.

## 2. Контракт загрузки и сопоставления

| Этап | Действие | Сохраняемый результат | Условие перехода |
|---|---|---|---|
| Приём | Проверка размера, расширения, сигнатуры, имени, прав | `import_batches` со SHA-256 и статусом staged | Содержимое соответствует поддерживаемому формату |
| Чтение | Потоковый разбор ограниченного объёма | `import_rows.raw_payload`, координаты лист/строка | Нет структурного повреждения, лимиты не превышены |
| Настройка | Mapping столбцов, дата, локаль, валюты, источник, account scope | Неизменяемая `import_profile_versions` | Все обязательные поля имеют источник/явное значение по умолчанию |
| Нормализация | Числа, даты, единицы, external IDs | `normalized_payload`, ошибки и предупреждения | Нет неподтверждённой неоднозначности |
| Связывание | Поиск счетов/инструментов, переводов и дубликатов | Кандидаты `matched`, пользовательское решение | Ни один ключ не сопоставлен произвольно |
| Предпросмотр | Число новых/пропущенных/ошибочных событий; влияния на остатки | Preview hash, выбранный набор строк | Пользователь видит именно тот набор, который будет проведён |
| Проведение | Один атомарный batch через posting service | Events, journal, lots, links, audit, committed | Актуальны версии профиля, счетов и preview; все инварианты выполнены |
| Отчёт | Сверка по счетам/валютам, пропуски и замечания | Сохранённый протокол, доступный повторно | Accepted+skipped+errors согласуются с исходным набором |

Mapping поддерживает переименование, константу валюты/счёта на весь файл, выбор одной из двух колонок debit/credit, справочник кодов операций и категорий. Вычисляемые преобразования ограничены декларативными операциями: trim, выбранный знак, точное умножение на заданный коэффициент, parse date/decimal. `eval`, Python/SQL/JavaScript-выражения и вызовы сети запрещены.

Любое автоматическое предположение показывается в предпросмотре: например, «Дата — ДД.ММ.ГГГГ», «Все суммы — UZS», «Отрицательные суммы — списания». Сохранённый профиль применяется только к совпадающей схеме; неизвестные заголовки или изменённый набор колонок требуют пересмотра mapping, а не угадывания.

## 3. Даты, числа и кодировки

### Даты

* Канонический формат — `YYYY-MM-DD`; datetime — ISO 8601 с timezone offset. Время без timezone требует явно заданной timezone источника. Date-only запись не получает выдуманного времени.
* Поддержать явные шаблоны `DD.MM.YYYY`, `DD/MM/YYYY`, `MM/DD/YYYY`; `01/02/2025` до выбора профиля — ambiguous_date. Год из двух цифр по умолчанию отклоняется.
* Различать economic/trade date и settlement date. Если известна только дата расчёта, статус `trade_date_unknown`; не создавать ложную точную историю владения.
* Пустая дата — ошибка обязательного поля. Невозможные даты, например 31.04.2025, отвергаются. 29.02.2024 принимается; 29.02.2025 — нет.
* В XLSX читать систему дат workbook: 1900 либо 1904. Между системами разница 1 462 дня; нельзя жестко считать любой serial датой Windows. Это подтверждено Microsoft [D30](https://support.microsoft.com/en-us/excel/change-the-date-system-format-or-two-digit-year-interpretation). В системе 1900 serial 60, соответствующий фиктивному 29.02.1900, отклоняется, а не исправляется молча. Дробную часть serial принимать как время только при явно выбранном datetime.
* У numeric cell без date format и без назначения колонки «Excel serial date» значение `45200` не трактуется автоматически как дата. Предпросмотр показывает исходное и интерпретированное значение рядом.

### Числа и точность

| Вход | Настройка профиля | Результат |
|---|---|---|
| `1 234,56` | Decimal comma, grouping space | Decimal `1234.56` |
| `1 234,56` с NBSP | Decimal comma, grouping NBSP разрешён | Decimal `1234.56` |
| `1,234.56` | Decimal point, grouping comma | Decimal `1234.56` |
| `1,234` | Локаль не выбрана | Ошибка неоднозначности; это может быть 1234 либо 1.234 |
| `(125.00)` | Accounting negative разрешён | Decimal `-125` |
| `5%` | Колонка rate, percent notation | Decimal `0.05` |
| `0.05` | Колонка rate, fraction notation | Decimal `0.05` |
| `5` | Rate notation не выбрана | Ошибка: нельзя угадать 5% или 500% |
| `-0.00` | Любой денежный профиль | Каноническое `0`, при нулевой операции предупреждение |
| `NaN`, `Infinity`, `1e1000` | Денежный вход | Ошибка, нет замены нулём или переполнения |

Не удалять все знаки пунктуации «для очистки». Проверять расположение разделителей, отрицательный знак и число десятичных знаков. В settlement money значения сверх currency exponent нельзя молча округлить: профиль либо содержит подтверждённое правило расчётного округления, либо строка ошибочна. Для цены, количества и непризнанного начисления допускается большая точность из документа 06.

CSV хранить и читать как строки до точного Decimal. У Excel числовая ячейка могла быть уже округлена самим Excel; приложение не восстанавливает утраченные цифры. Для финансовых numeric cells использовать исходный decimal token `<v>` из OOXML и тип ячейки, а не путь `float → Decimal`. Если библиотека отдаёт только float, такой путь не считается точным импортом: адаптер должен извлечь raw numeric token либо предложить текстовые денежные ячейки. Числовые форматы, например «два знака после запятой», не меняют фактическое значение ячейки. ID счёта `00123` сохраняется строкой.

CSV: UTF-8 с/без BOM — основной; Windows-1251 и UTF-16 с BOM — поддерживаемые опции. Автоопределение кодировки — подсказка, которую можно изменить. При decode error запрещён режим `errors=ignore` или подмена непонятных символов. Разделители comma/semicolon/tab; кавычки и вложенные переводы строк обрабатываются CSV-парсером, а не `split(';')`. При использовании `;` десятичная запятая допустима в выбранной локали. Экспортный round-trip тест должен сохранять «ё», кириллицу, кавычки и исходный leading zero.

## 4. Универсальные шаблоны

Стандартные шаблоны используют UTF-8, `;`, точку для decimal, ISO даты, ISO currency codes, стабильные текстовые ключи. Денежные столбцы `amount`, `price`, `principal` ниже — **основные единицы валюты**, не minor units; конверсия в INTEGER выполняется после разбора. Пустое поле означает неизвестно/не применимо и допускается только там, где это указано. Ключи ниже ссылаются на уже созданные или подтверждённые в предпросмотре сущности. Один CSV — одна таблица; Excel может содержать одноимённые листы. Набор листов в одной книге проводится как один согласованный batch.

### 4.1 Счета — `accounts`

Обязательно: `account_key;name;account_type;currency;institution_key`. Institution для наличных может быть пустым. Дополнительно: `country;cash_scope;liquidity_days;ownership_fraction`. `account_type` из allowlist: cash/bank/deposit/broker_cash/loan_principal/receivable/payable; конкретный ledger class задаёт шаблон, а не произвольный код пользователя.

```csv
account_key;name;account_type;currency;institution_key;country;cash_scope;liquidity_days;ownership_fraction
bank_demo_usd;Демонстрационный банк USD;bank;USD;bank_demo;US;household;0;1
wallet_demo_vnd;Наличные VND;cash;VND;;VN;household;0;1
```

Результат: accounts/account_versions; денежного события нет. Создание счёта не создаёт остаток. Country банка и валюта счёта — разные признаки. cash_scope в CSV — имя денежного пула: непустое значение создаёт account_versions.cash_scope=true и scope_memberships; пустое — false. Строка household не записывается в BOOL-колонку.

Денежный журнал хранит уже принадлежащие владельцу суммы. Этот шаблон принимает ownership_fraction только1 либо пустое значение с default1; дробная доля вызывает unsupported_account_ownership_fraction, а не игнорируется (IMP006). Импорт общей суммы совместного счёта требует отдельной явной нормализации суммы в долю владельца с preview и сохранением raw/профиля. Долю имущества хранит holding_versions; повторно применять её к принадлежащим денежным суммам нельзя.

### 4.2 Начальные остатки — `opening_balances`

Обязательно: `external_id;date;account_key;amount;currency`. Дополнительно: `evidence_ref;known_since`. На дату открытия положительный asset balance и положительный outstanding debt имеют экономический знак; адаптер переводит долг в кредитовую запись.

```csv
external_id;date;account_key;amount;currency;evidence_ref
open_demo_001;2025-01-01;bank_demo_usd;10000.00;USD;synthetic_opening
```

Результат: opening event против equity, не income. Если известен только текущий остаток, нельзя под него придумать историю заработка или покупок.

### 4.3 Денежные операции — `cash_events`

Обязательно: `external_id;date;account_key;event_type;amount;currency`. Дополнительно: `category_key;counterparty;description;settlement_date;gross_net_status;related_event_id`. `amount` signed: плюс поступление, минус списание; event_type должен согласоваться со знаком. При отдельной debit/credit колонке профиль строит один signed amount и запрещает обе ненулевые одновременно.

```csv
external_id;date;account_key;event_type;amount;currency;category_key;description;gross_net_status
cash_demo_001;2025-01-31;bank_demo_usd;salary;3000.00;USD;salary;Синтетическая зарплата;net_only
cash_demo_002;2025-02-01;bank_demo_usd;expense;-120.50;USD;groceries;Синтетические продукты;not_applicable
```

Результат: journal event; покупка ценных бумаг, principal payment и exchange не разрешаются как обычный expense без явного предупреждения. Refund связан с исходной категорией и, если известна, исходной операцией.

### 4.4 Переводы и FX — `transfers`

Обязательно: `external_id;date;from_account;to_account;from_amount;from_currency;to_amount;to_currency`. Суммы положительные. Дополнительно: `settlement_date;fee_amount;fee_currency;fee_account;fee_included_in_from;reference_rate_id;transfer_group_id`.

```csv
external_id;date;from_account;to_account;from_amount;from_currency;to_amount;to_currency;fee_amount;fee_currency;fee_account;fee_included_in_from
fx_demo_001;2025-02-03;bank_demo_usd;wallet_demo_vnd;100.00;USD;2500000;VND;0;USD;bank_demo_usd;false
```

Результат: единое событие с сбалансированными по каждой валюте technical FX lines. Если `fee_included_in_from=true`, from_amount уже включает fee, и адаптер выделяет её без второго списания. Неизвестная вторая сторона — pending transfer, а не расход. Фактический exchange rate вычисляется из сумм и не заменяется справочным.

### 4.5 Инструменты — `instruments`

Обязательно: `instrument_key;asset_class;name;quote_currency;quantity_unit`. Дополнительно: `isin;ticker;exchange;issuer_key;country;nominal;coupon_rate;maturity_date;price_convention`. Тикер не уникален глобально; ISIN может отсутствовать у crypto/private asset.

```csv
instrument_key;asset_class;name;quote_currency;quantity_unit;ticker;exchange;nominal;price_convention
stock_demo_a;stock;Синтетическая акция A;USD;share;DEMOA;DEMO;;per_unit
bond_demo_a;bond;Синтетическая облигация A;USD;bond;DEMOB;DEMO;1000;percent_of_par_clean
```

Результат: instruments/versions. Наименование DEMOA не используется для реального онлайн-поиска котировок.

### 4.6 Сделки — `trades`

Обязательно: `external_id;trade_date;settlement_date;broker_account;instrument_key;side;quantity;price;price_currency;fee_amount;fee_currency`. Дополнительно: `tax_amount;accrued_interest;lot_selection;trade_currency;trade_amount`. Quantity всегда положительное, направление определяет buy/sell; price_convention наследуется из выбранной версии инструмента.

```csv
external_id;trade_date;settlement_date;broker_account;instrument_key;side;quantity;price;price_currency;fee_amount;fee_currency;accrued_interest
trade_demo_001;2025-02-04;2025-02-05;broker_demo_usd;stock_demo_a;buy;10;100.00;USD;5.00;USD;0
```

Результат: event, inventory movement, lot, settlement. Покупная комиссия включается в basis; sell fee уменьшает proceeds. Для clean bond отдельно задать НКД; для dirty quote нельзя прибавлять НКД второй раз. Контроль trade_amount проверяет количество×цену с учётом номинала и расходов. Продажа количества сверх доступного long balance отклоняется, пока short не поддержан явно.

### 4.7 Выплаты инвестиций — `investment_income`

Обязательно: `external_id;recognition_date;payment_date;account_key;income_type;gross_amount;currency`. Дополнительно: `instrument_key;withheld_tax;fee_amount;accrual_event_id;net_amount;reinvest_trade_id`. Пустая payment_date означает начисление без выплаты.

```csv
external_id;recognition_date;payment_date;account_key;income_type;gross_amount;currency;instrument_key;withheld_tax;fee_amount;net_amount
div_demo_001;2025-03-01;2025-03-05;broker_demo_usd;dividend;50.00;USD;stock_demo_a;5.00;0;45.00
```

Результат: receivable/income и settlement либо прямое поступление. `net = gross − withholding − fee` для этого шаблона. Реинвестирование — связанная покупка, не исчезновение дохода. Погашение уже признанного receivable не создаёт второй income.

### 4.8 Депозиты — `deposit_contracts` и `deposit_events`

Контракт: `deposit_key;account_key;currency;start_date;end_date;rate_type;annual_rate;rate_notation;day_count;payment_frequency;capitalization;rounding_mode`. Дополнительно: `early_close_rule;topup_allowed;withdrawal_allowed;auto_rollover;tax_rule_key`. Изменение ставки — новая effective-dated версия, а не замена старого договора.

```csv
deposit_key;account_key;currency;start_date;end_date;rate_type;annual_rate;rate_notation;day_count;payment_frequency;capitalization;rounding_mode
dep_demo_001;dep_account_demo;USD;2025-01-01;2026-01-01;fixed;0.12;fraction;ACT_365F;monthly;true;HALF_EVEN
```

События: `external_id;deposit_key;date;event_type;amount;currency;related_accrual_id;cash_account`. Event type: funding/topup/withdrawal/interest_accrual/interest_payment/capitalization/close. Не импортировать прогнозный график как фактические события.

```csv
external_id;deposit_key;date;event_type;amount;currency;related_accrual_id;cash_account
dep_acc_demo_001;dep_demo_001;2025-01-31;interest_accrual;101.92;USD;;
dep_cap_demo_001;dep_demo_001;2025-01-31;capitalization;101.92;USD;dep_acc_demo_001;
```

Здесь 101.92 — синтетическое фактическое начисление, а не доказательство расчёта 31 дня по контракту. Наличие контракта само по себе не создаёт principal. Capitalization ссылается на начисление, не признаёт повторный доход.

### 4.9 Кредиты — `loan_contracts` и `loan_payments`

Контракт: `loan_key;principal_account;currency;start_date;maturity_date;original_principal;rate_type;annual_rate;rate_notation;day_count;payment_type`. Дополнительно: `origination_fee;rate_schedule_key;prepayment_rule;collateral_key`. Контракт описывает условия; выдача кредита импортируется отдельным событием.

```csv
loan_key;principal_account;currency;start_date;maturity_date;original_principal;rate_type;annual_rate;rate_notation;day_count;payment_type
loan_demo_001;loan_principal_demo;USD;2025-01-01;2026-01-01;10000.00;fixed;0.12;nominal_annual;ACT_365F;annuity
```

Платёж: `external_id;loan_key;date;cash_account;principal_amount;interest_amount;fee_amount;tax_amount;currency;total_payment`. Состав должен сходиться с total_payment; неподтверждённое автоматическое разбиение по предполагаемому графику запрещено.

```csv
external_id;loan_key;date;cash_account;principal_amount;interest_amount;fee_amount;tax_amount;currency;total_payment
loan_pay_demo_001;loan_demo_001;2025-02-01;bank_demo_usd;900.00;100.00;0;0;USD;1000.00
```

Principal уменьшает долг, interest/fees — расходы либо погашение ранее начисленного payable. График «как должно быть» хранится отдельно от фактической выписки.

### 4.10 Рыночные и ручные оценки — `valuations`

Обязательно: `external_id;object_key;valuation_date;value;currency;valuation_kind;source_key`. Дополнительно: `quantity;price_convention;published_at;comment;ownership_fraction`. Kind: unit_price/total_appraisal; их смешение недопустимо.

```csv
external_id;object_key;valuation_date;value;currency;valuation_kind;source_key
val_demo_001;stock_demo_a;2025-03-31;110.00;USD;unit_price;manual_synthetic
val_demo_002;property_demo;2025-03-31;150000.00;USD;total_appraisal;manual_synthetic
```

Цена бумаги умножается на quantity; полная оценка недвижимости — нет. Для полного объекта доля из выбранной holding_versions применяется один раз; для owned_units доля1. ownership_fraction в строке оценки проверяется на равенство выбранной версии, не становится вторым множителем. Несовпадение блокирует строку; изменение доли требует отдельной подтверждённой версии владения. Новое наблюдение не изменяет прошлые quotes и не создаёт денежный доход.

### 4.11 Курсы — `fx_rates`

Обязательно: `external_id;rate_date;base_currency;quote_currency;rate;nominal;source_key`. Дополнительно: `published_at;rate_kind;bid;ask`. Semantics: `nominal` единиц base стоят `rate` единиц quote. Нормализованный курс = rate/nominal; хранить raw значения.

```csv
external_id;rate_date;base_currency;quote_currency;rate;nominal;source_key;rate_kind
fx_rate_demo_001;2025-03-31;VND;USD;0.0004;10;manual_synthetic;reference
```

Результат 1 VND = 0.00004 USD. Rate/nominal должны быть положительными; source/date обязательны. Синтетический курс никогда не используется в реальной книге без явного ручного решения.

### 4.12 Недвижимость и прочие активы — `nontraded_assets`

Обязательные колонки: `asset_key;asset_class;name;currency;tracking_start_date;basis_status;acquisition_date;acquisition_cost;ownership_fraction`. tracking_start_date — подтверждённое начало учёта. basis_status=known требует acquisition_date и acquisition_cost≥0; unknown допускает пустые дату/цену покупки: они становятся NULL, не0. partial хранит только подтверждённые компоненты; совокупная basis остаётся NULL до восстановления. Дата начала учёта не подставляется как дата покупки. Дополнительно: `country;liquidity_days;collateral_loan_key;income_category;valuation_policy`. Покупка и расходы импорта создаются отдельными подтверждёнными events либо связываются с существующими.

```csv
asset_key;asset_class;name;currency;tracking_start_date;basis_status;acquisition_date;acquisition_cost;ownership_fraction;country;liquidity_days
property_demo;property;Синтетическая квартира;USD;2025-01-01;known;2025-01-01;120000.00;0.5;US;180
property_unknown;property;Объект без истории;USD;2025-01-01;unknown;;;0.5;US;180
```

Здесь acquisition_cost — стоимость всего объекта; доля владельца 50% применяется ровно один раз согласно полю `amount_scope=whole_object` в профиле. Если вход уже содержит стоимость доли, профиль должен явно указать `owned_share`, чтобы избежать повторного уменьшения. Доля создаёт holding_versions, tracking_start_date — holdings.opened_on. Неизвестная basis допускает отдельную подтверждённую текущую оценку, но прибыль с покупки недоступна. Метаданные не создают выдуманную покупку или доход; opening balance вводится отдельно. Проверки IMP005 и HIST003.

### 4.13 Корпоративные действия — `corporate_actions`

Минимальный безопасный набор MVP расширения: split/reverse_split и transfer_in_kind. Для split: `external_id;date;instrument_key;event_type;ratio_new;ratio_old`. Пример `split_demo_001;2025-06-01;stock_demo_a;split;2;1`: quantity удваивается, общий basis сохраняется. Для transfer_in_kind нужны source/destination holdings и точная lot linkage. Merger/spinoff/return_of_capital не угадывать из текста описания: отдельные типизированные шаблоны после реализации правил.

## 5. Валидация и ошибки

Ошибки делятся на `blocking` и `warning`. Blocking: неизвестная валюта, неоднозначная дата, несовпадение total, невозможная quantity, отрицательный long balance, источник ID с изменённой суммой, отсутствующая обязательная связь, округление без политики. Warning: устаревшая оценка, неизвестная категория, возможный дубликат без стабильного ID, расхождение с контрольным остатком. Warning становится blocking, если без решения пользователя нельзя сохранить финансовую корректность.

Каждая ошибка содержит `row_no`, `sheet_name`, `column_key`, `error_code`, понятное русское описание, исходное значение и способ исправления. Диагностический лог сервера хранит код и координату, но не сумму/банковское описание. Пользовательский протокол с данными остаётся в защищённой локальной области.

Неизвестную категорию можно принять как `uncategorized`; неизвестный собственный счёт нельзя автоматически создать по похожему названию. Предлагаемые rules классификации имеют приоритет и версию; `description contains` — подсказка, не доказательство типа операции. ИИ-категоризация, если появится, остаётся предложением. Правило «перевод» должно знать обе стороны, а не только слово в описании.

## 6. Дубликаты и повторный импорт

| Ситуация | Действие |
|---|---|
| Один стабильный `external_id` в том же source/account scope, payload совпадает | Match существующего события; второе posting запрещено |
| Тот же external_id, сумма/валюта/дата изменены | Conflict; показать различия; возможна корректировка через reversal/replacement |
| Тот же файл, mapping, parser и выбранные строки, прежний batch committed | Идемпотентный возврат прежнего результата |
| Файл тот же, mapping исправлен | Новая staging version; все строки сравниваются с прежними событиями, а не проводятся повторно |
| Нет external_id, совпали дата, сумма и описание | Только кандидат; одинаковые покупки в один день могут быть реальными двумя операциями |
| Разные строки одного файла полностью одинаковы | Не удалять автоматически; row identity сохраняется; пользователь подтверждает две операции или дубликат |
| Одна сторона перевода уже есть, другая пришла новой выпиской | Связать с прежним событием/transfer group; не признать второе movement капитала |
| Batch был отменён и файл импортирован снова | Явный режим reapply с новым event lineage; запрет молчаливого оживления старого события |
| В новом файле более подробное описание прежней операции | Изменение metadata version, если денежные факты совпадают; не новое событие |

`row_fingerprint` включает нормализованные source, account, external ID при наличии, economic/settlement dates, currency, signed amount, type и устойчивые компоненты сделки. Он ускоряет поиск, но не является универсальным unique key. Исходное описание можно использовать как вторичный признак; изменение регистра или пробелов не должно отменять стабильный банковский ID. Account scope и source обязательны, потому что банки могут повторять ID между счетами.

При повторном HTTP POST ключ идемпотентности связывается с book_id и hash всего принятого payload; тот же ключ с другим payload возвращает conflict. Два параллельных импорта одной выписки проходят уникальные проверки в write-транзакции.

## 7. Отмена, сверка и история

До commit staging можно отменить без financial events. После commit кнопка «Отменить импорт» создаёт обратную группу событий и сохраняет original events, raw rows и audit links. Отмена должна быть атомарной: либо полностью согласованная группа, либо ни одной обратной проводки.

Перед отменой строится граф зависимостей: продажа купленного лота, выплата начисленных процентов, loan settlement, другой импорт, прикреплённые transfer matches. Если зависимые операции останутся некорректными, нельзя просто удалить покупку. Пользователю показываются зависимости и вариант согласованного сторно; без выбранного допустимого плана отмена блокируется. Повторная отмена возвращает уже выполненный результат.

После проведения: для каждой пары account/currency `closing = opening + movements`; для инструмента `closing_qty = opening_qty + movements`; количества по лотам сходятся с holdings; сумма debit/credit равна нулю по каждой валюте. Общую сумму USD+UZS не выводить как финансовый total. Суммы известных и пропущенных строк показываются отдельно по валютам. Отсутствие FX не запрещает сохранить корректную исходную валютную операцию, но делает отчёт в USD partial.

История содержит filename без абсолютного пользовательского пути, hash, время, parser/profile versions, счёт/источник, количество строк, решения о дубликатах, созданные event IDs и результат undo. Исходный файл хранится только по выбранной политике; нормализованные записи, provenance и хеши обеспечивают аудит. Удаление raw-файла не должно ломать финансовые события.

## 8. Защита при работе с файлами

XLSX — контейнер ZIP/XML, поэтому ограничить не только размер файла, но и суммарный распакованный объём, число элементов, глубину/размер XML, число строк/ячеек и время обработки. Пример начальных технических лимитов: 25 MiB на вход, 200 MiB распакованного содержимого, 100 000 строк, 100 колонок, 20 листов; это настраиваемый budget ресурсов, не финансовый норматив. Не извлекать архивные пути на диск без проверки traversal; хранить под случайным внутренним именем вне webroot. Эти классы рисков описывает OWASP [D31](https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html).

Для openpyxl: `read_only=True`, `keep_vba=False`, `keep_links=False`; сначала читать формулы как формулы, а не доверять кешированному значению. `data_only` возвращает сохранённое последнее значение, не подтверждает его актуальность [D32](https://openpyxl.readthedocs.io/en/stable/api/openpyxl.reader.excel.html). Данные в mapped финансовых полях должны быть literal. Если там формула — ошибка с просьбой преобразовать в значения в исходной книге; приложение формулу не вычисляет. Внешние workbook links, DDE, embedded content и макросы не активируются.

CSV-текст `=...`, `+...`, `@...` в description — обычные строки при импорте; они не исполняются. При последующем экспорте в Excel такие строки могут стать формулами. OWASP указывает, что универсальное CSV-экранирование для всех табличных программ отсутствует [D33](https://community.owasp.org/attacks/CSV_Injection). Поэтому безопасный human-view экспорт по умолчанию — XLSX с явным string cell type и без formulas. Machine CSV сохраняет данные буквально с предупреждением «для машинного импорта»; отдельный Excel-safe CSV режим меняет опасные текстовые значения и документирует изменение. Денежное `-125.00` остаётся валидным типизированным числом, а не ошибочно блокируется как вредоносная строка.

## 9. Критерии готовности и обязательные тесты

| ID | Сценарий | Ожидаемый результат |
|---|---|---|
| IMP01 | UTF-8/CP1251, «Платёж, магазин; №1» | Кириллица и разделители сохранены; сумма точна |
| IMP02 | `1,234` без locale | Blocking ambiguous_number |
| IMP03 | 1900/1904 serial одной даты | Одинаковая ISO дата; serial 60 в 1900 rejected |
| IMP04 | `01/02/2025` без date format | Нет автоматического posting |
| IMP05 | Повторный batch с теми же source IDs | Остатки и число events не меняются |
| IMP06 | Два реальных платежа одинаковой суммы и даты, разные IDs | Созданы оба события |
| IMP07 | Один ID с другой суммой | Conflict, прежнее событие не переписано |
| IMP08 | Получение кредита и principal payment | Не попали в earned income/consumption expense |
| IMP09 | Accrual и capitalization одного процента | Доход признан один раз |
| IMP10 | Fee уже внутри from_amount | Fee не списана повторно |
| IMP11 | Отказ БД на середине posting | Ни одного частичного события и движения лота |
| IMP12 | Отмена покупки после последующей продажи | Блокировка с dependencies, нет отрицательной позиции |
| IMP13 | Formula cell в amount, внешняя ссылка | Формула не выполняется, строка отклонена |
| IMP14 | ZIP bomb/огромный XML | Controlled rejection, финансовая БД не изменена |
| IMP15 | VND quote rate на 10 единиц | Нормализация rate/10, не rate |
| IMP16 | Выбранная часть строк при частичных ошибках | Проведены только явно принятые; отчёт сохраняет пропуски |
| IMP17 | Отсутствующий FX для принятой UZS операции | Исходная операция сохранена; USD total null/partial |
| IMP18 | XLSX raw decimal больше точности float | Decimal token импортирован без binary float, либо точный импорт отвергнут |
| IMP19 | CSV description `=HYPERLINK(...)` и export | Literal строка; human XLSX не содержит executable formula |
| IMP20 | Double click «Провести» / два запроса одновременно | Одна проведённая группа по idempotency key |

Источники D30–D33 проверены 30.11.2026. Все шаблоны, лимиты ресурсов, схемы статусов и правила приёмки — проектные решения Capital Atlas; банковские форматы требуют отдельных адаптеров и синтетических fixtures.
