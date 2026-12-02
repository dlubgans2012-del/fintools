import { ArrowDownLeft, ArrowLeftRight, ChevronRight, ListPlus } from 'lucide-react';
import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { api } from '../../lib/api';
import { Button } from '../../components/ui/button';
import { ErrorPanel, Loading } from '../../app/Status';
import { EventForm, ExchangeReview, type ExchangePreview } from './EventForm';
import {
  displayDate, eventLabels, formatMinor, write,
  type Account, type EventDetail, type EventSummary, type ReferenceData,
} from './ledger';
import { useSubmission } from './useSubmission';

const pageSize = 30;
const journalRoles: Record<string, string> = {
  opening: 'Начальный остаток',
  operating_income: 'Доход',
  operating_expense: 'Расход',
  tax: 'Налог',
  refund: 'Возврат',
  fx_exchange: 'Обмен валют',
  own_transfer: 'Внутренний перевод',
  fee: 'Комиссия',
  debt_draw: 'Получение кредита',
  principal_repayment: 'Погашение основного долга',
  interest_accrual: 'Начисление процентов',
  interest_payment: 'Уплата процентов',
  interest_settlement: 'Расчёт по начисленным процентам',
};

function amountLabel({ type, salary_basis }: EventSummary) {
  if (type === 'salary') {
    if (salary_basis === 'gross') return 'До удержаний';
    if (salary_basis === 'net_only') return 'Фактически получено';
    return 'Вид суммы не указан';
  }
  if (type === 'loan_payment') return 'Основной долг';
  if (type === 'exchange') return 'Списано';
  return 'Сумма';
}

function Detail({ event, reference, enabled, select, onCorrect, onRefund, refresh }: {
  event: EventDetail;
  reference: ReferenceData;
  enabled: boolean;
  select: (id: number) => void;
  onCorrect: () => void;
  onRefund: () => void;
  refresh: () => void;
}) {
  const [confirming, setConfirming] = useState(false);
  const [draftPreview, setDraftPreview] = useState<ExchangePreview>();
  const [reason, setReason] = useState('');
  const submission = useSubmission();
  const actionsAllowed = enabled && !submission.busy;
  const displayAmount = (amount: string, code: string) => formatMinor(amount, reference.currencies.find((currency) => currency.code === code)!.exponent, code);

  return (
    <section className="panel ledger-panel ledger-detail" aria-labelledby="event-detail-title">
      <div className="ledger-toolbar">
        <h2 id="event-detail-title">{eventLabels[event.type]} № {event.id}</h2>
        <span className="ledger-tag">{event.status === 'draft' ? 'Черновик' : event.reversed_by ? 'Сторнирована' : 'Проведена'}</span>
      </div>
      <dl className="ledger-detail-info">
        <div><dt>Дата</dt><dd>{displayDate(event.effective_date)}</dd></div>
        {event.account_name && <div><dt>{(event.type === 'transfer' || event.type === 'exchange') ? 'Со счёта' : 'Счёт'}</dt><dd>{event.account_name}</dd></div>}
        {event.related_account_name && <div><dt>{(event.type === 'transfer' || event.type === 'exchange') ? 'На счёт' : 'Счёт обязательств'}</dt><dd>{event.related_account_name}</dd></div>}
        {event.currency_code && event.amount_minor !== null && <div><dt>{amountLabel(event)}</dt><dd>{displayAmount(event.amount_minor, event.currency_code)}</dd></div>}
        {event.received_currency && event.received_minor && <div><dt>Получено</dt><dd>{displayAmount(event.received_minor, event.received_currency)}</dd></div>}
        {event.actual_exchange_rate && <div><dt>Фактический курс</dt><dd>{event.actual_exchange_rate.replace('.', ',')} {event.received_currency} за 1 {event.currency_code}</dd></div>}
        {event.correction_reason && <div><dt>Причина исправления</dt><dd>{event.correction_reason}</dd></div>}
        {event.description && <div><dt>Примечание</dt><dd>{event.description}</dd></div>}
      </dl>
      <div className="ledger-actions">
        {([
          [event.reversal_of, 'Исходная операция'], [event.reversed_by, 'Сторно'],
          [event.replacement_of, 'Исправленная запись для'], [event.replaced_by, 'Исправление'],
          [event.refund_of, 'Исходный расход'],
        ] as const).map(([id, label]) => id != null &&
          <Button key={label} size="sm" variant="outline" onClick={() => select(id)}>{label} № {id}</Button>
        )}
      </div>
      {event.status === 'posted' && (
        <details className="ledger-journal">
          <summary>Сформированные проводки</summary>
          <ul>
            {event.lines.map((line) => (
              <li key={line.line_no}>
                <span><span>{line.account_name}</span><small>{journalRoles[line.role] ?? line.role}</small></span>
                <span className="ledger-amount">{displayAmount(line.amount_minor, line.currency_code)}</span>
              </li>
            ))}
          </ul>
        </details>
      )}
      {event.status === 'draft' && draftPreview && <ExchangeReview preview={draftPreview} reference={reference} />}
      <div className="ledger-actions">
        {event.status === 'draft' && <Button disabled={!actionsAllowed} onClick={() => {
          if (event.type === 'exchange' && event.command && !draftPreview) {
            const command = event.command;
            void submission.submit(`preview-${event.id}`, () => write<ExchangePreview>('/exchange-preview', 'POST', command), setDraftPreview);
          } else {
            void submission.submit(`post-${event.id}`, () => write<EventDetail>(`/events/${event.id}/post`, 'PUT'), refresh);
          }
        }}>{event.type === 'exchange' ? draftPreview ? 'Подтвердить обмен' : 'Предварительный просмотр' : 'Провести черновик'}</Button>}
        {event.status === 'posted' && event.type !== 'reversal' && !event.replaced_by && (
          <>
            <Button variant="outline" disabled={!actionsAllowed} onClick={onCorrect}>Исправить операцию</Button>
            {!event.reversed_by && <Button variant="ghost" disabled={!actionsAllowed} onClick={() => setConfirming(!confirming)}>Сторнировать</Button>}
            {event.type === 'expense' && !event.reversed_by && <Button variant="ghost" disabled={!actionsAllowed} onClick={onRefund}>Записать возврат</Button>}
          </>
        )}
      </div>
      {confirming && !event.reversed_by && (
        <div className="ledger-actions ledger-confirm">
          <p>Остатки изменятся обратными проводками на дату исходной операции.</p>
          <label className="ledger-fields">Причина сторно<input value={reason} maxLength={250} onChange={(event) => setReason(event.target.value)} /></label>
          <Button variant="outline" disabled={!actionsAllowed || !reason.trim()} onClick={() => {
            const body = { correction_reason: reason.trim() };
            void submission.submit(JSON.stringify([event.id, body]), (key) => write<EventDetail>(`/events/${event.id}/reversal`, 'POST', body, key), (result) => {
              setConfirming(false);
              refresh();
              select(result.id);
            });
          }}>Подтвердить сторно</Button>
        </div>
      )}
      {submission.error && <p className="action-error" role="alert">{submission.error}</p>}
    </section>
  );
}

