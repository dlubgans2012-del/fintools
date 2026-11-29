import type { Period } from '../settings/preferences';

export type MetricKey = 'net_worth' | 'assets' | 'liabilities' | 'liquid' | 'income' | 'expenses' | 'passive' | 'savings';

export interface Metric {
  key: MetricKey;
  value: number | string;
  change: string;
  unit: 'usd_minor' | 'percent';
  change_unit: 'percent' | 'percentage_points';
}

export interface CapitalSeries {
  period: Period;
  start: string;
  end: string;
  change: number;
  change_percent: string;
  points: { date: string; value: number; interpolated: boolean }[];
}

export interface Share {
  key: string;
  label: string;
  amount: number;
  percent: string;
}

export interface CashMonth {
  date: string;
  income: number;
  expenses: number;
  passive_income: number;
}

export interface Goal {
  key: string;
  name: string;
  saved: number;
  target: number;
  date: string;
  progress: string;
}

export interface Risk {
  key: string;
  label: string;
  description: string;
}

export interface DashboardData {
  as_of: string;
  currency: 'USD';
  metrics: Metric[];
  capital: CapitalSeries;
  asset_categories: Share[];
  asset_currencies: Share[];
  cash_flow: CashMonth[];
  passive_sources: Share[];
  goals: Goal[];
  risks: Risk[];
}
