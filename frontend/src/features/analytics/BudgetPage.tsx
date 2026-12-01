import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useState, type FormEvent } from 'react';
import { ErrorPanel, Loading } from '../../app/Status';
import { Button } from '../../components/ui/button';
import { api } from '../../lib/api';
import { formatLongMonth } from '../dashboard/format';
import { errorMessage, formatMinor, localDate, minorInput, parseAmount, type Currency, type ReferenceData } from '../ledger/ledger';
import { SyntheticMode, useSyntheticMode } from '../ledger/SyntheticMode';
import { analyticsWrite, categoryLabel, currencyLabel, formatRate, type Budget, type BudgetHistory, type BudgetLine, type Category } from './analytics';

function showAmount(value: string | null, currency: Currency) {
  return value === null ? '—' : formatMinor(value, currency.exponent, currency.code);
}

function PlanEditor({ budget, categories, currency, onSave, pending }: {
  budget: Budget; categories: Category[]; currency: Currency;
  onSave: (body: object) => void; pending: boolean;
}) {
  const [lines, setLines] = useState(() => budget.lines.filter(({ planned_minor }) => planned_minor !== null)
    .map((row) => ({ code: row.category_code!, amount: minorInput(row.planned_minor!, currency.exponent) })));
  const [error, setError] = useState('');
  const choices = categories.filter(({ kind }) => kind === 'expense');

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const total = (new FormData(event.currentTarget).get('total') ?? '').toString().trim();
    try {
      const result = {
        total_minor: total ? parseAmount(total, currency) : null,
        lines: lines.map((line) => ({ category_code: line.code, amount_minor: parseAmount(line.amount, currency) })),
      };
      setError('');
      onSave(result);
    } catch (error) {
      setError(error instanceof Error ? error.message : 'Проверьте сумму.');
    }
  }

  return <form onSubmit={submit} className="ledger-form">
    <h3>Редактирование плана</h3>
    <fieldset disabled={pending}>
      <div className="ledger-fields">
        <label>Общий план<input name="total" inputMode="decimal" defaultValue={budget.total.planned_minor === null ? '' : minorInput(budget.total.planned_minor, currency.exponent)} /></label>
      </div>
      {lines.map((line, index) => <div className="ledger-fields analytics-editor-row" key={index}>
        <label>Категория плана {index + 1}<select value={line.code} required onChange={(event) => {
          const code = event.target.value;
          setLines((prior) => prior.map((row, position) => position === index ? { ...row, code } : row));
        }}>
          <option value="">Выберите категорию</option>
          {choices.filter((choice) => !lines.some((row, position) => position !== index && row.code === choice.code))
            .map((choice) => <option value={choice.code} key={choice.code}>{categoryLabel(choice, choices)}</option>)}
        </select></label>
        <label>Сумма плана {index + 1}<input inputMode="decimal" required value={line.amount} onChange={(event) => {
          const amount = event.target.value;
          setLines((prior) => prior.map((row, position) => position === index ? { ...row, amount } : row));
        }} /></label>
        <Button variant="ghost" type="button" aria-label={`Убрать строку ${index + 1}`} onClick={() => setLines((prior) => prior.filter((_row, position) => position !== index))}>Убрать</Button>
      </div>)}
      <div className="ledger-actions">
        <Button variant="outline" type="button" disabled={lines.length >= choices.length} onClick={() => setLines((prior) => [...prior, { code: '', amount: '' }])}>Добавить строку</Button>
        <Button type="submit">Сохранить бюджет</Button>
      </div>
    </fieldset>
    {error && <p className="action-error" role="alert">{error}</p>}
  </form>;
}

function BudgetFact({ row, currency }: { row: BudgetLine; currency: Currency }) {
  const overspent = row.excess_minor !== null && BigInt(row.excess_minor) > 0n;
  const utilization = row.utilization === null ? null : Number(row.utilization);
  return <div className="budget-fact">
    <h3>{row.name}{row.archived ? ' · архив' : ''}</h3>
    <dl>{[
      ['План', showAmount(row.planned_minor, currency)],
      ['Факт', showAmount(row.actual_minor, currency)],
      ['Отклонение', showAmount(row.variance_minor, currency)],
      ['Остаток', showAmount(row.remaining_minor, currency)],
      ['Превышение', showAmount(row.excess_minor, currency)],
      ['Исполнение', formatRate(row.utilization)],
    ].map(([label, value]) => <div key={label}><dt>{label}</dt><dd className={label === 'Превышение' && overspent ? 'analytics-negative' : ''}>{value}</dd></div>)}</dl>
    {utilization !== null && <progress className={overspent ? 'over-budget' : ''} max={1} value={Math.min(1, Math.max(0, utilization))} aria-label={`Исполнение: ${row.name}`} />}
  </div>;
}