export function EventHistory({ accounts, reference, enabled, refresh }: {
  accounts: Account[]; reference: ReferenceData; enabled: boolean; refresh: () => void;
}) {
  const [filters, setFilters] = useSearchParams();
  const [editor, setEditor] = useState<{ mode: 'new' | 'correct' | 'refund'; event?: EventDetail }>();
  const accountFilter = filters.get('account') ?? '';
  const selected = Number(filters.get('event')) || 0;
  const offset = Number(filters.get('offset')) || 0;
  const request = new URLSearchParams({ limit: String(pageSize + 1), offset: String(offset) });
  for (const [key, value] of [['account_id', accountFilter], ['start', filters.get('start')], ['end_exclusive', filters.get('end')], ['type', filters.get('type')]]) {
    if (value) request.set(key!, value);
  }
  const history = useQuery({
    queryKey: ['ledger', 'history', request.toString()],
    queryFn: () => api<EventSummary[]>(`/ledger/events?${request}`),
  });
  const detail = useQuery({
    queryKey: ['ledger', 'detail', selected],
    queryFn: () => api<EventDetail>(`/ledger/events/${selected}`),
    enabled: selected > 0,
  });

  function change(key: string, value: string) {
    setFilters((current) => {
      const next = new URLSearchParams(current);
      if (value) next.set(key, value); else next.delete(key);
      if (key !== 'offset' && key !== 'event') next.delete('offset');
      return next;
    });
  }

  return (
    <>
      <section className="panel ledger-panel" aria-labelledby="history-title">
        <div className="ledger-toolbar">
          <h2 id="history-title">История операций</h2>
          <Button disabled={!enabled || !accounts.some(({ archived_at }) => !archived_at)} onClick={() => setEditor({ mode: 'new' })}>
            <ListPlus aria-hidden />Добавить операцию
          </Button>
        </div>
        {!accounts.some(({ archived_at }) => !archived_at) && <p className="ledger-empty">Добавьте активный счёт в разделе <Link to="/accounts">«Счета»</Link>, чтобы записать операцию.</p>}
        {editor && (
          <EventForm
            key={`${editor.mode}-${editor.event?.id ?? ''}`} accounts={accounts} reference={reference}
            enabled={enabled} initialAccount={accountFilter}
            correction={editor.mode === 'correct' ? editor.event : undefined}
            refund={editor.mode === 'refund' ? editor.event : undefined}
            onCancel={() => setEditor(undefined)}
            onSaved={(saved) => { setEditor(undefined); refresh(); change('event', String(saved.id)); }}
          />
        )}
        <div className="ledger-fields ledger-filters">
          <label>Фильтр по счёту<select value={accountFilter} onChange={(event) => change('account', event.target.value)}>
            <option value="">Все счета</option>
            {accounts.map(({ id, name }) => <option key={id} value={id}>{name}</option>)}
          </select></label>
          <label>Тип в истории<select value={filters.get('type') ?? ''} onChange={(event) => change('type', event.target.value)}>
            <option value="">Все операции</option>
            {Object.entries(eventLabels).map(([kind, label]) => <option key={kind} value={kind}>{label}</option>)}
          </select></label>
          <label>С даты<input type="date" value={filters.get('start') ?? ''} onChange={(event) => change('start', event.target.value)} /></label>
          <label>До даты, не включая<input type="date" value={filters.get('end') ?? ''} onChange={(event) => change('end', event.target.value)} /></label>
        </div>
        {history.isPending && <Loading label="Загрузка операций…" />}
        {history.isError && <ErrorPanel label="Не удалось загрузить операции. Проверьте даты фильтра." retry={() => void history.refetch()} />}
        {history.data?.length === 0 && <p className="ledger-empty">В этом периоде нет подходящих операций.</p>}
        {!!history.data?.length && (
          <ul className="ledger-list">
            {history.data.slice(0, pageSize).map((event) => {
              const currency = reference.currencies.find(({ code }) => code === event.currency_code);
              const Icon = event.type === 'transfer' || event.type === 'reversal' ? ArrowLeftRight : ArrowDownLeft;
              return (
                <li key={event.id}>
                  <button className="ledger-event" type="button" aria-expanded={selected === event.id} onClick={() => change('event', selected === event.id ? '' : String(event.id))}>
                    <span className="ledger-icon"><Icon size={18} aria-hidden /></span>
                    <span className="ledger-item-name">
                      <strong>{eventLabels[event.type]}</strong>
                      <small>{displayDate(event.effective_date)}{event.account_name && ` · ${event.account_name}`}{event.status === 'draft' ? ' · Черновик' : event.reversed_by ? ' · Сторнирована' : ''}</small>
                    </span>
                    {currency && event.amount_minor !== null && <span className="ledger-amount">{formatMinor(event.amount_minor, currency.exponent, currency.code)}
                      {amountLabel(event) !== 'Сумма' && <small>{amountLabel(event)}</small>}
                    </span>}
                    <ChevronRight size={17} aria-hidden />
                  </button>
                </li>
              );
            })}
          </ul>
        )}
        {(offset > 0 || (history.data?.length ?? 0) > pageSize) && <div className="ledger-actions">
          <Button variant="outline" disabled={offset <= 0} onClick={() => change('offset', String(offset - pageSize))}>Предыдущие</Button>
          <Button variant="outline" disabled={(history.data?.length ?? 0) <= pageSize} onClick={() => change('offset', String(offset + pageSize))}>Следующие</Button>
        </div>}
      </section>
      {selected > 0 && (detail.data ? (
        <Detail key={detail.data.id} event={detail.data} reference={reference} enabled={enabled}
          onCorrect={() => setEditor({ mode: 'correct', event: detail.data })}
          onRefund={() => setEditor({ mode: 'refund', event: detail.data })}
          select={(id) => change('event', String(id))} refresh={refresh} />
      ) : detail.isError ? <ErrorPanel label="Не удалось загрузить детали." retry={() => void detail.refetch()} /> :
        <Loading label="Загрузка деталей…" />)}
    </>
  );
}
