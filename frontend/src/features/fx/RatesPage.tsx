import { useQuery } from '@tanstack/react-query';
import { useState, type FormEvent } from 'react';
import { ErrorPanel, Loading } from '../../app/Status';
import { Button } from '../../components/ui/button';
import { api } from '../../lib/api';
import { currencyLabel } from '../analytics/analytics';
import { displayDate, errorMessage, localDate } from '../ledger/ledger';
import { SyntheticMode, useSyntheticMode } from '../ledger/SyntheticMode';
import { fxWrite, providers, useFxCatalog, type Policy, type PolicyInput, type Quote, type Rate } from './fx';

const originLabels = { manual: 'ручной', primary: 'основной источник', reserve: 'резервный источник' };

export function RateEvidence({ rate }: { rate: Rate }) {
  if (rate.status === 'identity') return <span>1 · совпадающие валюты</span>;
  if (!rate.quotes.length) return <span>Подходящего курса нет</span>;
  return <div className="fx-evidence">
    <strong>{rate.rate?.replace('.', ',') ?? '—'}</strong>
    {rate.status === 'stale' && <span className="fx-stale"> · устарел, {rate.age_days} дн.</span>}
    {rate.kind === 'cross' && <span> · кросс</span>}
    {rate.kind === 'inverse' && <span> · обратный</span>}
    {rate.quotes.map((quote) => <small key={quote.id}>
      {quote.source_label} · {displayDate(quote.date)} · № {quote.id}{rate.origin && ` · ${originLabels[rate.origin]}`}
    </small>)}
  </div>;
}

