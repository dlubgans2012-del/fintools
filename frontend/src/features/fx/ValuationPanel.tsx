import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { Link, useOutletContext } from 'react-router-dom';
import { ErrorPanel, Loading } from '../../app/Status';
import { Button } from '../../components/ui/button';
import { api } from '../../lib/api';
import { AnalyticsChart } from '../analytics/AnalyticsChart';
import { formatRate, type Period } from '../analytics/analytics';
import { displayDate, errorMessage, eventLabels, formatMinor, localDate } from '../ledger/ledger';
import type { PreferencesContext } from '../settings/preferences';
import { RateEvidence } from './RatesPage';
import { fxWrite, useFxCatalog, type CurrencyPosition, type Metric, type Policy, type Valuation } from './fx';

const periods: Record<Period, string> = {
  all: 'Вся история', month: 'Текущий месяц', previous_month: 'Предыдущий месяц',
  quarter: 'Текущий квартал', year: 'Текущий год', custom: 'Свой период или одна дата',
};
const metrics = {
  net_worth: 'Чистый капитал', assets: 'Активы', liabilities: 'Обязательства',
  income: 'Доходы', active_income: 'Активный доход', passive: 'Пассивный доход',
  expense: 'Расходы', cash_flow: 'Чистый денежный поток', savings_rate: 'Норма сбережений',
};
const bridgeLabels: Record<string,string> = {
  operations: 'Операции', openings: 'Начальные остатки', execution: 'Условия обмена',
  fees: 'Комиссии', revaluation: 'Валютная переоценка',
};
const reasons: Record<string,string> = {
  missing_fx: 'Отсутствует валютный курс', stale_fx: 'Курс старше установленного предела',
  opening_balances_unknown: 'Неизвестны начальные остатки', no_accounts_at_date: 'На эту дату нет счетов',
  no_activity_scope: 'Нет данных за период', missing_gross_income: 'Неполные данные о доходе до удержаний',
  nonpositive_denominator: 'Нужен положительный знаменатель',
};

