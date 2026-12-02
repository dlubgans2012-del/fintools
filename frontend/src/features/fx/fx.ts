import { useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../../lib/api';
import type { ReferenceData } from '../ledger/ledger';

export interface PolicyInput {
  base_currency: string;
  max_age_days: number;
  provider: 'cbu' | 'cbr';
  allow_downloads: boolean;
}

export interface Policy extends PolicyInput {
  id: number;
  recorded_at: string;
}

interface QuoteSource {
  id: number;
  source_id: string;
  source_label: string;
  quote_type: 'manual' | 'reference';
  quality: 'user_provided' | 'source_validated';
  from_currency: string;
  to_currency: string;
  rate: string;
}

export interface Quote extends QuoteSource {
  rate_date: string;
  source_rate: string;
  source_unit: string;
  manual_reason: string | null;
  supersedes_id: number | null;
}

export interface Rate {
  rate: string | null;
  status: 'identity' | 'ok' | 'stale' | 'missing';
  age_days: number | null;
  kind: 'identity' | 'direct' | 'inverse' | 'cross' | null;
  origin: 'manual' | 'primary' | 'reserve' | null;
  quotes: (QuoteSource & { date: string })[];
}

export interface MissingPair {
  from_currency: string;
  to_currency: string;
  on: string;
  reason: string;
}

export interface Metric {
  value: string | null;
  known_subtotal: string | null;
  status: string;
  reason: string[];
}

type Metrics = Record<string, Metric>;

export interface CurrencyPosition {
  currency: string;
  assets_minor: string;
  liabilities_minor: string;
  net_minor: string;
  base_assets_minor: string | null;
  base_liabilities_minor: string | null;
  base_net_minor: string | null;
  asset_share: string | null;
  liability_share: string | null;
  unvalued_count: number;
}

export interface Valuation {
  currency: string;
  exponent: number;
  window: { start: string; end: string };
  known_at: string;
  method: string;
  policy_id: number;
  capital: Metrics;
  flows: Metrics;
  opening: Metrics;
  history: { start: string; end: string; capital: Metrics; flows: Metrics; structure: CurrencyPosition[] }[];
  structure: CurrencyPosition[];
  coverage: { positions: number; valued: number };
  accounts: {
    id: string;
    name: string;
    kind: string;
    currency: string;
    archived: boolean;
    native_minor: string;
    base_minor: string | null;
    known_base_minor: string | null;
    quote: Rate | null;
  }[];
  bridge: {
    status: string;
    change_minor: string | null;
    rounding_minor: string | null;
    calculation_residual: string | null;
    components: Record<string, string | null>;
  };
  missing_pairs: MissingPair[];
  stale_quotes: (Omit<MissingPair, 'reason'> & Rate)[];
  quote_ids: number[];
}

export const providers = { cbu: 'ЦБ Узбекистана', cbr: 'Банк России' } as const;

export function fxWrite<T>(path: string, method: 'POST' | 'PUT', body: object) {
  return api<T>(`/fx${path}`, {
    method, headers: { 'X-Capital-Atlas-Data': 'synthetic', 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  });
}

export function useFxCatalog() {
  const policy = useQuery({ queryKey: ['fx', 'settings'], queryFn: () => api<Policy>('/fx/settings') });
  const reference = useQuery({ queryKey: ['ledger', 'reference'], queryFn: () => api<ReferenceData>('/ledger/reference') });
  const client = useQueryClient();
  return { policy, reference, refresh: () => {
    void client.invalidateQueries({ queryKey: ['fx'] });
    void client.invalidateQueries({ queryKey: ['ledger', 'reference'] });
  } };
}