export function RatesPage() {
  const mode = useSyntheticMode();
  const { policy, reference, refresh } = useFxCatalog();
  const [from, setFrom] = useState('EUR');
  const [to, setTo] = useState('USD');
  const [on, setOn] = useState(localDate);
  const [edit, setEdit] = useState<Quote | 'new'>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [status, setStatus] = useState('');
  const valid = Boolean(on && on <= localDate());
  const pair = new URLSearchParams({ from_currency: from, to_currency: to });
  const ratePath = `/fx/rate?${pair}&on=${on}`;
  const quotePath = `/fx/quotes?${pair}`;
  const rate = useQuery({ queryKey: ['fx', ratePath], queryFn: () => api<Rate>(ratePath), enabled: valid });
  const quotes = useQuery({ queryKey: ['fx', quotePath], queryFn: () => api<Quote[]>(quotePath) });
  const superseded = new Set(quotes.data?.flatMap((quote) => quote.supersedes_id ?? []));

  async function action(run: () => Promise<unknown>, success: string, close = false) {
    setBusy(true); setError(''); setStatus('');
    try {
      await run();
      refresh();
      setStatus(success);
      if (close) setEdit(undefined);
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setBusy(false);
    }
  }

  function changeFilter(setter: (value: string) => void, value: string) {
    setter(value);
    setEdit(undefined);
    setError('');
    setStatus('');
  }

  function saveQuote(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const prior = edit !== 'new' ? edit : undefined;
    void action(() => fxWrite('/quotes', 'POST', {
      from_currency: prior?.from_currency ?? from, to_currency: prior?.to_currency ?? to, rate_date: prior?.rate_date ?? on,
      rate: String(data.get('rate')).trim().replace(',', '.'), source_unit: String(data.get('unit')).trim().replace(',', '.'),
      source_label: data.get('source'), manual_reason: data.get('reason'), supersedes_id: prior?.id ?? null,
    }), prior ? 'Новая версия курса сохранена.' : 'Курс сохранён.', true);
  }

  const currencies = reference.data?.currencies ?? [];
  const options = currencies.map((item) => <option key={item.code} value={item.code}>{currencyLabel(item)}</option>);
  const prior = edit !== 'new' ? edit : undefined;

  return <div className="analytics-page fx-page">
    <div className="page-heading"><div><h1>Валютные курсы</h1><p>Исторические котировки и источники оценки</p></div></div>
    <SyntheticMode {...mode} />
    {error && <p className="action-error" role="alert">{error}</p>}
    {status && <p className="analytics-help" role="status">{status}</p>}
    {policy.data && reference.data ? <SettingsForm key={policy.data.id} policy={policy.data} enabled={mode.enabled && !busy}
      save={(input) => void action(() => fxWrite('/settings', 'PUT', input), 'Настройки валютной книги сохранены.')}
      options={options} /> : policy.isError || reference.isError ? <ErrorPanel label="Не удалось загрузить настройки валют." retry={() => { void policy.refetch(); void reference.refetch(); }} /> : <Loading label="Загрузка настроек валют…" />}
    <section className="panel ledger-panel analytics-panel">
      <div className="ledger-fields">
        <label>Исходная валюта<select value={from} onChange={(e) => changeFilter(setFrom, e.target.value)}>{options}</select></label>
        <label>Целевая валюта<select value={to} onChange={(e) => changeFilter(setTo, e.target.value)}>{options}</select></label>
        <label>Дата оценки<input type="date" max={localDate()} value={on} onChange={(e) => changeFilter(setOn, e.target.value)} /></label>
      </div>
      <div className="ledger-actions fx-actions">
        <Button type="button" variant="outline" disabled={!valid || from === to || !mode.enabled || busy} onClick={() => setEdit('new')}>Добавить ручной курс</Button>
        <Button type="button" variant="outline" disabled={!valid || !mode.enabled || busy || !policy.data?.allow_downloads}
          onClick={() => void action(() => fxWrite('/downloads', 'POST', { on }), 'Курсы основного источника обновлены.')}>Загрузить основной источник</Button>
        <Button type="button" variant="outline" disabled={!valid || !mode.enabled || busy || !policy.data?.allow_downloads}
          onClick={() => void action(() => fxWrite('/downloads', 'POST', { on, provider: policy.data?.provider === 'cbr' ? 'cbu' : 'cbr' }), 'Курсы резервного источника обновлены.')}>Загрузить резервный источник</Button>
      </div>
      {valid && <div className="fx-quote-current">
        <h2>Курс для оценки {from} → {to}</h2>
        {rate.data ? <RateEvidence rate={rate.data} /> : rate.isError ? <ErrorPanel label="Не удалось подобрать курс." retry={() => void rate.refetch()} /> : <Loading label="Подбор курса…" />}
      </div>}
      {edit && <form className="ledger-form" onSubmit={saveQuote} key={prior?.id ?? 'new'}>
        <h3>{prior ? `Исправление курса № ${prior.id}` : 'Ручная котировка'} · {from} → {to} · {displayDate(prior?.rate_date ?? on)}</h3>
        <fieldset disabled={busy || !mode.enabled}>
          <div className="ledger-fields">
            <label>Курс в {to}<input name="rate" inputMode="decimal" maxLength={58} required defaultValue={prior?.source_rate} /></label>
            <label>Номинал в {from}<input name="unit" inputMode="decimal" maxLength={58} required defaultValue={prior?.source_unit ?? '1'} /></label>
            <label>Источник курса<input name="source" required maxLength={120} defaultValue={prior?.source_label} readOnly={Boolean(prior)} /></label>
            <label>Основание<input name="reason" required maxLength={250} /></label>
          </div>
          <div className="ledger-actions"><Button type="submit">Сохранить курс</Button>
            <Button type="button" variant="ghost" onClick={() => setEdit(undefined)}>Отмена</Button></div>
        </fieldset>
      </form>}
    </section>
    <section className="panel ledger-panel analytics-panel">
      <h2>История котировок</h2>
      {quotes.isError ? <ErrorPanel label="Не удалось получить историю." retry={() => void quotes.refetch()} /> :
        !quotes.data ? <Loading label="Загрузка котировок…" /> :
        quotes.data.length ? <ul className="analytics-breakdown">{quotes.data.map((quote) => <li key={quote.id}><div>
          <span>{displayDate(quote.rate_date)} · {quote.from_currency} → {quote.to_currency}
            <small>{quote.source_label} · версия № {quote.id}{superseded.has(quote.id) ? ' · заменена' : ''}</small>
            <small>{quote.quality === 'user_provided' ? 'Ручной ввод' : 'Загружен из официального источника'}</small>
            {quote.manual_reason && <small>{quote.manual_reason}</small>}
          </span>
          <strong>{quote.rate.replace('.', ',')}</strong>
          {quote.quote_type === 'manual' && !superseded.has(quote.id) && <Button type="button" size="sm" variant="outline"
            disabled={!mode.enabled || busy} onClick={() => { setEdit(quote); window.scrollTo({ top: 0, behavior: 'auto' }); }}>Исправить курс</Button>}
        </div></li>)}</ul> : <p className="ledger-empty">Для пары пока нет прямых котировок. Оценка может использовать обратный курс или кросс.</p>}
    </section>
  </div>;
}

function SettingsForm({ policy, enabled, save, options }: {
  policy: Policy; enabled: boolean; save: (input: PolicyInput) => void; options: React.ReactNode[];
}) {
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    save({
      base_currency: String(values.get('base')), max_age_days: Number(values.get('age')),
      provider: values.get('provider') === 'cbr' ? 'cbr' : 'cbu', allow_downloads: values.has('downloads'),
    });
  }
  return <form className="panel ledger-panel analytics-panel" onSubmit={submit}>
    <div className="ledger-fields">
      <label>Базовая валюта книги<select defaultValue={policy.base_currency} name="base" disabled={!enabled}>{options}</select></label>
      <label>Максимальный возраст курса, дней<input type="number" name="age" min="0" max="90" defaultValue={policy.max_age_days} required disabled={!enabled} /></label>
      <label>Основной источник<select name="provider" defaultValue={policy.provider} disabled={!enabled}>
        {Object.entries(providers).map(([code, label]) => <option key={code} value={code}>{label}</option>)}
      </select></label>
    </div>
    <label className="ledger-checkbox fx-actions"><input type="checkbox" name="downloads" defaultChecked={policy.allow_downloads} disabled={!enabled} />Разрешить запросы к поставщикам котировок</label>
    <p className="analytics-help">При загрузке поставщик получает дату. Локальные котировки используются без сети.</p>
    <Button className="fx-actions" type="submit" disabled={!enabled}>Сохранить настройки валют</Button>
  </form>;
}