export function ValuationPanel() {
  const { preferences: { theme } } = useOutletContext<PreferencesContext>();
  const { policy, reference, refresh } = useFxCatalog();
  const [period, setPeriod] = useState<Period>('all');
  const [start, setStart] = useState(() => localDate().slice(0, 7) + '-01');
  const [end, setEnd] = useState(localDate);
  const [basis, setBasis] = useState('cash_received');
  const [mode, setMode] = useState('estimated');
  const [account, setAccount] = useState('');
  const [sourceCurrency, setSourceCurrency] = useState('');
  const [category, setCategory] = useState('');
  const [kind, setKind] = useState('');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const valid = period !== 'custom' || Boolean(start && end && start <= end && end <= localDate());
  const filters = new URLSearchParams({ period, basis, mode });
  if (period === 'custom') { filters.set('start', start); filters.set('end', end); }
  if (account) filters.set('account', account);
  if (sourceCurrency) filters.set('source_currency', sourceCurrency);
  if (category) filters.set('category', category);
  if (kind) filters.set('kind', kind);
  const result = useQuery({
    queryKey: ['fx', 'valuation', policy.data?.id, filters.toString()],
    queryFn: () => api<Valuation>(`/fx/valuation?${filters}`), enabled: valid && !!policy.data,
  });
  const currencies = reference.data?.currencies ?? [];
  const categories = [...reference.data?.expense_categories ?? [], ...reference.data?.income_categories ?? []];
  const data = result.data;
  const currency = currencies.find((item) => item.code === data?.currency);

  async function changeBase(code: string) {
    if (!policy.data || saving) return;
    setSaving(true); setError('');
    try {
      const { base_currency: _, provider, allow_downloads, max_age_days } = policy.data;
      await fxWrite<Policy>('/settings', 'PUT', { base_currency: code, provider, allow_downloads, max_age_days });
      refresh();
      await policy.refetch();
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setSaving(false);
    }
  }

  return <div className="analytics-page fx-page" data-view="dashboard">
    {error && <p className="action-error" role="alert">{error}</p>}
    {policy.isError || reference.isError ? <ErrorPanel label="Не удалось загрузить справочник валют." retry={refresh} /> :
      <section className="panel ledger-panel" aria-label="Фильтры валютной оценки">
        <div className="ledger-fields">
          <label>Базовая валюта<select value={policy.data?.base_currency ?? 'USD'} disabled={!policy.data || saving} onChange={(e) => void changeBase(e.target.value)}>
            {currencies.filter((item) => item.active !== false).map(({ code, name }) => <option key={code} value={code}>{code} · {name}</option>)}
          </select></label>
          <label>Период оценки<select value={period} onChange={(e) => setPeriod(e.target.value as Period)}>
            {Object.entries(periods).map(([code, label]) => <option key={code} value={code}>{label}</option>)}
          </select></label>
          {period === 'custom' && <><label>Начало оценки<input type="date" value={start} max={localDate()} onChange={(e) => setStart(e.target.value)} /></label>
            <label>Конец оценки<input type="date" value={end} max={localDate()} onChange={(e) => setEnd(e.target.value)} /></label></>}
          <label>Правило курса<select value={mode} onChange={(e) => setMode(e.target.value)}><option value="estimated">С предупреждением об устаревании</option>
            <option value="strict">Строго по сроку актуальности</option></select></label>
          <label>Основа потоков<select value={basis} onChange={(e) => setBasis(e.target.value)}><option value="cash_received">По кассе</option>
            <option value="accrual">По начислению</option></select></label>
        </div>
        <details className="analytics-method">
          <summary>Фильтры доходов и расходов</summary>
          <p className="analytics-help">Фильтры применяются к денежным потокам. Капитал и его переоценка учитывают все операции выбранных счетов.</p>
          <div className="ledger-fields">
            <label>Валюта операции<select value={sourceCurrency} onChange={(event) => setSourceCurrency(event.target.value)}>
              <option value="">Все валюты</option>
              {currencies.map(({ code, name }) => <option key={code} value={code}>{code} · {name}</option>)}
            </select></label>
            <label>Категория потока<select value={category} onChange={(event) => setCategory(event.target.value)}>
              <option value="">Все категории</option>
              {categories.map(({ code, name, archived_at }) => <option key={code} value={code}>{name}{archived_at && ' · архив'}</option>)}
            </select></label>
            <label>Тип потока<select value={kind} onChange={(event) => setKind(event.target.value)}>
              <option value="">Все типы</option>
              {Object.entries(eventLabels).map(([code, name]) => <option key={code} value={code}>{name}</option>)}
            </select></label>
          </div>
        </details>
        <p className="analytics-help"><Link to="/fx-rates">Валютные курсы и источники</Link>{data && ` · ${displayDate(data.window.start)} — ${displayDate(data.window.end)}`}</p>
      </section>}
    {!valid ? <p className="action-error" role="alert">Укажите корректный период до сегодняшнего дня включительно.</p> :
      result.isError ? <ErrorPanel label="Валютная оценка недоступна." retry={() => void result.refetch()} /> :
      !data || !currency ? <Loading label="Расчёт консолидированного капитала…" /> :
      !data.coverage.positions ? <section className="panel ledger-panel analytics-panel"><h2>На дату оценки нет счетов</h2>
        <p className="analytics-help"><Link to="/accounts">Перейти к счетам</Link></p></section> :
      <>
        <div className="analytics-kpis">
          {Object.entries(metrics).map(([key, label]) => {
            const metric = data.capital[key] ?? data.flows[key];
            if (!metric) return null;
            return <article className="metric-card" key={key}>
              <div className="metric-heading"><h2>{label}</h2></div>
              <MetricView keyName={key} metric={metric} show={(value) => formatMinor(value, currency.exponent, currency.code)} />
            </article>;
          })}
        </div>
        <div className="overview-grid">
          <section className="panel ledger-panel analytics-panel">
            <h2>Консолидированный капитал по датам</h2>
            <AnalyticsChart title="График капитала в базовой валюте" currency={currency} theme={theme} windows={data.history}
              series={[{ label: 'Чистый капитал', type: 'line', values: data.history.map((row) => row.capital.net_worth?.value ?? null) }]} />
          </section>
          <section className="panel ledger-panel analytics-panel">
            <h2>Валютная переоценка</h2>
            <p className="analytics-help">Изменение {show(data.bridge.change_minor, data)} · с учётом курса каждой даты движения.</p>
            {data.bridge.status === 'incomplete' && <p className="analytics-warning">Для сверки не хватает начальных остатков или курсов на даты движений.</p>}
            {data.bridge.status === 'stale' && <p className="analytics-warning">В сверке использованы устаревшие курсы.</p>}
            <dl className="fx-statement">{Object.entries(data.bridge.components).map(([key, value]) => <div key={key}><dt>{bridgeLabels[key]}</dt><dd>{show(value, data)}</dd></div>)}
              <div><dt>Расхождение отображаемого округления</dt><dd>{show(data.bridge.rounding_minor, data)}</dd></div>
              {data.bridge.calculation_residual && !/^[-]?0(?:\.0+)?$/.test(data.bridge.calculation_residual) && <div><dt>Остаток сверки до округления, в мин. ед.</dt><dd>{data.bridge.calculation_residual}</dd></div>}
            </dl>
          </section>
        </div>
        <section className="panel ledger-panel analytics-panel">
          <h2>Валютная структура капитала</h2>
          <p className="analytics-help">Оценено {data.coverage.valued} из {data.coverage.positions} счетов.</p>
          <CurrencyStructure rows={data.structure} data={data} />
          <details className="analytics-method"><summary>Структура по историческим датам</summary>
            {data.history.map((point) => <details className="analytics-method" key={point.end}><summary>{displayDate(point.end)} · {show(point.capital.net_worth?.value ?? null, data)}</summary><CurrencyStructure rows={point.structure} data={data} /></details>)}
          </details>
        </section>
        <section className="panel ledger-panel analytics-panel">
          <div className="ledger-toolbar"><h2>Оценка счетов</h2>{account && <Button type="button" variant="outline" onClick={() => setAccount('')}>Все счета</Button>}</div>
          <ul className="analytics-breakdown">{data.accounts.map((row) => {
            const native = currencies.find((item) => item.code === row.currency);
            return <li key={row.id}><div><div>{row.name}{row.archived ? ' · архив' : ''}
              <small>{formatMinor(row.native_minor, native?.exponent ?? 0, row.currency)}</small>
              {row.quote && <RateEvidence rate={row.quote} />}
              {!account && <button type="button" className="analytics-link" onClick={() => setAccount(row.id)}>История счёта</button>}
            </div><strong>{show(row.base_minor, data)}{row.base_minor === null && row.known_base_minor !== null && <small>Известная часть {show(row.known_base_minor, data)}</small>}</strong></div></li>;
          })}</ul>
        </section>
        {(data.missing_pairs.length > 0 || data.stale_quotes.length > 0) && <section className="panel ledger-panel analytics-panel">
          <h2>Качество валютной оценки</h2>
          {data.missing_pairs.length > 0 && <p className="analytics-warning">Часть оценок недоступна. Проверьте валютные пары и даты.</p>}
          <details className="analytics-method"><summary>Отсутствующие или устаревшие курсы</summary>
            <ul className="analytics-breakdown">{data.missing_pairs.map((p) => <li key={`missing-${p.from_currency}-${p.on}`}>
              {displayDate(p.on)} · {p.from_currency} → {p.to_currency} · {p.reason === 'stale' ? 'устарел' : 'нет курса'}
            </li>)}{data.stale_quotes.map((p) => <li key={`stale-${p.from_currency}-${p.on}`}>
              {displayDate(p.on)} · {p.from_currency} → {p.to_currency}<RateEvidence rate={p} />
            </li>)}</ul>
          </details>
        </section>}
        <p className="analytics-help">Методика {data.method} · политика № {data.policy_id} · версий курсов в расчёте {data.quote_ids.length}.</p>
      </>}
  </div>;
}

