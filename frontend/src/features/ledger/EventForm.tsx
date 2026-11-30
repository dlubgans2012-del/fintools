import { useEffect, useRef, useState, type FormEvent } from 'react';
import { Button } from '../../components/ui/button';
import {
  eventLabels, localDate, minorInput, parseAmount, write,
  type Account, type EventDetail, type EventInput, type EventKind, type ReferenceData, type Correction,
} from './ledger';
import { useSubmission } from './useSubmission';

const paired: EventKind[] = ['transfer', 'loan_draw', 'loan_payment', 'interest_payment'];
const eventChoices = Object.keys(eventLabels).filter((kind) => kind !== 'reversal') as EventKind[];

export function EventForm({ accounts, reference, enabled, initialAccount, correction, refund, onCancel, onSaved }: {
  accounts: Account[];
  reference: ReferenceData;
  enabled: boolean;
  initialAccount?: string;
  correction?: EventDetail;
  refund?: EventDetail;
  onCancel: () => void;
  onSaved: (event: EventDetail) => void;
}) {
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => { heading.current?.focus(); }, []);
  const initial = correction?.command;
  const [kind, setKind] = useState<EventKind>(initial?.type ?? (refund ? 'refund' : 'opening'));
  const [selectedId, setSelectedId] = useState(initial?.account_id ?? initialAccount ?? '');
  const [selectedRelatedId, setSelectedRelatedId] = useState(initial?.related_account_id ?? '');
  const submission = useSubmission();
  const active = accounts.filter((account) => !account.archived_at);
  const primary = active.filter((account) => {
    if (kind === 'opening') return true;
    if (kind === 'interest_accrual') return account.kind === 'liability';
    return account.kind !== 'liability' && (!refund || account.currency_code === refund.currency_code);
  });
  const selected = primary.find(({ id }) => id === selectedId) ?? primary[0];
  const related = active.filter((account) => account.id !== selected?.id && account.currency_code === selected?.currency_code &&
    (kind === 'transfer' ? account.kind !== 'liability' : account.kind === 'liability'));
  const selectedRelated = related.find(({ id }) => id === selectedRelatedId) ?? related[0];
  const currency = reference.currencies.find(({ code }) => code === selected?.currency_code);
  const initialCurrency = reference.currencies.find(({ code }) => code === correction?.currency_code);
  const amountValue = (value: string | undefined | null) => value && initialCurrency ? minorInput(value, initialCurrency.exponent) : '';

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selected || !currency || !enabled) return;
    const fields = new FormData(event.currentTarget);
    const draft = (event.nativeEvent as SubmitEvent).submitter?.getAttribute('value') === 'draft';
    const value = (key: string) => fields.get(key)?.toString() ?? '';

    try {
      const body: EventInput = {
        type: kind, effective_date: value('date'), account_id: selected.id,
        amount_minor: parseAmount(value('amount'), currency), description: value('description') || null,
      };
      if (paired.includes(kind)) body.related_account_id = selectedRelated?.id;
      if (kind === 'expense') body.category_code = value('category');
      if (kind === 'refund') body.refund_of = refund?.id ?? initial?.refund_of ?? Number(value('refund_of'));
      if (kind === 'transfer' && value('fee')) body.fee_minor = parseAmount(value('fee'), currency);
      if (kind === 'loan_payment' && value('interest')) body.interest_minor = parseAmount(value('interest'), currency);
      if (kind === 'salary' && value('tax')) body.tax_minor = parseAmount(value('tax'), currency);
      if (fields.has('from_accrual')) body.from_accrual = true;
      const path = correction ? `/events/${correction.id}/correction` : `/events?draft=${draft}`;
      void submission.submit(JSON.stringify([path, body]), (key) => write<EventDetail | Correction>(path, 'POST', body, key), (result) => {
        onSaved('replacement' in result ? result.replacement : result);
      });
    } catch (failure) {
      submission.setError(failure instanceof Error ? failure.message : 'Проверьте сумму операции.');
    }
  }

  return (
    <form onSubmit={save} className="ledger-form">
      <h3 ref={heading} tabIndex={-1}>{correction ? `Исправление операции № ${correction.id}` : refund ? `Возврат по расходу № ${refund.id}` : 'Новая операция'}</h3>
      <fieldset disabled={!enabled || submission.busy}>
        <div className="ledger-fields">
          <label>Тип операции<select value={kind} disabled={Boolean(refund)} onChange={(event) => { setKind(event.target.value as EventKind); submission.setError(''); }}>
            {eventChoices.map((type) => <option key={type} value={type}>{eventLabels[type]}</option>)}
          </select></label>
          <label>{kind === 'interest_accrual' ? 'Счёт обязательств' : kind === 'transfer' ? 'Со счёта' : 'Счёт'}
            <select value={selected?.id ?? ''} onChange={(event) => setSelectedId(event.target.value)} required>
              {!primary.length && <option value="">Нет подходящих счетов</option>}
              {primary.map(({ id, name, currency_code }) => <option key={id} value={id}>{name} · {currency_code}</option>)}
            </select>
          </label>
          {paired.includes(kind) && (
            <label>{kind === 'transfer' ? 'На счёт' : 'Счёт обязательств'}
              <select value={selectedRelated?.id ?? ''} onChange={(event) => setSelectedRelatedId(event.target.value)} required>
                {!related.length && <option value="">Нет подходящих счетов в этой валюте</option>}
                {related.map(({ id, name, currency_code }) => <option key={id} value={id}>{name} · {currency_code}</option>)}
              </select>
            </label>
          )}
          <label>Дата операции<input name="date" type="date" required defaultValue={initial?.effective_date ?? localDate()} /></label>
          <label>{kind === 'loan_payment' ? 'Основной долг' : kind === 'salary' ? 'Сумма до удержаний' : 'Сумма'}{currency ? ` · ${currency.code}` : ''}
            <input name="amount" inputMode="decimal" autoComplete="off" required maxLength={40} placeholder="0" defaultValue={amountValue(initial?.amount_minor)} />
          </label>
          {kind === 'expense' && <label>Категория<select name="category" defaultValue={initial?.category_code ?? ''} required>
            <option value="">Выберите категорию</option>
            {reference.expense_categories.map(({ code, name }) => <option key={code} value={code}>{name}</option>)}
          </select></label>}
          {kind === 'transfer' && <label>Комиссия<input name="fee" inputMode="decimal" maxLength={40} defaultValue={amountValue(initial?.fee_minor)} /></label>}
          {kind === 'loan_payment' && <label>Проценты<input name="interest" inputMode="decimal" maxLength={40} defaultValue={amountValue(initial?.interest_minor)} /></label>}
          {kind === 'salary' && <label>Удержанный налог<input name="tax" inputMode="decimal" maxLength={40} defaultValue={amountValue(initial?.tax_minor)} /></label>}
          {kind === 'refund' && !refund && !initial?.refund_of && <label>Номер расхода<input name="refund_of" type="number" min="1" required /></label>}
          <label>Примечание<input name="description" maxLength={250} defaultValue={initial?.description ?? ''} /></label>
        </div>
        {(kind === 'loan_payment' || kind === 'interest_payment') && (
          <label className="ledger-checkbox"><input type="checkbox" name="from_accrual" defaultChecked={initial?.from_accrual ?? false} />Проценты уже начислены</label>
        )}
        <div className="ledger-actions">
          <Button type="submit" disabled={!selected || (paired.includes(kind) && !selectedRelated)}>{correction ? 'Сохранить исправление' : 'Провести операцию'}</Button>
          {!correction && <Button type="submit" variant="outline" value="draft" disabled={!selected || (paired.includes(kind) && !selectedRelated)}>Сохранить черновик</Button>}
          <Button type="button" variant="ghost" onClick={onCancel}>Отмена</Button>
        </div>
      </fieldset>
      {submission.error && <p className="action-error" role="alert">{submission.error}</p>}
    </form>
  );
}
