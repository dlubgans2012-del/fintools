import { useEffect, useRef, useState, type FormEvent } from 'react';
import { Button } from '../../components/ui/button';
import {
  eventLabels, formatMinor, localDate, minorInput, parseAmount, write,
  type Account, type EventDetail, type EventInput, type EventKind, type ReferenceData, type Correction, type Recurrence, type SalaryBasis,
} from './ledger';
import { useSubmission } from './useSubmission';

const paired: EventKind[] = ['transfer', 'exchange', 'loan_draw', 'loan_payment', 'interest_payment'];
const eventChoices = Object.keys(eventLabels).filter((kind) => kind !== 'reversal') as EventKind[];

export interface ExchangePreview {
  from_currency: string;
  to_currency: string;
  actual_rate: string;
  effective_rate: string | null;
  fee_status: 'unknown' | 'none' | 'explicit';
  fee_currency: string | null;
  balances: { account_id: string; name: string; currency_code: string; before_minor: string; change_minor: string; after_minor: string }[];
}

export function ExchangeReview({ preview, reference }: { preview: ExchangePreview; reference: ReferenceData }) {
  return <section className="ledger-journal" aria-label="Предварительный просмотр обмена">
    <h3>Предварительный просмотр обмена</h3>
    <p>За 1 {preview.from_currency} · {preview.actual_rate.replace('.', ',')} {preview.to_currency}</p>
    {preview.effective_rate && <p>С учётом комиссии · {preview.effective_rate.replace('.', ',')} {preview.to_currency} за 1 {preview.from_currency}</p>}
    {preview.fee_status === 'unknown' && <p>Комиссия не указана. Курс с комиссией неизвестен.</p>}
    <ul>{preview.balances.map((row) => {
      const exponent = reference.currencies.find((item) => item.code === row.currency_code)!.exponent;
      const display = (value: string) => formatMinor(value, exponent, row.currency_code);
      return <li key={row.account_id}><span>{row.name}<small>{display(row.before_minor)} → {display(row.after_minor)}</small></span>
        <strong>{display(row.change_minor)}</strong></li>;
    })}</ul>
  </section>;
}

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
  const [feeId, setFeeId] = useState(initial?.fee_account_id ?? '');
  const [preview, setPreview] = useState<{ signature: string; result: ExchangePreview }>();
  const exchange = kind === 'exchange';
  const [salaryBasis, setSalaryBasis] = useState<SalaryBasis | ''>(
    initial && ['salary', 'other_income'].includes(initial.type) ? initial.salary_basis ?? (initial.tax_minor ? 'gross' : '') : 'net_only',
  );
  const submission = useSubmission();
  const income = kind === 'salary' || kind === 'other_income';
  const catalog = kind === 'expense' ? reference.expense_categories : reference.income_categories;
  const categoryChoices = kind === 'salary' ? catalog.filter(({ income_source }) => income_source === 'active') : catalog;
  const originalCategory = initial?.category_code ?? (initial?.type === 'salary' ? 'salary' : initial?.type === 'other_income' ? 'other' : '');
  const eligibleCategories = categoryChoices.filter(({ code, archived_at }) => !archived_at || (kind === initial?.type && code === originalCategory));
  const suggestedCategory = initial?.type === kind ? originalCategory : kind === 'salary' ? 'salary' : '';
  const defaultCategory = eligibleCategories.some(({ code }) => code === suggestedCategory) ? suggestedCategory : '';
  function eligible(account: Account, originalId?: string | null) {
    return !account.archived_at || (kind === initial?.type && account.id === originalId);
  }
  const primary = accounts.filter((account) => {
    if (!eligible(account, initial?.account_id) || (correction && account.currency_code !== correction.currency_code)) return false;
    if (kind === 'opening') return true;
    if (kind === 'interest_accrual') return account.kind === 'liability';
    return account.kind !== 'liability' && (!refund || account.currency_code === refund.currency_code);
  });
  const selected = primary.find(({ id }) => id === selectedId) ?? (correction ? undefined : primary[0]);
  const related = accounts.filter((account) => eligible(account, initial?.related_account_id)
    && account.id !== selected?.id && (exchange ? account.currency_code !== selected?.currency_code : account.currency_code === selected?.currency_code)
    && (kind === 'transfer' || exchange ? account.kind !== 'liability' : account.kind === 'liability'));
  const selectedRelated = related.find(({ id }) => id === selectedRelatedId) ?? (correction ? undefined : related[0]);
  const changesAccounts = Boolean(initial && (
    selected?.id !== initial.account_id ||
    (paired.includes(kind) ? selectedRelated?.id ?? null : null) !== (initial.related_account_id ?? null) ||
    (exchange ? feeId || null : null) !== (initial.fee_account_id ?? null)
  ));
  const currency = reference.currencies.find(({ code }) => code === selected?.currency_code);
  const initialCurrency = reference.currencies.find(({ code }) => code === correction?.currency_code);
  const amountValue = (value: string | undefined | null) => value && initialCurrency ? minorInput(value, initialCurrency.exponent) : '';

  const targetCurrency = reference.currencies.find(({ code }) => code === selectedRelated?.currency_code);
  const originalTarget = reference.currencies.find(({ code }) => code === correction?.received_currency);
  const feeAccounts = accounts.filter((item) => item.kind !== 'liability' && eligible(item, initial?.fee_account_id));
  const feeCurrency = reference.currencies.find(({ code }) => code === feeAccounts.find(({ id }) => id === feeId)?.currency_code) ?? currency;
  const originalFeeCurrency = reference.currencies.find(({ code }) => code === accounts.find(({ id }) => id === initial?.fee_account_id)?.currency_code) ?? initialCurrency;

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selected || !currency || !enabled) return;
    const fields = new FormData(event.currentTarget);
    const draft = (event.nativeEvent as SubmitEvent).submitter?.getAttribute('value') === 'draft';
    const value = (key: string) => fields.get(key)?.toString() ?? '';

    try {
      const body: EventInput & { correction_reason?: string; confirm_account_change?: boolean } = {
        type: kind, effective_date: value('date'), account_id: selected.id,
        amount_minor: parseAmount(value('amount'), currency), description: value('description') || null,
      };
      if (paired.includes(kind)) body.related_account_id = selectedRelated?.id;
      if (exchange && targetCurrency) {
        body.received_minor = parseAmount(value('received'), targetCurrency);
        body.exchange_rate = value('exchange_rate').trim().replace(',', '.') || undefined;
        if (value('fee') && feeCurrency) body.fee_minor = parseAmount(value('fee'), feeCurrency);
        if (feeId) body.fee_account_id = feeId;
      }
      if ((kind === 'expense' || income) && value('category')) body.category_code = value('category');
      if (kind === 'refund') body.refund_of = refund?.id ?? initial?.refund_of ?? Number(value('refund_of'));
      if (kind === 'transfer' && value('fee')) body.fee_minor = parseAmount(value('fee'), currency);
      if (kind === 'loan_payment' && value('interest')) body.interest_minor = parseAmount(value('interest'), currency);
      if (income && value('recurrence')) body.recurrence = value('recurrence') as Recurrence;
      if (income && salaryBasis) {
        body.salary_basis = salaryBasis;
        if (salaryBasis === 'gross') body.tax_minor = parseAmount(value('tax'), currency);
      }
      if (correction) {
        body.correction_reason = value('correction_reason').trim();
        if (changesAccounts) body.confirm_account_change = fields.has('confirm_account_change');
        if (!body.correction_reason) throw new Error('Укажите причину исправления.');
      }
      if (fields.has('from_accrual')) body.from_accrual = true;
      const path = correction ? `/events/${correction.id}/correction` : `/events?draft=${draft}`;
      const signature = JSON.stringify(body);
      if (exchange && !draft && preview?.signature !== signature) {
        const endpoint = correction ? `/exchange-preview/${correction.id}` : '/exchange-preview';
        void submission.submit(JSON.stringify([endpoint, body]), () => write<ExchangePreview>(endpoint, 'POST', body),
          (result) => setPreview({ signature, result }));
        return;
      }
      void submission.submit(JSON.stringify([path, body]), (key) => write<EventDetail | Correction>(path, 'POST', body, key), (result) => {
        onSaved('replacement' in result ? result.replacement : result);
      });
    } catch (failure) {
      submission.setError(failure instanceof Error ? failure.message : 'Проверьте сумму операции.');
    }
  }

  return (
    <form onSubmit={save} onChange={() => setPreview(undefined)} className="ledger-form">
      <h3 ref={heading} tabIndex={-1}>{correction ? `Исправление операции № ${correction.id}` : refund ? `Возврат по расходу № ${refund.id}` : 'Новая операция'}</h3>
      <fieldset disabled={!enabled || submission.busy}>
        <div className="ledger-fields">
          <label>Тип операции<select value={kind} disabled={Boolean(refund)} onChange={(event) => { setKind(event.target.value as EventKind); submission.setError(''); }}>
            {eventChoices.map((type) => <option key={type} value={type}>{eventLabels[type]}</option>)}
          </select></label>
          <label>{kind === 'interest_accrual' ? 'Счёт обязательств' : (kind === 'transfer' || exchange) ? 'Со счёта' : 'Счёт'}
            <select value={selected?.id ?? ''} onChange={(event) => setSelectedId(event.target.value)} required>
              {(correction || !primary.length) && <option value="">Выберите счёт</option>}
              {primary.map(({ id, name, currency_code, archived_at }) => <option key={id} value={id}>{name} · {currency_code}{archived_at && ' · В архиве'}</option>)}
            </select>
          </label>
          {paired.includes(kind) && (
            <label>{(kind === 'transfer' || exchange) ? 'На счёт' : 'Счёт обязательств'}
              <select value={selectedRelated?.id ?? ''} onChange={(event) => setSelectedRelatedId(event.target.value)} required>
                {(correction || !related.length) && <option value="">Выберите счёт в этой валюте</option>}
                {related.map(({ id, name, currency_code, archived_at }) => <option key={id} value={id}>{name} · {currency_code}{archived_at && ' · В архиве'}</option>)}
              </select>
            </label>
          )}
          <label>Дата операции<input name="date" type="date" required defaultValue={initial?.effective_date ?? localDate()} /></label>
          {income && (
            <label>Вид суммы<select required value={salaryBasis} onChange={(event) => setSalaryBasis(event.target.value as SalaryBasis)}>
              {salaryBasis === '' && <option value="">Укажите вид суммы</option>}
              <option value="net_only">Фактически получено</option>
              <option value="gross">До удержаний</option>
            </select></label>
          )}
          <label>{exchange ? 'Списывается' : kind === 'loan_payment' ? 'Основной долг' : income && salaryBasis === 'gross' ? 'Сумма до удержаний' : 'Сумма'}{currency ? ` · ${currency.code}` : ''}
            <input name="amount" inputMode="decimal" autoComplete="off" required maxLength={40} placeholder="0" defaultValue={amountValue(initial?.amount_minor)} />
          </label>
          {(kind === 'expense' || income) && <label>Категория<select key={kind} name="category" defaultValue={defaultCategory} required={kind !== 'other_income'}>
            <option value="">{kind === 'other_income' ? 'По умолчанию' : 'Выберите категорию'}</option>
            {eligibleCategories
              .map(({ code, name, parent_code, archived_at }) => <option key={code} value={code}>
                {parent_code ? `${catalog.find((item) => item.code === parent_code)?.name ?? ''} / ` : ''}{name}{archived_at ? ' · архив' : ''}
              </option>)}
          </select></label>}
          {income && <label>Регулярность<select name="recurrence" defaultValue={initial?.recurrence ?? ''}>
            <option value="">Не указана</option>
            <option value="recurring">Регулярный доход</option>
            <option value="nonrecurring">Нерегулярный доход</option>
          </select></label>}
          {exchange && <>
            <label>Зачисляется{targetCurrency ? ` · ${targetCurrency.code}` : ''}<input name="received" inputMode="decimal" required maxLength={40}
              defaultValue={initial?.received_minor && originalTarget ? minorInput(initial.received_minor, originalTarget.exponent) : ''} /></label>
            <label>Курс из выписки, если указан<input name="exchange_rate" inputMode="decimal" maxLength={58} defaultValue={initial?.exchange_rate ?? ''} /></label>
            <label>Счёт комиссии<select value={feeId} onChange={(event) => setFeeId(event.target.value)}>
              <option value="">Со счёта списания</option>
              {feeAccounts.map((item) => <option key={item.id} value={item.id}>{item.name} · {item.currency_code}</option>)}
            </select></label>
            <label>Комиссия{feeCurrency ? ` · ${feeCurrency.code}` : ''}<input name="fee" inputMode="decimal" maxLength={40} placeholder="Неизвестна"
              defaultValue={initial?.fee_minor && originalFeeCurrency ? minorInput(initial.fee_minor, originalFeeCurrency.exponent) : ''} /></label>
          </>}
          {kind === 'transfer' && <label>Комиссия<input name="fee" inputMode="decimal" maxLength={40} defaultValue={amountValue(initial?.fee_minor)} /></label>}
          {kind === 'loan_payment' && <label>Проценты<input name="interest" inputMode="decimal" maxLength={40} defaultValue={amountValue(initial?.interest_minor)} /></label>}
          {income && salaryBasis === 'gross' && <label>Удержанный налог<input name="tax" inputMode="decimal" maxLength={40} required defaultValue={amountValue(initial?.tax_minor)} /></label>}
          {correction && <label>Причина исправления<input name="correction_reason" maxLength={250} required /></label>}
          {kind === 'refund' && !refund && !initial?.refund_of && <label>Номер расхода<input name="refund_of" type="number" min="1" required /></label>}
          <label>Примечание<input name="description" maxLength={250} defaultValue={initial?.description ?? ''} /></label>
        </div>
        {exchange && <p className="analytics-help">Введите суммы обмена без отдельно списанной комиссии. Если известны только итоговые суммы из выписки, оставьте комиссию пустой.</p>}
        {changesAccounts && (
          <label className="ledger-checkbox" key={`${selected?.id}/${selectedRelated?.id}/${feeId}/${kind}`}>
            <input type="checkbox" name="confirm_account_change" required />Подтверждаю изменение счёта исходной операции
          </label>
        )}
        {(kind === 'loan_payment' || kind === 'interest_payment') && (
          <label className="ledger-checkbox"><input type="checkbox" name="from_accrual" defaultChecked={initial?.from_accrual ?? false} />Проценты уже начислены</label>
        )}
        {exchange && preview && <ExchangeReview preview={preview.result} reference={reference} />}
        <div className="ledger-actions">
          <Button type="submit" disabled={!selected || (paired.includes(kind) && !selectedRelated)}>{exchange ? preview ? 'Подтвердить обмен' : 'Предварительный просмотр' : correction ? 'Сохранить исправление' : 'Провести операцию'}</Button>
          {!correction && <Button type="submit" variant="outline" value="draft" disabled={!selected || (paired.includes(kind) && !selectedRelated)}>Сохранить черновик</Button>}
          <Button type="button" variant="ghost" onClick={onCancel}>Отмена</Button>
        </div>
      </fieldset>
      {submission.error && <p className="action-error" role="alert">{submission.error}</p>}
    </form>
  );
}
