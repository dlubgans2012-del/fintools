import { useInfiniteQuery, useQuery } from '@tanstack/react-query';
import { CircleHelp } from 'lucide-react';
import { useState } from 'react';
import { Link, useOutletContext } from 'react-router-dom';
import { ErrorPanel, Loading } from '../../app/Status';
import { Button } from '../../components/ui/button';
import { FinancialNav } from '../../components/FinancialNav';
import { api } from '../../lib/api';
import { formatLongMonth } from '../dashboard/format';
import { accountLabels, displayDate, eventLabels, formatMinor, localDate, type Currency, type ReferenceData, type Snapshot } from '../ledger/ledger';
import type { PreferencesContext } from '../settings/preferences';
import { AnalyticsChart } from './AnalyticsChart';
import { categoryLabel, currencyLabel, formatRate, type Breakdown, type Category, type Detail, type Measure, type Period, type Report, type View, type Window } from './analytics';

const PERIODS: Record<Period, string> = {
  month: 'Текущий месяц', previous_month: 'Предыдущий месяц', quarter: 'Текущий квартал',
  year: 'Текущий год', custom: 'Произвольный период', all: 'Вся история',
};

interface Definition {
  label: string;
  method: string;
  description: string;
  rate?: boolean;
  detail?: Measure;
}

