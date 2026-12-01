# 05. Модель активов и обязательств

CA-FM-1.1 · проверено 30.11.2026 · проект расширения существующего Capital Atlas. Все примеры синтетические; ставки налогов и договоров — входные параметры примера, а не действующие правила какой-либо страны.

## 1. Универсальная модель

Разделять **инструмент**, **место хранения**, **позицию**, **договор**, **событие** и **оценку**. Акция одного эмитента — один инструмент; позиции у двух брокеров — две позиции. Банк — контрагент, валютный счёт — отдельный account. Депозит — договор с банком, а не просто актив с полем «текущая сумма». Квартира и обеспеченная ею ипотека — отдельные сущности. Это позволяет добавить новый инструмент без замены ядра.

`instruments` хранит стабильную идентичность, `instrument_versions` — датированную спецификацию. `holdings` связывает инструмент со счётом и собственником; `contracts`/`contract_versions` — сроки и правила. Денежный журнал хранит факты, quantity/lot-регистр — количество и себестоимость, price/appraisal-регистр — оценки. Физические таблицы и ограничения описаны в `06_data_model.md`.

Все инструменты имеют: id; тип и подтип; название; валюту котировки/оценки; правило количества и точности; источник идентификации; даты начала/окончания существования; признаки архивирования; источник и время знания каждой версии. Для владения обязательны счёт, доля и дата начала. **Единственный расчётный источник доли — `holding_versions.ownership_share`, выбранная по as_of/known_at**. Если старый payload содержит ownership_fraction, его нельзя применять вторым множителем; требуется равенство с authoritative share или миграция. Денежные суммы журнала уже принадлежат владельцу и не умножаются на долю повторно; общие суммы совместного счёта требуют явной нормализации при импорте (документ11). Для биржевых бумаг owned quantity уже означает количество владельца, share равна1. Для квартиры assessment может относиться к 100% объекта, тогда применяется доля один раз.

Необязательные общие поля: эмитент/банк/кастодиан; страна юридического лица; страны экономического риска; отрасль; теги; цель; режим налогообложения; идентификатор договора; ссылки на локальные подтверждающие документы. IBAN, паспорт, адрес и брокерские ключи не нужны для финансового расчёта и не обязательны.

Оценка всегда содержит сумму или price×quantity, валюту, дату, метод, источник, доступность и неопределённость. `cost`, `market`, `liquidation` — разные bases. В основном Net Worth market/appraisal **заменяет** балансовую себестоимость позиции. Liquidation value учитывает отдельно заданные издержки продажи, haircut и ограничения; нельзя одновременно вычесть одну комиссию в цене и второй раз в затратах.

