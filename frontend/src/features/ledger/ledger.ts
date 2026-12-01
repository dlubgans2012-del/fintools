import { ApiError, api } from '../../lib/api';

export type Recurrence = 'recurring' | 'nonrecurring';
export type SalaryBasis = 'gross' | 'net_only';
export type AccountKind = 'bank' | 'cash' | 'liability';

export const accountLabels: Record<AccountKind, string> = {
  bank: 'Банковский счёт',
  cash: 'Наличный кошелёк',
  liability: 'Счёт обязательств',
};

export const eventLabels = {
  opening: 'Начальный остаток',
  salary: 'Зарплата',
  other_income: 'Прочий доход',
  expense: 'Расход',
  transfer: 'Перевод между счетами',
  exchange: 'Обмен валют',
  loan_draw: 'Получение кредита',
  loan_payment: 'Погашение кредита',
  interest_payment: 'Уплата процентов',
  interest_accrual: 'Начисление процентов',
  refund: 'Возврат расхода',
  reversal: 'Сторнирование',
};

export type HistoryKind = keyof typeof eventLabels;
export type EventKind = Exclude<HistoryKind, 'reversal'>;

export interface Currency {
  code: string;
  name: string;
  exponent: number;
  symbol?: string;
  active?: boolean;
}

export type IncomeSource = 'active' | 'passive' | 'other' | 'unclassified';

export interface LedgerCategory {
  code: string;
  name: string;
  parent_code: string | null;
  archived_at: string | null;
  income_source: IncomeSource | null;
}

export interface ReferenceData {
  base_currency: string;
  data_mode: 'synthetic';
  currencies: Currency[];
  expense_categories: LedgerCategory[];
  income_categories: LedgerCategory[];
}

export interface Account {
  id: string;
  name: string;
  kind: AccountKind;
  currency_code: string;
  archived_at: string | null;
  balance_minor: string;
  opening_status: 'unknown' | 'confirmed_zero' | 'posted';
  opening_date: string | null;
}

export interface Snapshot {
  as_of: string;
  accounts: Account[];
  balances: {
    currency_code: string;
    assets_minor: string;
    liabilities_minor: string;
    net_worth_minor: string;
    opening_balances_complete: boolean;
  }[];
}

export interface EventInput {
  type: EventKind;
  effective_date: string;
  amount_minor: string;
  account_id: string;
  related_account_id?: string | null;
  category_code?: string | null;
  fee_minor?: string | null;
  received_minor?: string | null;
  exchange_rate?: string | null;
  fee_account_id?: string | null;
  interest_minor?: string | null;
  tax_minor?: string | null;
  salary_basis?: SalaryBasis | null;
  recurrence?: Recurrence | null;
  from_accrual?: boolean | null;
  refund_of?: number | null;
  description?: string | null;
}

export interface EventSummary {
  id: number;
  type: HistoryKind;
  status: 'draft' | 'posted';
  effective_date: string;
  description: string | null;
  correction_reason: string | null;
  salary_basis: SalaryBasis | null;
  reversal_of: number | null;
  replacement_of: number | null;
  refund_of: number | null;
  reversed_by: number | null;
  replaced_by: number | null;
  account_name: string | null;
  related_account_name: string | null;
  currency_code: string | null;
  amount_minor: string | null;
  received_minor?: string;
  received_currency?: string;
}

export interface EventDetail extends EventSummary {
  actual_exchange_rate?: string;
  command: EventInput | null;
  recorded_at: string;
  posted_at: string | null;
  lines: {
    account_id: string;
    account_name: string;
    currency_code: string;
    line_no: number;
    amount_minor: string;
    role: string;
    category_code: string | null;
  }[];
}

export interface Correction {
  reversal: EventDetail;
  replacement: EventDetail;
}

export function write<T>(path: string, method: 'POST' | 'PUT', body?: object, key?: string) {
  const headers: Record<string, string> = { 'X-Capital-Atlas-Data': 'synthetic' };
  if (body) headers['Content-Type'] = 'application/json';
  if (key) headers['Idempotency-Key'] = key;
  return api<T>(`/ledger${path}`, { method, headers, body: body ? JSON.stringify(body) : undefined });
}