const definitions: Record<string, Definition> = {
  assets: { label: 'Активы', method: 'CAP02', description: 'Положительные остатки денежных счетов на конец периода. Архивные счета включены.', detail: 'asset' },
  liabilities: { label: 'Обязательства', method: 'CAP03', description: 'Остаток основного долга, начисленные проценты и отрицательные остатки денежных счетов.', detail: 'liability' },
  net_worth: { label: 'Чистый капитал', method: 'CAP01', description: 'Активы минус обязательства. Оценка на дату окончания периода в выбранной валюте.', detail: 'net_worth' },
  net_worth_change: { label: 'Изменение капитала', method: 'CAP06', description: 'Чистый капитал на конец периода минус капитал на начало периода.' },
  liabilities_change: { label: 'Изменение обязательств', method: 'CAP03', description: 'Обязательства на конец периода минус обязательства на начало периода.' },
  net_worth_rate: { label: 'Темп изменения капитала', method: 'CAP07', description: 'Изменение капитала, делённое на начальную оценку. Нужна положительная начальная оценка.', rate: true },
  liquid_net_worth: { label: 'Ликвидный капитал', method: 'CAP04', description: 'Доступные в заданный срок активы с учётом ограничений доступа, за вычетом обязательств.' },
  liquid_asset_ratio: { label: 'Доля ликвидных активов', method: 'RES03', description: 'Квалифицированные ликвидные активы, делённые на активы.', rate: true },
  income: { label: 'Доходы', method: 'INC01', description: 'Трудовые, пассивные и прочие поступления. Начальные остатки, переводы и выдача кредита исключены.', detail: 'income' },
  active_income: { label: 'Активный доход', method: 'INC02', description: 'Сумма доходов из категорий, явно связанных с работой.' },
  other_income: { label: 'Другой доход', method: 'INC01', description: 'Сумма доходов, отнесённых к другому классифицированному источнику.' },
  unclassified_income: { label: 'Доход без классификации', method: 'INC02', description: 'Сумма доходов с неуказанным экономическим источником.' },
  recurring_income: { label: 'Регулярный доход', method: 'INC09', description: 'Поступления по операциям с явной отметкой регулярности.' },
  nonrecurring_income: { label: 'Нерегулярный доход', method: 'INC10', description: 'Поступления по операциям с отметкой разового источника.' },
  unknown_recurrence_income: { label: 'Регулярность не указана', method: 'INC09', description: 'Поступления, для которых данные о повторении отсутствуют.' },
  expense: { label: 'Расходы', method: 'INC04', description: 'Потребление, налоги, комиссии и проценты за вычетом возвратов. Основной долг и переводы исключены. Кассовый режим исключает доходные удержания и начисления без оплаты.', detail: 'expense' },
  cash_flow: { label: 'Чистый денежный поток', method: 'INC05', description: 'Операционный + инвестиционный + финансовый поток. Переводы между своими счетами и ввод начальных остатков исключены.', detail: 'cash_flow' },
  cfo: { label: 'Операционный поток', method: 'INC05', description: 'Фактические поступления после удержаний, за вычетом операционных платежей и с учётом возвратов.' },
  cfi: { label: 'Инвестиционный поток', method: 'INC05', description: 'Оплаты и поступления от приобретения и продажи активов в границах поддерживаемых операций.' },
  cff: { label: 'Финансовый поток', method: 'INC05', description: 'Поступления от кредитов минус погашение основного долга.' },
  savings_rate: { label: 'Норма сбережений', method: 'INC07', description: '(Располагаемый доход − кассовые расходы) ÷ располагаемый доход. Удержания из поступлений учитываются один раз.', rate: true },
  savings_amount: { label: 'Сумма сбережений', method: 'INC07', description: 'Располагаемый денежный доход минус текущие кассовые расходы.' },
  free_cash_flow: { label: 'Свободный денежный поток', method: 'INC06', description: 'Операционный поток минус обязательный основной долг и обязательные капитальные затраты.' },
  passive: { label: 'Пассивный доход', method: 'INC03', description: 'Проценты, дивиденды, купоны, аренда и другие явно классифицированные источники.', detail: 'passive' },
  passive_received: { label: 'Полученный пассивный доход', method: 'INC03', description: 'Фактически полученные суммы после зарегистрированных удержаний. Расходы и налоги вне поступления могут быть неизвестны.', detail: 'passive' },
  passive_share: { label: 'Доля в доходах', method: 'INC03', description: 'Пассивный доход ÷ общий доход на одной основе за тот же период.', rate: true },
  passive_coverage: { label: 'Покрытие расходов', method: 'RES02', description: 'Чистый доступный пассивный доход ÷ положительные кассовые расходы. Без связей с налогами и затратами оценка предварительная.', rate: true },
  passive_accrued: { label: 'Начисленный пассивный доход', method: 'INC03', description: 'Отдельный учёт начислений по источникам пассивного дохода.' },
  principal_paid: { label: 'Погашено основного долга', method: 'DEBT06', description: 'Проведённые платежи по основному долгу с учётом сторно.', detail: 'principal_paid' },
  interest_paid: { label: 'Уплачено процентов', method: 'DEBT06', description: 'Фактически перечисленные проценты. Начисление без оплаты исключено.', detail: 'interest_paid' },
  fees: { label: 'Комиссии', method: 'INC04', description: 'Комиссии, выделенные в журнале. Сторно отменяет соответствующую сумму.', detail: 'fees' },
  debt_to_income: { label: 'Долговая нагрузка (до удержаний)', method: 'DEBT01', description: 'Обязательные ежемесячные платежи ÷ доход до удержаний.', rate: true },
  net_income_debt_burden: { label: 'Долговая нагрузка (на руки)', method: 'DEBT02', description: 'Обязательные платежи ÷ располагаемый доход.', rate: true },
};

const reasons: Record<string, string> = {
  no_activity_scope: 'В выбранном разрезе на эту дату нет счетов и проводок.',
  no_accounts_at_date: 'На эту дату нет счетов в выбранной валюте.',
  opening_balances_unknown: 'Начальный остаток указан не для всех счетов.',
  comparison_data_missing: 'Нет сопоставимой начальной и конечной оценки.',
  liquid_availability_unknown: 'Нет данных о доступности средств и ограничениях.',
  nonpositive_denominator: 'Для расчёта нужен положительный знаменатель.',
  mandatory_principal_or_capex_unknown: 'Нет графика обязательных платежей или классификации капитальных расходов.',
  scheduled_payments_unknown: 'Нет графика обязательных платежей.',
  passive_accrual_unavailable: 'Журнал учитывает фактические поступления.',
  unclassified_income: 'Часть поступлений имеет неизвестный экономический источник.',
  missing_gross_income: 'Часть сумм зарегистрирована без полной информации о доходе до удержаний.',
  passive_costs_or_taxes_unknown: 'Связанные налоги и расходы учтены не полностью.',
};