function show(value: string | null, data: Valuation) {
  return value === null ? '—' : formatMinor(value, data.exponent, data.currency);
}

function MetricView({ keyName, metric, show }: { keyName: string; metric: Metric; show: (value: string) => string }) {
  return <>
    <p className="metric-value" data-fx-metric={keyName}>{keyName === 'savings_rate' ? formatRate(metric.value) : metric.value === null ? '—' : show(metric.value)}</p>
    {metric.known_subtotal !== null && <p className="analytics-help">Известная часть {show(metric.known_subtotal)}</p>}
    {metric.status === 'stale' && <p className="analytics-help fx-stale">Есть устаревшие курсы</p>}
    {metric.reason.length > 0 && <p className="analytics-help">{metric.reason.map((code) => reasons[code] ?? code).join(' · ')}</p>}
  </>;
}

function CurrencyStructure({ rows, data }: { rows: CurrencyPosition[]; data: Valuation }) {
  return <ul className="fx-structure">{rows.map((row) => <li key={row.currency}>
    <strong>{row.currency}</strong>
    <dl className="fx-statement">
      <div><dt>Активы</dt><dd>{show(row.base_assets_minor, data)} · {formatRate(row.asset_share)}</dd></div>
      <div><dt>Обязательства</dt><dd>{show(row.base_liabilities_minor, data)} · {formatRate(row.liability_share)}</dd></div>
      <div><dt>Чистая позиция</dt><dd>{show(row.base_net_minor, data)}</dd></div>
    </dl>
    {row.unvalued_count > 0 && <small>Не оценено счетов {row.unvalued_count}</small>}
  </li>)}</ul>;
}