export function BudgetPage() {
  const current = localDate().slice(0, 7);
  const [month, setMonth] = useState(current);
  const [currencyCode, setCurrency] = useState('USD');
  const [editing, setEditing] = useState(false);
  const [status, setStatus] = useState('');
  const [failure, setFailure] = useState('');
  const [pending, setPending] = useState(false);
  const mode = useSyntheticMode();
  const client = useQueryClient();
  const valid = /^[0-9]{4}-(0[1-9]|1[0-2])$/.test(month) && !month.startsWith('0000');
  const path = `/budgets/${month}/${currencyCode}`;
  const key = ['analytics', 'budget', month, currencyCode];
  const query = useQuery({ queryKey: key, queryFn: () => api<Budget>(`/analytics${path}`), enabled: valid });
  const history = useQuery({ queryKey: ['analytics', 'budget-history'], queryFn: () => api<BudgetHistory[]>('/analytics/budgets') });
  const reference = useQuery({ queryKey: ['ledger', 'reference'], queryFn: () => api<ReferenceData>('/ledger/reference') });
  const categories = useQuery({ queryKey: ['analytics', 'categories'], queryFn: () => api<Category[]>('/analytics/categories') });
  const currency = reference.data?.currencies.find((item) => item.code === currencyCode);
  const shown = query.data;

  function select(period: string, code: string) {
    setMonth(period); setCurrency(code); setEditing(false); setStatus(''); setFailure('');
  }

  async function save(body?: object) {
    if (!mode.enabled || pending) return;
    setPending(true); setFailure(''); setStatus('');
    try {
      const result = await analyticsWrite<Budget>(body ? path : `${path}/copy-previous`, body ? 'PUT' : 'POST', body);
      client.setQueryData(key, result);
      void client.invalidateQueries({ queryKey: ['analytics', 'budget-history'] });
      setEditing(false);
      setStatus(body ? 'Бюджет сохранён.' : 'Скопирован план за предыдущий месяц.');
    } catch (error) {
      setFailure(errorMessage(error));
    } finally {
      setPending(false);
    }
  }

  return <div className="analytics-page">
    <div className="page-heading"><div><h1>Бюджет</h1><p>Ежемесячный план и расходы по кассе</p></div></div>
    <SyntheticMode {...mode} />
    <section className="panel ledger-panel analytics-panel">
      <div className="ledger-fields">
        <label>Месяц бюджета<input type="month" value={month} onChange={(event) => select(event.target.value, currencyCode)} disabled={pending} /></label>
        <label>Валюта бюджета<select value={currencyCode} onChange={(event) => select(month, event.target.value)} disabled={pending}>
          {reference.data?.currencies.map((item) => <option key={item.code} value={item.code}>{currencyLabel(item)}</option>)}
        </select></label>
      </div>
    </section>
    {!valid ? <p className="action-error" role="alert">Выберите месяц бюджета.</p> :
      query.isError || reference.isError || categories.isError ? <ErrorPanel label="Не удалось загрузить бюджет." retry={() => { void query.refetch(); void reference.refetch(); void categories.refetch(); }} /> :
      !shown || !currency || !categories.data ? <Loading label="Загрузка бюджета…" /> :
        <section className="panel ledger-panel analytics-panel">
          <div className="ledger-toolbar"><h2>План и факт · {formatLongMonth(month + '-01')}</h2>
            {month >= current && <div className="ledger-actions">
              <Button type="button" variant="outline" disabled={!mode.enabled || pending} onClick={() => setEditing(!editing)}>{editing ? 'Закрыть редактор' : shown.has_plan ? 'Изменить план' : 'Задать план'}</Button>
              {month > current && <p className="analytics-help">Месяц ещё не начался. Факт будет обновляться по мере проведения операций.</p>}
          {!shown.has_plan && <Button type="button" variant="outline" disabled={!mode.enabled || pending} onClick={() => void save()}>Скопировать предыдущий месяц</Button>}
            </div>}
          </div>
          {status && <p className="analytics-help" role="status">{status}</p>}
          {failure && <p className="action-error" role="alert">{failure}</p>}
          {editing && mode.enabled && <PlanEditor key={path} budget={shown} categories={categories.data} currency={currency} pending={pending} onSave={(body) => void save(body)} />}
          {month > current && <p className="analytics-help">Месяц ещё не начался. Факт будет обновляться по мере проведения операций.</p>}
          {!shown.has_plan && <p className="analytics-help">План на этот месяц не задан.</p>}
          {BigInt(shown.overallocated_minor) > 0n && <p className="analytics-warning" role="status">Планы по категориям превышают общий бюджет на {showAmount(shown.overallocated_minor, currency)}.</p>}
          <BudgetFact row={shown.total} currency={currency} />
          <p className="analytics-help">Планы по категориям {showAmount(shown.category_total_minor, currency)} · расходы вне категорий плана {showAmount(shown.unplanned_minor, currency)}</p>
          <div className="budget-lines">{shown.lines.map((row) => <BudgetFact row={row} currency={currency} key={row.category_code} />)}</div>
          <details className="analytics-method">
            <summary>Правила план-факта</summary>
            <p>Общий план задаётся независимо от планов по категориям. В факте учитываются проведённые кассовые расходы текущего месяца, включая комиссии, оплаченные проценты и возвраты. Расходы без плана также входят в общий факт.</p>
            <p>План родительской категории покрывает её подкатегории. В одном плане можно выбрать родителя или подкатегории. При нулевом плане процент недоступен, превышение рассчитывается по расходам. При отсутствии плана остаток, превышение и отклонение недоступны.</p>
            <p>Отклонение равно факту минус план. Исполнение отображается с округлением процентов до двух знаков. План и факт сравниваются только в выбранной валюте.</p>
          </details>
        </section>}
    <section className="panel ledger-panel analytics-panel">
      <h2>История бюджетов</h2>
      {history.isError ? <ErrorPanel label="Не удалось загрузить историю бюджетов." retry={() => void history.refetch()} /> :
        !history.data ? <Loading label="Загрузка истории…" /> :
        history.data.length ? <ul className="analytics-breakdown">{history.data.map((row) => <li key={row.month + row.currency}>
          <button type="button" disabled={pending} onClick={() => select(row.month, row.currency)}>
            <span>{formatLongMonth(row.month + '-01')} · {row.currency}</span>
            <strong>Строк категорий: {row.category_count}</strong>
          </button>
        </li>)}</ul> : <p className="ledger-empty">Сохранённых бюджетов пока нет.</p>}
    </section>
  </div>;
}