function span(window: Window) {
  return `${displayDate(window.start)} — ${displayDate(window.end)}`;
}

function money(value: string | null, currency: Currency) {
  return value === null ? '—' : formatMinor(value, currency.exponent, currency.code);
}

function Kpis({ names, report, currency, onDetail, filterDescription }: {
  names: string[];
  report: Report;
  currency: Currency;
  onDetail: (measure: Measure, label: string) => void;
  filterDescription: string;
}) {
  return <div className="analytics-kpis">
    {names.map((key) => {
      const definition = definitions[key]!;
      const result = report.metrics[key]!;
      const change = report.change?.[key];
      return <article className="metric-card" key={key}>
        <div className="metric-heading"><h2>{definition.label}</h2></div>
        <p className="metric-value" data-metric={key}>{definition.rate ? formatRate(result.value) : money(result.value, currency)}</p>
        {result.reason && <p className="analytics-help">{reasons[result.reason]}
          {result.known_subtotal !== null && <> Подтверждённая часть {money(result.known_subtotal, currency)}.</>}
        </p>}
        {change?.value != null && <p className="analytics-help">{definition.rate ? `Изменение доли ${formatRate(change.value).replace(/\s?%$/, ' п.п.')}` : `К предыдущему периоду ${money(change.value, currency)}`}</p>}
        <details className="analytics-method">
          <summary><CircleHelp size={14} aria-hidden />Расчёт показателя</summary>
          <p>{definition.description}</p>
          <p>{span(report.window)} · {currency.code} · {filterDescription}</p>
          <p>CA-FM-1.1 · «Финансовые показатели», {definition.method}. Проведённые записи с учётом сторно и замен.</p>
        </details>
        {definition.detail && <button className="analytics-link" type="button" onClick={() => onDetail(definition.detail!, definition.label)}>Детализация</button>}
      </article>;
    })}
  </div>;
}

function BreakdownPanel({ title, rows, currency, select, labels }: {
  title: string; rows: Breakdown[]; currency: Currency;
  select?: (row: Breakdown) => void; labels?: Category[];
}) {
  return <section className="panel ledger-panel analytics-panel">
    <h2>{title}</h2>
    {rows.length ? <ul className="analytics-breakdown">
      {rows.map((row) => {
        const item = labels?.find(({ code }) => code === row.code);
        const name = item && labels ? categoryLabel(item, labels) : row.name;
        const tag = <><span>{name}</span><strong>{money(row.amount_minor, currency)}</strong></>;
        const share = Number(row.share);
        return <li key={row.code}>
          {select ? <button type="button" onClick={() => select(row)}>{tag}</button> : <div>{tag}</div>}
          {row.share !== null && share >= 0 && <div className="analytics-share">
            <progress max={1} value={Math.min(1, share)} aria-label={`Доля: ${name}`} />
            <small>{formatRate(row.share)}</small>
          </div>}
        </li>;
      })}
    </ul> : <p className="ledger-empty">За этот период нет подходящих операций.</p>}
  </section>;
}

interface Drill {
  measure: Measure;
  label: string;
  segment?: Window;
  category?: string;
}

