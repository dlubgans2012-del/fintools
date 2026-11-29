import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../../lib/api';

export type Theme = 'dark' | 'light';
export type Period = '1m' | '3m' | '6m' | '1y' | '3y' | 'all';
export type AllocationView = 'categories' | 'currencies';
export type PassiveView = 'trend' | 'sources';
export type CashFlowView = 'chart' | 'table';

export interface Preferences {
  theme: Theme;
  sidebar_collapsed: boolean;
  capital_period: Period;
  allocation_view: AllocationView;
  passive_view: PassiveView;
  cash_flow_view: CashFlowView;
  base_currency: 'USD';
}

export type PreferencesPatch = Partial<Omit<Preferences, 'base_currency'>>;

const queryKey = ['preferences'] as const;

export function usePreferences() {
  const queryClient = useQueryClient();
  const query = useQuery({
    queryKey,
    queryFn: () => api<Preferences>('/settings'),
    staleTime: Infinity,
  });
  const mutation = useMutation({
    mutationFn: (patch: PreferencesPatch | null) => patch === null
      ? api<Preferences>('/settings/reset', { method: 'PUT' })
      : api<Preferences>('/settings', {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(patch),
      }),
    onSuccess: (preferences) => queryClient.setQueryData(queryKey, preferences),
  });

  return {
    query,
    save: mutation.mutate,
    reset: () => mutation.mutate(null),
    saving: mutation.isPending,
    saveError: mutation.isError,
  };
}

export interface PreferencesContext {
  preferences: Preferences;
  save: (patch: PreferencesPatch) => void;
  saving: boolean;
}
