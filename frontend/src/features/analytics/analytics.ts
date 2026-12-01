import { api } from '../../lib/api';
import type { Currency, LedgerCategory } from '../ledger/ledger';

export type Source = 'active' | 'passive' | 'other' | 'unclassified';
export type View = 'dashboard' | 'cash-flow' | 'passive-income';
export type Measure = 'income' | 'expense' | 'passive' | 'cash_flow' | 'asset' | 'net_worth' | 'liability' | 'principal_paid' | 'interest_paid' | 'fees';
export type Period = 'month' | 'previous_month' | 'quarter' | 'year' | 'custom' | 'all';

export interface Category extends LedgerCategory {
  kind: 'expense' | 'income';
  income_source: Source | null;
}

export interface Metric {
  value: string | null;
  status: 'ok' | 'empty' | 'incomplete' | 'unavailable' | 'undefined' | 'provisional';
  known_subtotal: string | null;
  reason: string | null;
}

export interface Window {
  start: string;
  end: string;
}

export interface Breakdown {
  code: string;
  name: string;
  parent_code: string | null;
  archived: boolean;
  amount_minor: string;
  share: string | null;
}

export interface Balance {
  id: string;
  name: string;
  kind: 'bank' | 'cash' | 'liability';
  archived: boolean;
  opening_status: string;
  balance_minor: string;
}

export interface Report {
  window: Window;
  previous_window: Window | null;
  has_accounts: boolean;
  has_events: boolean;
  mixed_currencies: boolean;
  currencies: string[];
  opening: Record<string, Metric>;
  metrics: Record<string, Metric>;
  previous: Record<string, Metric> | null;
  change: Record<string, Metric> | null;
  accounts: Balance[];
  opening_accounts: Balance[];
  monthly: (Window & { values: Record<string, Metric> })[];
  income_structure: Breakdown[];
  expense_structure: Breakdown[];
  passive_sources: Breakdown[];
  asset_structure: Breakdown[];
}

export interface Detail {
  items: { id: number; date: string; type: import('../ledger/ledger').HistoryKind; description: string | null; contribution_minor: string; reversal_of: number | null; replacement_of: number | null }[];
  next_cursor: string | null;
}

export interface BudgetLine {
  category_code: string | null;
  name: string;
  archived: boolean;
  parent_code: string | null;
  planned_minor: string | null;
  actual_minor: string;
  variance_minor: string | null;
  remaining_minor: string | null;
  excess_minor: string | null;
  utilization: string | null;
}

export interface Budget {
  month: string;
  currency: string;
  as_of: string;
  has_plan: boolean;
  category_total_minor: string;
  unplanned_minor: string;
  overallocated_minor: string;
  total: BudgetLine;
  lines: BudgetLine[];
}

export interface BudgetHistory {
  month: string;
  currency: string;
  total_minor: string | null;
  category_count: number;
}

export const sources: Record<Source, string> = {
  active: 'Активный', passive: 'Пассивный', other: 'Другой', unclassified: 'Не классифицирован',
};

export function currencyLabel(currency: Currency) {
  return `${currency.code} · ${currency.name}`;
}

export function analyticsWrite<T>(path: string, method: 'POST' | 'PUT' | 'PATCH', body?: object) {
  return api<T>(`/analytics${path}`, {
    method,
    headers: { 'X-Capital-Atlas-Data': 'synthetic', 'Content-Type': 'application/json' },
    body: body ? JSON.stringify(body) : undefined,
  });
}

export function categoryLabel(category: LedgerCategory, catalog: LedgerCategory[]) {
  const parent = catalog.find((item) => item.code === category.parent_code);
  return `${parent ? `${parent.name} / ` : ''}${category.name}${category.archived_at ? ' · архив' : ''}`;
}

const percent = new Intl.NumberFormat('ru-RU', { style: 'percent', maximumFractionDigits: 2 });

export function formatRate(value: string | null) {
  return value === null ? '—' : percent.format(Number(value));
}