function Drilldown({ selection, request, currency, close }: {
  selection: Drill; request: URLSearchParams; currency: Currency; close: () => void;
}) {
  const query = useInfiniteQuery({
    queryKey: ['analytics', 'detail', selection.measure, request.toString()],
    initialPageParam: '',
    queryFn: ({ pageParam }) => api<Detail>(`/analytics/details/${selection.measure}?${request}${pageParam ? `&cursor=${encodeURIComponent(pageParam)}` : ''}`),
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  });
  const rows = query.data?.pages.flatMap(({ items }) => items) ?? [];
  return <section className="panel ledger-panel analytics-panel" id="analytics-detail" tabIndex={-1} ref={(node) => { node?.focus({ preventScroll: true }); }}>
    <div className="ledger-toolbar"><h2>Детализация · {selection.label}</h2><Button type="button" variant="outline" size="sm" onClick={close}>Закрыть</Button></div>
    {selection.segment && <p className="analytics-help">{span(selection.segment)}</p>}
    {query.isError ? <ErrorPanel label="Не удалось загрузить операции." retry={() => void query.refetch()} /> : query.isPending ? <Loading label="Загрузка операций…" /> :
      rows.length ? <ul className="analytics-breakdown">{rows.map((item) => <li key={item.id}>
        <div>
          <span><Link to={`/cash-flow?event=${item.id}`}>№ {item.id} · {eventLabels[item.type]}</Link>
            <small>{displayDate(item.date)}{item.description ? ` · ${item.description}` : ''}
              {item.reversal_of ? ` · сторно № ${item.reversal_of}` : ''}{item.replacement_of ? ` · замена № ${item.replacement_of}` : ''}</small>
          </span><strong>{money(item.contribution_minor, currency)}</strong>
        </div>
      </li>)}</ul> : <p className="ledger-empty">Нет операций, влияющих на этот показатель.</p>}
    {query.hasNextPage && <Button variant="outline" type="button" disabled={query.isFetchingNextPage} onClick={() => void query.fetchNextPage()}>Ещё операции</Button>}
  </section>;
}