const errors: Record<string, string> = {
  invalid_input: 'Проверьте заполненные поля.',
  invalid_category: 'Выберите категорию, подходящую для этой операции.',
  salary_category_not_active: 'Выберите категорию активного дохода для зарплаты.',
  category_archived: 'Категория находится в архиве. Выберите действующую категорию.',
  invalid_category_parent: 'Выберите активную родительскую категорию того же типа.',
  category_source_mismatch: 'Укажите источник дохода для категории доходов.',
  overlapping_budget_categories: 'Установите план для родительской категории или для её подкатегорий.',
  invalid_budget_category: 'Выберите категорию расходов.',
  duplicate_budget_category: 'Для каждой категории можно задать один план за месяц.',
  negative_budget: 'Введите неотрицательную сумму плана.',
  previous_budget_missing: 'За предыдущий месяц нет плана в этой валюте.',
  budget_already_exists: 'На выбранный месяц уже есть план.',
  budget_history_read_only: 'Прошлые месяцы доступны для просмотра.',
  invalid_budget_month: 'Выберите существующий календарный месяц.',

  opening_exists: 'Для этого счёта уже записан начальный остаток. Исправьте исходную операцию в истории.',
  invalid_debt_history: 'После изменения один из платежей превысит долг на свою дату. Сначала исправьте связанные платежи.',
  invalid_amount: 'Проверьте сумму операции и дополнительные платежи.',
  invalid_minor_units: 'Введите сумму в допустимом формате.',
  int64_overflow: 'Сумма превышает допустимый предел.',
  invalid_currency: 'Выберите валюту из справочника.',
  exchange_requires_distinct_currencies: 'Для обмена выберите счета в разных валютах.',
  exchange_received_required: 'Введите положительную сумму зачисления.',
  exchange_rate_mismatch: 'Указанный курс не согласуется со списанием и зачислением после округления.',
  exchange_fee_required: 'Введите комиссию для отдельного счёта списания.',
  invalid_fx_rate: 'Введите положительное значение курса.',
  future_fx_rate: 'Выберите дату до сегодняшнего дня включительно.',
  fx_version_conflict: 'На эту дату уже есть версия курса. Откройте её для исправления.',
  fx_reverse_quote_exists: 'У этого источника уже есть обратная котировка на эту дату. Откройте обратную пару для исправления.',
  fx_downloads_disabled: 'Разрешите загрузку в настройках котировок.',
  fx_download_rate_limit: 'Поставщик недавно запрошен. Дайте текущему запросу завершиться и повторите.',
  fx_provider_unavailable: 'Поставщик недоступен. Сохранённые курсы и ручной ввод работают.',
  fx_provider_invalid: 'Поставщик вернул данные, которые не прошли проверку.',
  decimal_precision: 'Курс выходит за допустимую точность или диапазон.',
  currency_mismatch: 'Выберите счета в одной валюте.',
  distinct_accounts_required: 'Выберите два разных счёта.',
  future_effective_date: 'Будущую операцию можно сохранить как черновик и провести в день операции.',
  correction_account_change_unconfirmed: 'Подтвердите изменение счёта исходной операции.',
  correction_currency_change: 'Валюта замены должна совпадать с валютой исходной операции.',
  correction_after_archive: 'Выберите исходную дату или дату до архивирования счёта.',
  opening_zero_date_mismatch: 'Укажите дату подтверждённого начального нуля, чтобы исправить его.',
  gross_salary_tax_required: 'Укажите сумму удержаний. Если удержаний не было, введите 0.',
  net_salary_with_tax: 'Укажите удержания только для суммы до удержаний.',
  account_archived: 'Выбранный счёт находится в архиве.',
  account_not_found: 'Счёт не найден.',
  event_not_found: 'Операция не найдена.',
  event_already_reversed: 'Операция уже сторнирована.',
  event_already_replaced: 'Исправленная операция уже существует.',
  event_has_refunds: 'Сначала сторнируйте связанные возвраты.',
  principal_exceeds_debt: 'Сумма погашения превышает основной долг на эту дату.',
  interest_exceeds_accrual: 'Сумма превышает начисленные проценты на эту дату.',
  refund_exceeds_expense: 'Сумма больше доступного остатка для возврата.',
  invalid_refund_source: 'Выберите проведённый расход без сторно на эту дату.',
  invalid_date_range: 'Дата начала должна предшествовать верхней границе.',
};

export function errorMessage(error: unknown) {
  const message = error instanceof ApiError && error.code ? errors[error.code] : undefined;
  return message ?? 'Не удалось выполнить действие. Повторите попытку.';
}

const integerFormat = new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 0 });

export function formatMinor(value: string, exponent: number, currency?: string) {
  const minor = BigInt(value);
  const absolute = (minor < 0n ? -minor : minor).toString().padStart(exponent + 1, '0');
  const integer = exponent ? absolute.slice(0, -exponent) : absolute;
  const fraction = exponent ? `,${absolute.slice(-exponent)}` : '';
  return `${minor < 0n ? '−' : ''}${integerFormat.format(BigInt(integer))}${fraction}${currency ? ` ${currency}` : ''}`;
}

export function minorInput(value: string, exponent: number) {
  const amount = BigInt(value);
  const digits = (amount < 0n ? -amount : amount).toString().padStart(1 + exponent, '0');
  const unsigned = exponent ? `${digits.slice(0, -exponent)}.${digits.slice(-exponent)}` : digits;
  return `${amount < 0n ? '-' : ''}${unsigned}`;
}

export function parseAmount(value: string, currency: Currency) {
  const input = value.trim();
  if (!/^-?[0-9]{1,19}(?:[.,][0-9]{1,18})?$/.test(input)) throw new Error('Введите денежную сумму цифрами.');
  const [integer = '', fraction = ''] = input.replace(',', '.').split('.');
  if (fraction.length > currency.exponent) throw new Error(`Валюта ${currency.code} допускает знаков после запятой: ${currency.exponent}.`);
  const digits = integer.replace('-', '') + fraction.padEnd(currency.exponent, '0');
  const amount = BigInt(integer.startsWith('-') ? `-${digits}` : digits);
  if (amount > 9223372036854775807n || amount < -9223372036854775807n) {
    throw new Error('Сумма превышает допустимый предел.');
  }
  return amount.toString();
}

export function localDate() {
  const date = new Date();
  return [date.getFullYear(), date.getMonth() + 1, date.getDate()]
    .map((part) => String(part).padStart(2, '0')).join('-');
}

export function displayDate(value: string) {
  return value.split('-').reverse().join('.');
}