SEC рассматривает риск, комиссии и ликвидность как самостоятельные свойства инвестиционного продукта [F30](https://www.investor.gov/introduction-investing/investing-basics/investment-products). Это поддерживает разделение полей; конкретная архитектура ниже — проектное решение Capital Atlas.

## 2. Паспорта 15 классов

В таблицах «история» означает версионирование метаданных, событий и оценок, а не редактирование current_value. Ликвидность — способность получить доступные деньги за конкретный срок с издержками; название класса само по себе её не гарантирует. Обозначения показателей: NW — чистый капитал; CF — денежный поток; MWR — доходность с учётом размера и дат вложений; TWR — доходность с нейтрализацией внешних потоков; FX — валютный эффект.

### A01. Наличные / Cash

| Элемент | Требование |
|---|---|
| Обязательно | Валюта; кошелёк/место; начальное количество минимальных единиц и дата; ownership |
| Дополнительно | Страна нахождения, дата физической сверки, ограничения обмена, отдельный резерв |
| Оценка и валюта | Номинальный остаток в исходной валюте, перевод в базовую по документу 04; повреждённые/необмениваемые деньги — отдельная корректировка подтверждённой recoverable value |
| Доход и расходы | Владение само по себе не создаёт процентов; обменные комиссии, утрата, хранение — отдельные события |
| Учёт | Снятие со своего счёта — перевод; внесение найденного старого остатка — opening adjustment, не зарплата |
| Ликвидность и история | Доступно сразу только в нужной валюте/месте; журнал движения и датированные сверки |
| Метрики | NW, ликвидные деньги, резерв, структура валют, FX; TWR для бытового кошелька обычно неинформативен |

### A02. Банковский счёт / Bank Account

| Элемент | Требование |
|---|---|
| Обязательно | Банк/контрагент, валюта субсчёта, тип, opening date, начальный остаток, статус доступа |
| Дополнительно | Маскированный номер, страна банка, blocked amount, overdraft contract, лимиты/сроки перевода |
| Оценка и валюта | Остаток проведённых средств; pending card authorizations отдельно, не второй расход; банковская валютная корзина разбивается на субсчета |
| Доход и расходы | Фактические проценты/bonus отдельно; обслуживание, комиссии, налог отдельно |
| Учёт | Зачисление кредита не доход; овердрафт создаёт долг, а не отрицательный ликвидный актив; расчётный bank_balance и app_balance сверяются |
| Ликвидность и история | Доступный остаток = проведённый положительный остаток − блокировки; account restrictions и reconciliation dated |
| Метрики | NW, CF, резерв, концентрация по банкам/странам/валютам, просроченные сверки |

### A03. Накопительный счёт / Savings Account

| Элемент | Требование |
|---|---|
| Обязательно | Поля банковского счёта; договор процентов; fixed/variable/tiered; база и календарь начисления; способ выплаты |
| Дополнительно | Промопериод, minimum balance, upper tier, conditions, notice period, изменение ставки |
| Оценка и валюта | Principal плюс отдельно признанный interest receivable, в валюте договора; не прибавлять ожидаемый годовой процент |
| Доход и расходы | Начисленные/выплаченные проценты; обслуживание, налог; проценты с условием не начисляются до подтверждения условий |
| Учёт | Доплата/снятие — principal movements; капитализация закрывает receivable и увеличивает principal без повторного income |
| Ликвидность и история | Проверять фактические ограничения; rate schedule и daily balance сохраняются по датам |
| Метрики | Процентный доход, MWR, effective yield, cash-distributed income, coverage; TWR только при достаточной оценке |

### A04. Срочный депозит / Term Deposit

| Элемент | Требование |
|---|---|
| Обязательно | Банк, principal currency, principal account, открытие/погашение, договорная ставка и convention, график выплаты, day-count, пополнение/снятие, early-closure rule |
| Дополнительно | Автопродление, ступени ставок, индекс+spread, cap/floor, налоги, страховка с проверенной областью покрытия, pledge/block |
| Оценка и валюта | Principal + признанное receivable; отдельная сумма досрочного получения после пересчёта/штрафа; рыночная уступаемая цена только если такой инструмент существует и наблюдается |
| Доход и расходы | Проценты, налог, комиссии/штрафы; не вся выплата в конце срока является доходом |
| Учёт | Договорный график не является проводкой; факты начисления, выплаты, капитализации и продления разделены |
| Ликвидность и история | Срок доступа, notice, penalty и возможность досрочного закрытия; версии договора, все начисления и фактические выплаты |
| Метрики | Net Worth, начисленные/доступные проценты, XIRR, effective yield, FX, концентрация, потеря при early close |

### A05. Недвижимость / Real Estate

| Элемент | Требование |
|---|---|
| Обязательно | Локальный alias объекта; тип; доля; валюта оценки; дата приобретения; стоимость и подтверждённые вложения либо unknown basis; дата/метод последней оценки |
| Дополнительно | Площадь, страна/город, rent contract, occupancy, ожидаемый срок продажи, оценщик, диапазон оценки, mortgage link, sale costs |
| Оценка и валюта | Датированная пользовательская/профессиональная appraisal или сопоставимые сделки; цена объявления — indicative, не факт продажи; оценка полной квартиры×доля |
| Доход и расходы | Аренда, эксплуатация, ремонт, страховка, property tax, управление; principal ипотеки не расход; капитализируемый ремонт отделён от текущего |
| Учёт | Дом показывается полным активом в доле; ипотека отдельным долгом; обеспечительный платёж арендатора — liability, пока не стал доходом по условиям |
| Ликвидность и история | Низкая/неопределённая, срок и скидка задаются; история appraisal, капвложений, аренды, простоя и продажи |
| Метрики | NW, equity, LTV, gross/net rental yield, NOI, cash-on-cash, XIRR, концентрация; daily TWR без ежедневных оценок не заявлять |

### A06. Акции / Stocks

| Элемент | Требование |
|---|---|
| Обязательно | Стабильный instrument_id; идентификатор+площадка/класс; валюта и единица котировки; quantity; trade/settlement dates; lot costs |
| Дополнительно | ISIN, issuer, sector, country exposure, dividend schedule, corporate action metadata, доступность торговли |
| Оценка и валюта | Quantity×unadjusted comparable price на дату; adjusted history разрешена только согласованно с корпоративными событиями; currency quotation отдельно от экономической валюты |
| Доход и расходы | Дивиденды; торговые/кастодиальные комиссии; удержания; capital gain отдельно от денежного dividend income |
| Учёт | Покупка актив, FIFO lot sale, split с сохранением basis; смена тикера не новая покупка; DRIP — dividend и связанная покупка |
| Ликвидность и история | Площадка, блокировки, settlement, торговый объём/спред если известен; prices, lots, events и ownership history |
| Метрики | ROI, realised/unrealised, XIRR/MWR, TWR, dividend yield, drawdown при истории, концентрация, FX |

### A07. Облигации / Bonds

| Элемент | Требование |
|---|---|
| Обязательно | Идентификатор, issuer, номинал/валюта, quantity или nominal held, clean/dirty convention, maturity, coupon type, payment dates, day-count |
| Дополнительно | Амортизация номинала, call/put schedule, floating index/fixing/spread, default/restructuring, rating date, clean price, НКД |
| Оценка и валюта | Dirty value = clean value + accrued interest; если quote уже dirty, НКД не прибавлять; цена в процентах номинала нормализуется |
| Доход и расходы | Купон, дисконт/премия, реализованный результат, комиссии, налог; возврат principal не coupon income |
| Учёт | Купленный НКД — receivable; в купоне доход только за своё владение; амортизация уменьшает nominal and basis согласованно |
| Ликвидность и история | Срок погашения не равен сроку продажи; сохранять settlement, coupon/nominal schedule, prices, НКД, credit events |
| Метрики | Current yield, YTM/YTC/YTW при полном графике, duration, XIRR, TWR, accrued income, FX, issuer concentration |

### A08. Биржевые фонды / ETF

| Элемент | Требование |
|---|---|
| Обязательно | Instrument id, share class, listing, quote currency, quantity/lots, distributing/accumulating, price convention |
| Дополнительно | Domicile, benchmark, expense ratio date, NAV, hedge policy, look-through exposures with coverage date |
| Оценка и валюта | Market price позиции; NAV отдельный reference, premium/discount отдельно; quote currency не раскрывает валюты underlying |
| Доход и расходы | Distribution, брокерские расходы; расходы внутри фонда уже уменьшают его активы/NAV и не вычитаются ещё раз из observed return [F34] |
| Учёт | Accumulating ETF не создаёт вымышленного cash dividend; распределение с reinvestment — два связанных события |
| Ликвидность и история | Тикер, биржа, restrictions, spread, settlement; цены и dated exposures, distribution policy versions |
| Метрики | TWR/MWR, net return, tracking difference только с сопоставимым benchmark, концентрация, FX, dividend yield для distributing |

### A09. Инвестиционные фонды / Investment Funds

| Элемент | Требование |
|---|---|
| Обязательно | Instrument id, управляющий/эмитент, класс паёв, quantity/lots, currency NAV, dealing/redemption terms |
| Дополнительно | Lock-up, redemption notice/gates, subscription load, performance fee rules, capital calls, unfunded commitment |
| Оценка и валюта | Последний NAV с действительной датой; неподтверждённая переоценка — estimate; stale NAV не превращать в ежедневную рыночную цену |
| Доход и расходы | Распределения; load/redemption/advisory; fund-level fees уже в NAV не дублировать |
| Учёт | Subscription — приобретение; redemption — disposal; distributions split income/return of capital согласно подтверждению; commitment не оплаченный актив |
| Ликвидность и история | От ежедневной до lock-up; даты заявок/расчётов и версии NAV/ограничений |
| Метрики | XIRR для нерегулярных capital calls, capital committed vs paid, NW, liquidity gap; TWR только при нужных NAV |

### A10. Драгоценные металлы / Precious Metals

| Элемент | Требование |
|---|---|
| Обязательно | Metal, физический/обезличенный/ценная бумага, quantity+unit, fineness где применимо, место/кастодиан, cost/date/currency |
| Дополнительно | Серийный alias, buy-back quotation, storage/insurance, подтверждение владения, dealer spread |
| Оценка и валюта | Согласованная единица и чистый вес×price; spot estimate и реальная buy-back price отдельно; монета с премией не равна чистому металлу |
| Доход и расходы | Обычно переоценка; хранения, страхование, spread, комиссия; доход от lending только отдельный договор |
| Учёт | Metal account — quantity holding, а не cash USD; ETF на золото классифицируется ETF с metal exposure, не вторым физическим активом |
| Ликвидность и история | Доступ к предмету, проверка подлинности, срок/спред продажи; цены, масса, custody, expenses |
| Метрики | ROI/MWR, unrealised, FX, liquidation value, concentration; «пассивный доход» без доходного договора =0 |

CFTC/FINRA отдельно выделяют spot, дилерский spread и издержки хранения; для оценки они не взаимозаменяемы [F37](https://www.cftc.gov/LearnAndProtect/AdvisoriesAndArticles/Metals10Things.html).

### A11. Криптовалюты / Crypto Assets

| Элемент | Требование |
|---|---|
| Обязательно | Сеть, asset/contract identity, quantity precision, wallet/exchange alias, ownership, lot costs или unknown, price source/time |
| Дополнительно | Public address по желанию, staking/lock-up, wrapped/bridged identity, claim status, gas currency, venue liquidity |
| Оценка и валюта | Quantity×выбранная quote на конкретное время UTC; stablecoin не приравнивается автоматически к USD; asset с тем же ticker в другой сети может быть другой сущностью |
| Доход и расходы | Подтверждённые rewards отдельно; gas, exchange/spread, custody; reward не guaranteed future yield |
| Учёт | Own-wallet transfer сохраняет basis; network fee отдельное выбытие token; swap = disposition+acquisition+fees с одной valuation policy |
| Ликвидность и история | Вывод, сеть, protocol lock и доступность кошелька; события, lot basis, цены, network identifiers |
| Метрики | NW, XIRR, realised/unrealised, concentration/custody risk; volatile rewards исключены из «надёжного» cash coverage без допущения |

Приложение не хранит seed phrases/private keys и не подписывает транзакции. SEC описывает различие самостоятельного и стороннего custody и риск утраты доступа [F38](https://www.investor.gov/introduction-investing/general-resources/news-alerts/alerts-bulletins/investor-bulletins/crypto-asset-custody-basics-retail-investors-investor-bulletin-0). Прочитанный источник не определяет налоговый статус конкретного токена.

### A12. Прочие активы / Other Assets

| Элемент | Требование |
|---|---|
| Обязательно | Подтип, alias, владение, валюта/единица, valuation method/date, источник/статус стоимости |
| Дополнительно | Сертификат/договор, срок/условия продажи, связанное receivable, impairment estimate |
| Оценка и валюта | Последняя подтверждённая appraisal/договорная recoverable value; unknown ≠0; прогноз цены не факт |
| Доход и расходы | Договорные выплаты; содержание/ремонт/налоги; бытовое использование не воображаемый cash income |
| Учёт | Для коллекции/автомобиля отдельные lot/appraisal; займ, выданный другому лицу, principal receivable и interest отдельно |
| Ликвидность и история | Срок и вероятность реализации неизвестны по умолчанию; датированные оценки, обязательства контрагента и коррекции |
| Метрики | NW с coverage/status, ROI/XIRR при полном basis/flows, концентрация и liquidity stress; не универсальный TWR |

### L01. Потребительский кредит / Consumer Loan

| Элемент | Требование |
|---|---|
| Обязательно | Кредитор, currency principal, дата получения, principal, ставка+convention, график/срок, fees, settlement account |
| Дополнительно | Fixed/floating schedule, grace, prepayment policy, overdue order, insurance, balloon, capitalized interest |
| Оценка и валюта | Непогашенный principal + признанные interest/fee payables; будущие проценты не текущий долг; payoff quote отдельно |
| Доход и расходы | Получение principal не income; interest/fees/insurance — разные расходы; principal repayment снижает долг |
| Учёт | План графика и фактические платежи отдельно; распределение по principal/interest/fees подтверждается договором/выпиской |
| Ликвидность и история | Обязательные due dates и refinance/prepay constraints; версии договора, schedule, actual allocations |
| Метрики | Debt service, DTI/net debt burden, XIRR effective borrowing cost, remaining principal, overpayment, debt-free date |

### L02. Ипотека / Mortgage

| Элемент | Требование |
|---|---|
| Обязательно | Все поля кредита; ссылка на collateral property; currency; тип amortization; связанная доля долга пользователя |
| Дополнительно | Rate reset, insurance/escrow, fees, prepayment, collateral appraisal, recourse scope по подтверждённым условиям |
| Оценка и валюта | Долг отдельно от полной доли property; LTV использует сопоставимую basis залога; рыночную цену займа не подставлять вместо contractual amount owed |
| Доход и расходы | Платёж делится на principal, interest, insurance/tax; перечисление в escrow — сначала актив/предоплата, расход при оплате соответствующего назначения |
| Учёт | Principal не расход и не новый доход от имущества; долг и имущество не взаимозачитываются до общего NW |
| Ликвидность и история | Due schedule, encumbrance, доступ к продаже; property/loan histories независимы |
| Метрики | LTV, equity, DTI, DSCR для аренды при определённом NOI, debt service, XIRR, buy/rent and prepayment scenarios |

Различие principal и interest подтверждено CFPB: только principal уменьшает долг [F33](https://www.consumerfinance.gov/ask-cfpb/how-does-paying-down-a-mortgage-work-en-1943/). Конкретные формулы ниже — расчётные модели, а не универсальные условия банков.

### L03. Прочие обязательства / Other Liabilities

| Элемент | Требование |
|---|---|
| Обязательно | Тип, кредитор/получатель, сумма+валюта, дата возникновения, основание, due date или unknown |
| Дополнительно | Tax payable, счета к оплате, чужой обеспечительный депозит, спорность, penalty rule, guarantee/contingent flag |
| Оценка и валюта | Подтверждённая сумма к погашению; uncertain liability — отдельный диапазон/сценарий, не уверенный ноль |
| Доход и расходы | Расход при признании, если это расход; повторная оплата закрывает payable; заём от родственника не доход |
| Учёт | Contingent guarantee отделена от признанного долга; кредитка — кредитный договор с principal/revolving и платежами, не ещё один расход поверх покупки |
| Ликвидность и история | Срок обязательного платежа, disputed status; события возникновения, corrections, settlements |
| Метрики | Total liabilities, upcoming cash need, coverage, maturity buckets, concentration creditors, stress scenarios |

## 3. Депозитный движок: точный договор, начисление, выплата

### 3.1. Обязательная спецификация договора

`contract_versions` должна определять: currency; исходный principal; start/end; interest convention; `fixed/stepped/floating/tiered`; effective-from rate periods; day-count; включение/исключение граничных дней; value date пополнения/снятия; daily closing/opening balance; начисление daily/monthly; payment/capitalization dates; банковское rounding precision/mode/stage; withholding; early-closure; renewal; минимальный/максимальный остаток; ограничения пополнения и снятия.

`nominal_annual_rate` и `effective_annual_yield` — разные типы входа, не два названия одной ставки. Для nominal j с m одинаковыми капитализациями без налогов `r_eff=(1+j/m)^m−1`; для effective r месячная ставка `(1+r)^(1/12)−1`. Ежедневный Actual/365 договор не заменяется j/12 только потому, что выплата ежемесячная. APY в американском раскрытии имеет свои конкретные правила [F31](https://www.consumerfinance.gov/rules-policy/regulations/1030/a/); Capital Atlas хранит convention, а не называет любую ставку APY.

По умолчанию расчётные интервалы `[start,end)`: start включён, end исключён. Если банк считает иначе, адаптер превращает договорную границу в эквивалентный интервал; два соседних периода не должны начислить один день дважды. Business-day shift может переносить **дату платежа**, не обязательно конец accrual period; обе даты хранятся отдельно.

### 3.2. Поддерживаемые day-count conventions

| Convention | Расчёт доли года | Обязательные уточнения |
|---|---|---|
| Actual/365 Fixed | actual_days/365 | Високосный год не меняет знаменатель |
| Actual/360 | actual_days/360 | Не значит 30 дней в каждом месяце |
| Actual/Actual ISDA | Σ days_in_year/365_or_366 | Делить интервал по календарным годам |
| Actual/Actual ICMA/ISMA | Доля купонного периода и число купонов | Нужны coupon dates, frequency и правила stub; не подменять ISDA |
| 30E/360 | 360(Y2−Y1)+30(M2−M1)+min(D2,30)−min(D1,30), делённое на 360 | Именно выбранная европейская версия, не US/NASD; ISDA-вариант с maturity exceptions отдельный |
| 30/360 US/NASD | Специфицированный алгоритм, учитывающий конец месяца/февраль | Не реализовывать одной общей «30/360» без version/convention |

ISDA прямо различает варианты Actual/Actual; календарный год 366 используется только там, где это предусмотрено выбранным вариантом [F32](https://www.isda.org/a/pIJEE/The-Actual-Actual-Day-Count-Fraction-1999.pdf). MVP: Actual/365F, Actual/360, Actual/Actual ISDA и фиксированный monthly nominal. Другой convention блокирует автоматический прогноз до реализации и тестов, но не импорт фактических банковских начислений.

### 3.3. Алгоритм начисления

1. Разбить срок по границам rate changes, balances, calendar year для ISDA, капитализации, day-count schedule и налоговых правил.
2. Для сегмента с постоянными P и r: `interest_segment=P×r×year_fraction`.
3. При tiered rates явно отличать marginal tiers (ставка лишь на диапазон) от whole-balance tiers (ставка на весь остаток после порога). Применять фактические условия, не выбирать более выгодный алгоритм.
4. Суммировать Decimal с precision 50; округлять в момент, установленный договором. Если ежедневное округление требуется, суммируются именно округлённые дни; monthly rounding даёт другой результат.
5. Сохранять unrounded calculation с contract_version и input manifest. Договорное начисление, подтверждённое для учёта, создаёт receivable/income в minor units. Estimated график не попадает в journal.
6. При выплате закрывать receivable и увеличивать cash. При капитализации закрывать receivable и увеличивать principal. Обе операции не создают второй income. При withholding отдельно уменьшить net payment/principal и признать tax по принятой политике.
7. Сверить с выпиской: difference, причина и authoritative actual. Прогноз не перезаписывает банковский факт.

Числовые примеры:

| Условие | Формула | Результат |
|---|---|---:|
| P=36 600, 10%, 01.02.2024–01.03.2024, Actual/Actual ISDA | 36 600×0.10×29/366 | 290.00 |
| Те же дни, Actual/365F | 36 600×0.10×29/365 | 290.79 после HALF_EVEN cents |
| P=10 000 первые 15 дней и 15 000 следующие 15, r=12%, Actual/365F | (10 000×15+15 000×15)×0.12/365 | 123.29 |
| P=10 000, 10% первые 15 дней и 12% следующие 15 | 10 000×(0.10×15+0.12×15)/365 | 90.41 |
| Начислено 100, удержание 10%, капитализация | gross100−tax10 | receivable закрыт; principal +90; income 100, tax 10, доступный cash income 0 |
| Principal 10 000, j_nom=12%, monthly без налогов, 12 месяцев | 10 000×1.01^12 | 11 268.25 при округлении только финала |

Последний пример не является обещанием одинакового результата банка, округляющего каждый месяц. В production обязательна точная stage-of-rounding; таблица явно задаёт final-only.

### 3.4. Снятие, досрочное закрытие, продление

* **Пополнение:** внешние деньги увеличивают principal, не income; value date важнее даты ввода.
* **Частичное снятие:** principal уменьшается на дату применимости; если меняет ставку/теряет бонус, создаётся новая schedule/корректировка согласно договору.
* **Досрочное закрытие:** вычислить payoff principal + earned interest − withheld/fees − clawback. Если ставка пересчитывается с начала, сторнировать/скорректировать прежний income и receivable; ранее выплаченная сумма может уменьшить principal возврата. Не просто заменить текущую ставку с сегодняшнего дня.
* **Пример early close:** 10 000, 90 дней, Actual/365F; плановая ставка12% даёт295.89, early1% даёт24.66. Пересчёт дохода −271.23. Если295.89 уже выплачены, возврат principal составит9 728.77 при отсутствии иных удержаний; total receipts остаются10 024.66.
* **Налоги:** tax_profile_version задаёт base, recognition/payment date, rate, thresholds/credits, currency и rounding. Если неизвестен налоговый режим, показать gross и net_unknown; не предполагать 0%. Никаких автоматических ставок по гражданству или месту интерфейса.
* **Продление:** закрыть срок/перенести principal+net interest в новый term/version, сохранить predecessor_id. Не применять новую ставку ко всему прошлому. Если продление только ожидается, оно остаётся сценарием.
* **Floating:** index fixing + spread с cap/floor по договору; отсутствие fixing даёт missing_rate для прогноза. Будущие fixing — сценарные, не текущая фиксированная доходность.

Страхование вкладов — versioned qualitative/quantitative metadata с jurisdiction, insured entity, eligibility, currency, date и источником. Оно не уменьшает банковскую концентрацию и не превращает депозит в мгновенно доступные деньги. Без проверки условий поле coverage_unknown.

## 4. Недвижимость: раздельный объект, расходы и долг

### 4.1. Стоимость и источники

Поддержать методы `purchase_cost`, `owner_estimate`, `comparable_sales`, `professional_appraisal`, `income_model`. Хранить basis, valuation_date, effective share, currency, source, evidence quality и uncertainty range. RICS подчёркивает значение даты, основания и цели оценки; случайная ориентировочная цена не равна выполненной профессиональной оценке [F36](https://ww3.rics.org/uk/en/journals/property-journal/when-are-figures-valuations.html). В Capital Atlas owner_estimate не получает маркировку certified/RICS.

Историческую стоимость нельзя реконструировать сегодняшней оценкой назад. Между appraisal dates можно показывать last_known_value с возрастом; график не создаёт ложных ежедневно наблюдаемых котировок. Модель growth по рынку относится к scenario, пока нет самостоятельной наблюдаемой оценки.

Пример: полная квартира150 000, доля50%, личная задолженность по ипотеке20 000. Asset contribution=75 000, liability=20 000, equity=55 000. Не уменьшать asset сначала до55 000, затем повторно вычитать20 000 в NW.

### 4.2. Учёт вложений и аренды

При покупке капитализируются цена и согласованные прямые издержки приобретения; текущие коммунальные расходы и обычное обслуживание идут в расходы. Улучшение с длительным эффектом может увеличивать management cost basis, но **не означает равного роста market value**. В политике перечислить категории capital improvement; спорная сумма требует ручного выбора с причиной. Налоговая амортизация — отдельный модуль и не заменяет рыночный NW.

Арендный договор хранит rent amount/currency, период, occupancy, unpaid receivables, service cost allocation, tax and management fees. Депозит арендатора — cash asset плюс payable; его получение не прибыль. Внезапное прекращение аренды останавливает прогноз, не удаляет историю начисленных требований.

`NOI = collected_or_accrued rent + operating property income − operating expenses`, basis указан. В проектном NOI исключаются debt interest/principal, depreciation, income tax и capex. Тогда `net cash after debt = rent_received − operating_cash_costs − debt_service − capex − taxes_paid`. Эти два результата не сравнивать под одним названием «чистая аренда».

Синтетический год: rent12 000, operating costs3 000, debt service4 800 (principal3 000, interest1 800), capex1 000, income tax600. NOI=9 000; cash after debt/capex/tax=2 600. При market value150 000 NOI yield=6%; при первоначальном invested equity50 000 cash-on-cash=5.2%. Возврат principal увеличивает equity, но не является доступными деньгами.

Продажа: полная выручка/доля, издержки, tax и погашение ипотеки отдельными строками. Рассчитывать realized P&L по asset basis и XIRR владельца по его equity flows; это разные знаменатели. При симуляции buy/rent сравнивать одинаковые сроки, terminal sale costs, остаток долга и возможность инвестировать разницу расходов.

## 5. Кредиты: план, фактический долг и платежи

Поддержать `annuity`, `equal_principal`, `interest_only_balloon`, `custom_schedule`, затем `revolving`. График не проводит будущие расходы. Снимок обязательств на дату: непогашенный principal + признанные interest/fee payable; полная сумма будущих выплат — отдельный прогноз, не Total Liabilities.

Для равных периодов с договорной месячной i:

`A=P×i/(1−(1+i)^(−n))`; при i=0 — P/n. Для периода k: `interest_k=balance_(k−1)×i`; `principal_k=payment_k−interest_k−fees_allocated_k`; `balance_k=balance_(k−1)−principal_k`. При irregular periods применять day-count, не равномерную месячную формулу.

Для P10 000, i1%/мес, n12 неокруглённый A=888.48788678. При платеже888.49 в первом месяце interest100.00, principal788.49, остаток9 211.51. Финальный платёж корректируется до фактического долга плюс текущие проценты, иначе округление оставит ложный остаток.

Если платёж меньше interest, результат может быть negative amortization. Не разрешать автоматически отрицательный principal payment как «погашение»: необходимы подтверждённые условия капитализации, иначе arrears payable. Порядок покрытия штрафов/процентов/principal — договорная версия, не универсальный default. Если в выписке нет разбивки, запись provisional и сверка с creditor statement.

Эффективная стоимость займа: решить IRR/XIRR для полученных заёмщиком net funds и всех обязательных платежей/fees по датам. `nominal annual rate`, `effective annual borrowing cost` и юридический APR/ПСК не объявляются равными; местная обязательная формула APR/ПСК может требовать отдельной реализации. При удержанной upfront fee100 из кредита10 000 заёмщик получил9 900, а principal owed10 000 — это важный вход effective-rate расчёта.

Досрочное погашение имеет два сценария: сокращение срока или снижение платежа. Пересчитать будущий график после фактического principal payment с учётом fee/даты и ставки, сохранить старый план. При плавающей ставке новый известный fixing меняет только применимые периоды; будущая ставка — допущение сценария. Refinance — закрытие старого займа + новый договор + fees, а не переименование старой строки.

Для страхования/налогов в платеже хранить отдельную классификацию; refundable advance/escrow — актив до потребления. Изменение курсов валют переоценивает долг в base currency, но не меняет contractual principal. Падение валюты дохода относительно валюты долга ухудшает coverage даже при неизменной ставке.

## 6. Акции, ETF и фонды: события и себестоимость

`ticker` не глобальный ключ: площадка, класс и период могут различаться. Стоимость лота включает цену приобретения и выделенные direct buy fees; sale result использует proceeds net of sale fees. Все quantity decimal, знак движений контролируется; MVP не поддерживает short/margin без отдельного договора и поэтому продажа сверх quantity запрещена.

FIFO принят для **управленческого** списания. Tax FIFO, average cost и specific identification могут различаться по стране; не обещать налоговую корректность management FIFO. При переносе бумаги между своими брокерами basis/date/lots сохраняются; для отдельного брокерского scope возникает внешний поток по fair value, но общего realised gain нет.

Пример: лот1 10×100+fee10=1 010; лот2 5×120+fee5=605. Проданы12×130, sale fee12: proceeds1 548; FIFO basis1 010+2×121=1 252; realised296; остаток3 бумаги cost363. Цена130 даёт market390 и unrealised27. Net aggregate result=323. Purchase fees уже в basis, их нельзя второй раз вычесть из296/27.

| Событие | Количество и basis | Доход/денежное движение |
|---|---|---|
| Split 2:1 | Quantity×2, unit basis÷2, total basis unchanged | Нет income; пропорциональное владение не меняется [F35] |
| Reverse split | Quantity уменьшается; basis переносится | Cash-in-lieu дробной части — отдельное disposal |
| Dividend cash | Quantity unchanged | Gross income, withholding, net cash отдельно |
| Dividend receivable → cash | Quantity unchanged | Оплата уже признанного требования, без повторного income |
| DRIP | Отдельная покупка по подтверждённой цене | Dividend event + reinvestment; cash net может быть0 |
| Return of capital | Basis уменьшается по распределению | Не обычный dividend; превышение basis требует отдельного правила, не отрицательного basis |
| Merger/spin-off | Mapping old/new instruments и подтверждённое распределение basis | Cash consideration отдельно; неизвестное распределение блокирует realised calculation |
| Symbol/name change | Stable identity/history maintained | Не продажа/покупка |
| Fund capital call | Paid units/claim по условиям | Оплаченный взнос, не расход потребления; unfunded commitment отдельно |

FINRA перечисляет корпоративные действия и подчёркивает неизменность доли владельца при split [F35](https://syndication.finra.org/content/corporate-actions-public-companies-what-you-should-know). Алгоритмы переносов basis в сложных случаях требуют конкретных документов эмитента.

Observed ETF/fund returns уже содержат fund-level operating fees, отражённые в assets/NAV [F34](https://www.investor.gov/introduction-investing/general-resources/news-alerts/alerts-bulletins/investor-bulletins/mutual-fund-and-etf-fees-and-expenses-investor-bulletin). В forward gross-return scenario expense ratio можно вычитать как явное допущение; при input «net NAV return» это двойной учёт. Хранить return_basis `gross_assumed/net_observed`.

## 7. Облигации: clean/dirty, НКД, купоны и номинал

### 7.1. Конвенции цены

Цена может быть в денежных единицах за бумагу, в процентах номинала, за100 номинала или уже итоговой dirty value. `price_convention` и `unit_quantity` обязательны. Для N бумаг с face F и clean quote q процентов: `clean_value=N×F×q/100`. `dirty_value=clean_value+accrued_interest_total`.

Пример: N2, F1 000, quote98%, НКД20 на бумагу: clean1 960, НКД40, dirty2 000. Если внешний источник отдаёт dirty100%, повторное добавление40 создаст неверные2 040. Известный dirty может заменять clean+receivable для valuation, но денежный регистр receivable не должен учитываться повторно.

### 7.2. Покупной НКД и купон

Покупка одной облигации: clean980, paid accrued20, fee2, cash out1 002. Book cost чистой части982; purchased-accrued receivable20. Следующий coupon50: вернуть paid accrued20 и признать earned30, если эта30 не была начислена ранее. После купона, при clean1 000 и accrued0: совокупная стоимость position+coupon=1 050, net gain48 относительно out1 002. Это18 capital gain +30 earned coupon, а не68 из-за ошибочного полного coupon income50.

Если доход начисляется ежедневно, earned30 уже в отдельном receivable/income; купон закрывает общий receivable50. Если last quote dirty включает заработанный НКД, NW должен использовать либо dirty total с исключением входящего в него receivable, либо clean+receivable, но не обе суммы. Policy выбирается в valuation adapter и проверяется инвариантом.

### 7.3. Номинал, доходность и сложные условия

Погашение/амортизация principal не coupon income. Для амортизируемой облигации каждый principal redemption уменьшает remaining nominal и cost basis по выбранной политике; выплата не уменьшает quantity автоматически, если инструмент учитывается прежним числом бумаг с меньшим nominal. Outstanding face versioned.

`YTM` — ставка, уравнивающая dirty purchase price и приведённые договорные будущие cash flows; coupon rate и current yield не равны YTM. У обычной облигации цена может быть выше/ниже par в зависимости от рыночной доходности, что иллюстрирует TreasuryDirect [F39](https://treasurydirect.gov/marketable-securities/understanding-pricing/). Для конкретного рынка требуется compounding/day-count/settlement convention; XIRR/365 не маркировать биржевой YTM без совпадения конвенций.

Current yield = annual coupon/clean market value; показатель не включает будущую премию/дисконт погашения. Для callable bond нужны YTC по каждой релевантной call date и YTW по заданному набору допустимых сценариев; это не гарантия минимального фактического результата при default. Для floating-rate note нужны fixing schedule/index/spread/cap/floor; будущие купоны без известного fixing сценарные. Для inflation-linked нужны dated index ratios и contractual floor. Для default/restructuring — отдельная recoverable valuation и новый подтверждённый payment schedule; старый promised coupon не продолжать как получаемый.

MVP принимает фактические операции и ручные dirty/clean prices обычных fixed-rate bullet bonds. Автоматические YTM/НКД доступны только для поддержанных спецификаций. Unknown coupon convention → `unsupported_convention`, нет выдуманного графика. Расширения: floating, amortizing, callable, inflation-linked отдельными этапами.

## 8. Ликвидность, история и добавление нового класса

Каждая позиция хранит: `access_status`, earliest_cash_date, notice_days, settlement_days, known_blocked_amount, estimated_sale_cost, liquidation_haircut, confidence/source. Значения срока/haircut — пользовательские или договорные, а не универсальный справочник «акции всегда продать за1 день». У депозита ликвидность может отличаться от накопительного счёта; замороженная акция не cash reserve.

Сохранять immutable/versioned: сделки и их исправления; lot allocations; остатки principal; договоры и rate periods; ownership changes; ограничения; оценки с as_of/known_at; классификацию risk exposures. Derived balances не редактируются пользователем. Недостающий cost basis допускает NW при известной market value, но блокирует realised/ROI; отсутствие historical price может не блокировать cash ledger, но блокирует TWR.

Новый класс подключается через versioned instrument schema и набор capabilities: `supports_quantity`, `supports_contract`, `supports_income_schedule`, `supports_corporate_action`, `valuation_adapter`, `liquidity_policy`, `metric_eligibility`. Registry описывает разрешённые события и проверку обязательных данных. Не создавать отдельную универсальную таблицу income для каждого класса: event/ledger остаётся единым. Необязательный subtype payload проходит JSON-schema; денежные поля не теряют Decimal и дату из-за хранения в JSON.

Начальное значение можно импортировать как opening position с unknown basis. Нельзя генерировать из него задним числом fictitious buy. При добавлении unsupported class разрешён только ручной dated appraisal и generic cash flow с маркировкой ограничений; автоматическая доходность включается после тестов adapter.

## 9. Приёмочные сценарии для реализации

| ID | Вход/действие | Ожидаемая проверка |
|---|---|---|
| AS01 | Собственная карта→наличные100 | Общие assets/NW без изменения |
| AS02 | Deposit gross100, tax10, capitalization90 | Income100 один раз, tax10, principal+90, cash_distributed0 |
| AS03 | Leap example36 600×10%×29/366 | 290.00; отдельный Actual/365F290.79 |
| AS04 | Пополнение в середине30-дневного периода | 123.29 по примеру; не ставка на конечный остаток за весь месяц |
| AS05 | Early close12%→1%,90дней | Gross corrected24.66; clawback271.23; сохранена история correction |
| AS06 | Property150 000, share0.5, debt20 000 | Asset75 000, equity55 000; доля применена один раз |
| AS07 | Rental example | NOI9 000; after-debt cash2 600; principal3 000 не expense |
| AS08 | Loan10 000,i1%,payment888.49 | Interest100, principal788.49, balance9 211.51 |
| AS09 | FIFO12 из15 бумаг, параметры выше | Realized296; remaining basis363; unrealised27 |
| AS10 | Split2:1 | Total basis/NW без механического скачка при соответствующей цене |
| AS11 | Own custody transfer | Quantity/lots сохранены; household realized0 |
| AS12 | Bond clean980+accrued20+fee2; coupon50 | Earned30, purchased accrual settled20, no duplicated coupon income |
| AS13 | Bond dirty quote включает НКД | NW не добавляет НКД второй раз |
| AS14 | Accumulating ETF | Нет synthetic cash dividend; рост NAV отражён в valuation |
| AS15 | Fund observed NAV return net of fund fee | Expense ratio не вычитается повторно |
| AS16 | Stablecoin quote0.95 USD, quantity1 000 | Value950, не1 000; FX/depeg label корректный |
| AS17 | Unknown basis, известная market price | NW допустим; ROI/realised=null со статусом missing_basis |
| AS18 | Liability payable уже начислен; оплата | Debt/cash падают, expense второй раз не возникает |
| AS19 | Stale manual property appraisal | Возраст виден, история не интерполирована как факт |
| AS20 | Unsupported day-count | Факт импортируется; автоматическое начисление blocked с причиной |

## 10. Источники и границы применимости

Дата чтения всех источников: 30.11.2026. Ссылки подтверждают короткие методологические положения, указанные рядом; проектные поля, примеры и правила acceptance разработаны для Capital Atlas. Источники США не устанавливают налоговые или депозитные правила РФ, Узбекистана, Таиланда или Вьетнама.

- **F30** — [SEC Investor.gov, Investment Products](https://www.investor.gov/introduction-investing/investing-basics/investment-products). Признаки продуктов, риск, комиссии, ликвидность.
- **F31** — [CFPB, Appendix A: Annual Percentage Yield Calculation](https://www.consumerfinance.gov/rules-policy/regulations/1030/a/). Конкретный пример стандартизованной annual yield convention, не всемирная банковская формула.
- **F32** — [ISDA, The Actual/Actual Day Count Fraction](https://www.isda.org/a/pIJEE/The-Actual-Actual-Day-Count-Fraction-1999.pdf). Различие ISDA/ISMA/AFB и split leap-year для ISDA.
- **F33** — [CFPB, How does paying down a mortgage work?](https://www.consumerfinance.gov/ask-cfpb/how-does-paying-down-a-mortgage-work-en-1943/). Principal, interest, amortization.
- **F34** — [SEC Investor.gov, Mutual Fund and ETF Fees and Expenses](https://www.investor.gov/introduction-investing/general-resources/news-alerts/alerts-bulletins/investor-bulletins/mutual-fund-and-etf-fees-and-expenses-investor-bulletin). Fund-level fees из активов фонда; отдельные shareholder fees.
- **F35** — [FINRA, Corporate Actions by Public Companies](https://syndication.finra.org/content/corporate-actions-public-companies-what-you-should-know). Split и типы корпоративных действий.
- **F36** — [RICS, When is a figure a valuation?](https://ww3.rics.org/uk/en/journals/property-journal/when-are-figures-valuations.html). Дата, basis, scope и ограниченность неформальной оценки.
- **F37** — [CFTC/FINRA, 10 Things to Ask Before Buying Physical Metals](https://www.cftc.gov/LearnAndProtect/AdvisoriesAndArticles/Metals10Things.html). Spot, spread, стоимость хранения, металл vs изделие.
- **F38** — [SEC Investor.gov, Crypto Asset Custody Basics](https://www.investor.gov/introduction-investing/general-resources/news-alerts/alerts-bulletins/investor-bulletins/crypto-asset-custody-basics-retail-investors-investor-bulletin-0). Self/third-party custody и защита ключей.
- **F39** — [TreasuryDirect, Understanding Pricing and Interest Rates](https://treasurydirect.gov/marketable-securities/understanding-pricing/). Par/price/yield и разные типы государственных бумаг; частота купонов Treasury не переносится на все облигации.

Не подтверждено универсально и поэтому оставлено входными данными: налоговые ставки, страховые лимиты, минимальные безопасные доли, индивидуальные банковские day-count/rounding, доступность вывода в конкретной стране и стоимость досрочного закрытия.