export function ReportPage({ view }: { view: View }) {
  const { preferences: { theme } } = useOutletContext<PreferencesContext>();
  const [period, setPeriod] = useState<Period>(view === 'dashboard' ? 'all' : 'month');
  const [currencyCode, setCurrency] = useState('USD');
  const [start, setStart] = useState(() => localDate().slice(0, 7) + '-01');
  const [end, setEnd] = useState(localDate);
  const [account, setAccount] = useState('');
  const [category, setCategory] = useState('');
  const [kind, setKind] = useState('');
  const [basis, setBasis] = useState(view === 'cash-flow' ? 'accrual' : 'cash_received');
  const [detail, setDetail] = useState<Drill>();

  const reference = useQuery({ queryKey: ['ledger', 'reference'], queryFn: () => api<ReferenceData>('/ledger/reference') });
  const accounts = useQuery({ queryKey: ['ledger', 'accounts', 'filter'], queryFn: () => api<Snapshot>('/ledger/accounts'), enabled: view !== 'passive-income' });
  const categories = useQuery({ queryKey: ['analytics', 'categories'], queryFn: () => api<Category[]>('/analytics/categories') });
  const currency = reference.data?.currencies.find((item) => item.code === currencyCode);
  const catalog = categories.data ?? [];
  const customValid = period !== 'custom' || Boolean(start && end && start <= end && end <= localDate());
  const request = new URLSearchParams({ period, currency: currencyCode, basis });
  if (period === 'custom') { request.set('start', start); request.set('end', end); }
  if (account) request.set('account', account);
  if (category) request.set('category', category);
  if (kind) request.set('kind', kind);
  const query = useQuery({
    queryKey: ['analytics', view, request.toString()],
    queryFn: () => api<Report>(`/analytics/${view}?${request}`),
    enabled: customValid,
  });
  const report = query.data;
  const detailed = new URLSearchParams(request);
  if (detail?.category) { detailed.set('category', detail.category); detailed.set('category_scope', 'direct'); }
  if (detail?.segment) {
    detailed.set('period', 'custom');
    detailed.set('start', detail.segment.start);
    detailed.set('end', detail.segment.end);
  }
  if (detail?.measure === 'passive' && view === 'passive-income') detailed.set('basis', 'cash_received');

  function choose(selection: Drill) {
    setDetail(selection);
    requestAnimationFrame(() => document.getElementById('analytics-detail')?.scrollIntoView({ block: 'start' }));
  }

  function changed<T>(setter: (value: T) => void, value: T) {
    setDetail(undefined);
    setter(value);
  }

  const flow = view === 'cash-flow';
  const passive = view === 'passive-income';
  const comparisonKeys = passive ? ['passive_received'] : ['income', 'expense', 'cash_flow'];
  const title = passive ? 'Пассивный доход' : 'Доходы и расходы';
  const filterDescription = [
    basis === 'accrual' ? 'По начислению' : 'По кассе',
    accounts.data?.accounts.find((item) => item.id === account)?.name ?? 'Все счета',
    catalog.find((item) => item.code === category)?.name ?? 'Все категории',
    kind ? eventLabels[kind as keyof typeof eventLabels] : 'Все типы операций',
  ].join(' · ');
  const reload = () => { void reference.refetch(); void categories.refetch(); void accounts.refetch(); };

  return <div className="analytics-page" data-view={view}>
    {view !== 'dashboard' && <div className="page-heading"><div><h1>{title}</h1><p>Тестовая финансовая книга · проведённые операции</p></div></div>}
    {flow && <FinancialNav />}
    {reference.isError || categories.isError || accounts.isError ? <ErrorPanel label="Не удалось загрузить справочники." retry={reload} /> : <>
      <section aria-label="Фильтры аналитики" className="panel ledger-panel">
        <div className="ledger-fields">
          <label>Период<select value={period} onChange={(event) => changed(setPeriod, event.target.value as Period)}>
            {Object.entries(PERIODS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </select></label>
          {period === 'custom' && <>
            <label>От<input type="date" max={localDate()} value={start} onChange={(event) => changed(setStart, event.target.value)} /></label>
            <label>До включительно<input type="date" max={localDate()} value={end} onChange={(event) => changed(setEnd, event.target.value)} /></label>
          </>}
          <label>Валюта<select value={currencyCode} onChange={(event) => { changed(setCurrency, event.target.value); setAccount(''); }}>
            {(reference.data?.currencies ?? [{ code: 'USD', name: 'Доллар США', exponent: 2 }]).map((item) => <option value={item.code} key={item.code}>{currencyLabel(item)}</option>)}
          </select></label>
          {!passive && <label>Счёт<select value={account} onChange={(event) => changed(setAccount, event.target.value)}>
            <option value="">Все счета</option>
            {accounts.data?.accounts.filter((item) => item.currency_code === currencyCode).map((item) =>
              <option value={item.id} key={item.id}>{item.name}{item.archived_at ? ' · архив' : ''}</option>)}
          </select></label>}
          {flow && <>
            <label>Категория<select value={category} onChange={(event) => changed(setCategory, event.target.value)}>
              <option value="">Все категории</option>
              {catalog.map((item) => <option key={item.code} value={item.code}>{categoryLabel(item, catalog)}</option>)}
            </select></label>
            <label>Тип операции<select value={kind} onChange={(event) => changed(setKind, event.target.value)}>
              <option value="">Все типы</option>
              {Object.entries(eventLabels).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
            </select></label>
          </>}
          {!passive && <label>Основа доходов и расходов<select value={basis} onChange={(event) => changed(setBasis, event.target.value)}>
            <option value="accrual">По начислению</option><option value="cash_received">По кассе</option>
          </select></label>}
        </div>
        {report && <p className="analytics-help">{span(report.window)}{report.previous_window && ` · сравнение ${span(report.previous_window)}`}</p>}
        {report?.previous_window && !report.previous && <p className="analytics-help">Для сопоставимого предыдущего периода в книге недостаточно истории.</p>}
        {report?.mixed_currencies && <p className="analytics-warning" role="status">Счета ведутся в разных валютах. Общая оценка появится после подключения исторических курсов.</p>}
        {account && <p className="analytics-help">Потоки показывают долю счёта во внешних потоках книги. Комиссия относится к счёту списания, платежи по займу видны также в отчёте займа.</p>}
      </section>
      {!customValid ? <p className="action-error" role="alert">Укажите даты по порядку до сегодняшнего дня включительно.</p> :
        query.isError ? <ErrorPanel label="Не удалось рассчитать показатели." retry={() => void query.refetch()} /> :
        !currency || !report ? <Loading label="Загрузка аналитики…" /> :
        !report.has_accounts ? <section className="panel ledger-panel analytics-panel">
          <h2>В книге пока нет счетов</h2><p className="ledger-empty">Добавьте первый счёт и укажите его начальный остаток, чтобы получить обзор капитала.</p>
          <Button variant="outline" asChild><Link to="/accounts">Добавить первый счёт</Link></Button>
        </section> :
        <>
          {!report.has_events && <p className="analytics-warning">В выбранной валюте на конец периода нет проведённых операций.</p>}
          <Kpis
            names={passive ? ['passive_received', 'passive_share', 'passive_coverage'] : flow ? ['income', 'expense', 'cash_flow', 'savings_rate'] : ['net_worth', 'assets', 'liabilities', 'liquid_net_worth', 'income', 'expense', 'passive', 'savings_rate']}
            report={report} currency={currency} filterDescription={filterDescription}
            onDetail={(measure, label) => choose({ measure, label })} />
          {detail && <Drilldown key={detailed.toString() + detail.measure} selection={detail} request={detailed} currency={currency} close={() => setDetail(undefined)} />}
          {(flow || passive) && report.previous && report.previous_window && <section className="panel ledger-panel analytics-panel">
            <h2>Сравнение периодов</h2>
            <AnalyticsChart title="Сравнение с предыдущим периодом" theme={theme} currency={currency}
              labels={comparisonKeys.map((key) => key === 'cash_flow' ? 'Ден. поток' : definitions[key]!.label)}
              series={[
                { label: 'Выбранный период', values: comparisonKeys.map((key) => report.metrics[key]?.value ?? null) },
                { label: 'Предыдущий период', values: comparisonKeys.map((key) => report.previous?.[key]?.value ?? null) },
              ]}
              onPoint={(index, series) => {
                const key = comparisonKeys[index];
                const definition = key ? definitions[key] : undefined;
                if (definition?.detail) choose({ measure: definition.detail, label: definition.label, segment: series === 0 ? report.window : report.previous_window! });
              }} />
            <div className="analytics-comparison">
              {comparisonKeys.map((key) => <dl key={key}>
                <dt>{definitions[key]!.label}</dt>
                <dd>{money(report.metrics[key]!.value, currency)}</dd>
                <dd>Предыдущий период {money(report.previous?.[key]?.value ?? null, currency)}</dd>
                <dd>Изменение {money(report.change?.[key]?.value ?? null, currency)}</dd>
              </dl>)}
            </div>
          </section>}
          <div className="overview-grid">
            {view === 'dashboard' && <>
              <section className="panel ledger-panel analytics-panel"><h2>Динамика капитала</h2>
                <AnalyticsChart title="График капитала финансовой книги" theme={theme} currency={currency} windows={report.monthly}
                  series={[{ label: 'Чистый капитал', type: 'line', values: report.monthly.map(({ values }) => values.net_worth!.value) }]} />
              </section>
              <BreakdownPanel title="Структура активов" rows={report.asset_structure} currency={currency} />
            </>}
            {!passive && <section className="panel ledger-panel analytics-panel"><h2>Динамика доходов и расходов</h2>
              <AnalyticsChart title="График доходов и расходов финансовой книги" theme={theme} currency={currency} windows={report.monthly}
                series={[
                  { label: 'Доходы', values: report.monthly.map(({ values }) => values.income!.value) },
                  { label: 'Расходы', values: report.monthly.map(({ values }) => values.expense!.value) },
                ]} onPoint={(index, series) => choose({ measure: series === 0 ? 'income' : 'expense', label: series === 0 ? 'Доходы' : 'Расходы', segment: report.monthly[index] })} />
            </section>}
            {!flow && <section className="panel ledger-panel analytics-panel"><h2>Динамика пассивного дохода</h2>
              <AnalyticsChart title="График пассивного дохода финансовой книги" theme={theme} currency={currency} windows={report.monthly}
                series={[{ label: 'Пассивный доход', type: 'line', values: report.monthly.map(({ values }) => values.passive!.value) }]}
                onPoint={(index) => choose({ measure: 'passive', label: 'Пассивный доход', segment: report.monthly[index] })} />
            </section>}
            {flow && <section className="panel ledger-panel analytics-panel"><h2>Динамика нормы сбережений</h2>
              <AnalyticsChart title="График нормы сбережений" theme={theme} currency={currency} windows={report.monthly} rate
                series={[{ label: 'Норма сбережений', type: 'line', values: report.monthly.map(({ values }) => values.savings_rate!.value) }]} />
            </section>}
          </div>
          <details className="panel ledger-panel analytics-panel analytics-months">
            <summary>Значения графиков по месяцам</summary>
            <ul className="analytics-breakdown">{report.monthly.map((segment) => <li key={segment.start}>
              <div><strong>{formatLongMonth(segment.start)}</strong><div className="ledger-actions">
                {(passive ? ['passive'] : ['income', 'expense']).map((key) =>
                  <button className="analytics-link" key={key} type="button" onClick={() => choose({ measure: key as Measure, label: definitions[key]!.label, segment })}>
                    {definitions[key]!.label} {money(segment.values[key]?.value ?? null, currency)}
                  </button>)}
                {flow && <small>Сбережения {formatRate(segment.values.savings_rate?.value ?? null)}</small>}
                {view === 'dashboard' && <small>Капитал {money(segment.values.net_worth?.value ?? null, currency)}</small>}
              </div></div>
            </li>)}</ul>
          </details>
          {flow && <div className="overview-grid">
            <BreakdownPanel title="Структура доходов" rows={report.income_structure} currency={currency} labels={catalog}
              select={(item) => choose({ measure: 'income', label: item.name, category: item.code })} />
            <BreakdownPanel title="Расходы по категориям" rows={report.expense_structure} currency={currency} labels={catalog}
              select={(item) => choose({ measure: 'expense', label: item.name, category: item.code })} />
          </div>}
          {passive && <BreakdownPanel title="Источники пассивного дохода" rows={report.passive_sources} currency={currency} labels={catalog}
            select={(item) => choose({ measure: 'passive', label: item.name, category: item.code })} />}
          {view === 'dashboard' && <AccountBalances report={report} currency={currency} />}
          <details className="panel ledger-panel analytics-panel">
            <summary>Дополнительные показатели</summary>
            <Kpis
              names={passive ? ['passive_accrued'] : flow ? ['active_income', 'passive', 'other_income', 'unclassified_income', 'recurring_income', 'nonrecurring_income', 'unknown_recurrence_income', 'cfo', 'cfi', 'cff', 'free_cash_flow', 'savings_amount', 'fees'] : ['net_worth_change', 'net_worth_rate', 'liquid_asset_ratio', 'liabilities_change', 'principal_paid', 'interest_paid', 'debt_to_income', 'net_income_debt_burden', 'cash_flow', 'free_cash_flow']}
              report={report} currency={currency} filterDescription={filterDescription}
              onDetail={(measure, label) => choose({ measure, label })} />
          </details>
        </>}
    </>}
  </div>;
}

function AccountBalances({ report, currency }: { report: Report; currency: Currency }) {
  const starting = new Map(report.opening_accounts.map((row) => [row.id, row]));
  return <section className="panel ledger-panel analytics-panel">
    <h2>Остатки счетов</h2>
    <p className="analytics-help">Капитал на начало {money(report.opening.net_worth?.value ?? null, currency)} · на конец {money(report.metrics.net_worth?.value ?? null, currency)}</p>
    <ul className="analytics-breakdown">{report.accounts.map((row) => {
      const start = starting.get(row.id);
      return <li key={row.id}><div>
        <span>{row.name}{row.archived ? ' · архив' : ''}<small>{accountLabels[row.kind]}{row.opening_status === 'unknown' ? ' · начальный остаток неизвестен' : ''}</small></span>
        <span><small>На начало {money(start?.balance_minor ?? null, currency)}</small><strong>{money(row.balance_minor, currency)}</strong></span>
      </div></li>;
    })}</ul>
  </section>;
}
