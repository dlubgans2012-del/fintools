import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { SegmentedControl } from '../../components/SegmentedControl';
import { ValuationPanel } from '../fx/ValuationPanel';
import { ReportPage } from '../analytics/ReportPage';
import { CalendarDays } from 'lucide-react';
import { useOutletContext } from 'react-router-dom';
import { ErrorPanel, Loading } from '../../app/Status';
import { api } from '../../lib/api';
import type { PreferencesContext } from '../settings/preferences';
import { AllocationCard } from './AllocationCard';
import { CapitalCard } from './CapitalCard';
import { CashFlowCard, PassiveIncomeCard } from './FlowCards';
import { Metrics } from './Metrics';
import { GoalsCard, RisksCard } from './PlanningCards';
import { formatDate } from './format';
import type { DashboardData } from './types';

export function Dashboard() {
  const [mode, setMode] = useState<'demo' | 'ledger'>(() => localStorage.getItem('capital-atlas-overview') === 'ledger' ? 'ledger' : 'demo');
  const [currencyView, setCurrencyView] = useState<'native' | 'consolidated'>(() => localStorage.getItem('capital-atlas-fx-view') === 'consolidated' ? 'consolidated' : 'native');
  const control = <SegmentedControl label="Режим обзора" value={mode}
    items={[{ value: 'demo', label: 'Демонстрационная книга' }, { value: 'ledger', label: 'Финансовая книга' }]}
    onChange={(value) => { setMode(value); localStorage.setItem('capital-atlas-overview', value); }} />;
  return mode === 'demo' ? <DemoDashboard control={control} /> : <>
    <div className="page-heading overview-heading">
      <div><h1>Обзор капитала</h1><p>Финансовая книга · синтетические данные</p></div>
      {control}
    </div>
    <div className="fx-view">
      <SegmentedControl label="Валютное представление" value={currencyView}
        items={[{ value: 'native', label: 'По исходным валютам' }, { value: 'consolidated', label: 'В базовой валюте' }]}
        onChange={(value) => { setCurrencyView(value); localStorage.setItem('capital-atlas-fx-view', value); }} />
    </div>
    {currencyView === 'native' ? <ReportPage view="dashboard" /> : <ValuationPanel />}
  </>;
}

function DemoDashboard({ control }: { control: React.ReactNode }) {
  const { preferences, save, saving } = useOutletContext<PreferencesContext>();
  const period = preferences.capital_period;
  const query = useQuery({
    queryKey: ['dashboard', period],
    queryFn: () => api<DashboardData>(`/dashboard?period=${period}`),
    placeholderData: keepPreviousData,
    staleTime: Infinity,
  });
  if (query.isError) return <ErrorPanel label="Не удалось загрузить обзор капитала." retry={() => void query.refetch()} />;
  if (!query.data) return <Loading label="Загрузка демоданных…" />;
  const data = query.data;
  const assets = Number(data.metrics.find((metric) => metric.key === 'assets')?.value ?? 0);
  const theme = preferences.theme;

  return (
    <>
      <div className="page-heading overview-heading">
        <div>
          <h1>Обзор капитала</h1>
          <p>Активы, обязательства и денежные потоки</p>
        </div>
        <div className="overview-meta">
          {control}
          <span className="date-chip"><CalendarDays size={15} strokeWidth={1.7} aria-hidden /><time dateTime={data.as_of}>{formatDate(data.as_of)}</time></span>
          <span className="currency-chip" title="Базовая валюта">{data.currency}</span>
        </div>
      </div>

      <Metrics metrics={data.metrics} />
      <div className="overview-grid primary-row">
        <CapitalCard series={data.capital} selected={period} theme={theme} disabled={saving || query.isPlaceholderData} onChange={(capital_period) => save({ capital_period })} />
        <AllocationCard categories={data.asset_categories} currencies={data.asset_currencies} total={assets}
          view={preferences.allocation_view} theme={theme} disabled={saving} onChange={(allocation_view) => save({ allocation_view })} />
      </div>
      <div className="overview-grid">
        <CashFlowCard months={data.cash_flow} view={preferences.cash_flow_view} theme={theme} disabled={saving} onChange={(cash_flow_view) => save({ cash_flow_view })} />
        <PassiveIncomeCard months={data.cash_flow} sources={data.passive_sources}
          view={preferences.passive_view} theme={theme} disabled={saving} onChange={(passive_view) => save({ passive_view })} />
      </div>
      <div className="overview-grid planning-row">
        <GoalsCard goals={data.goals} />
        <RisksCard risks={data.risks} />
      </div>
    </>
  );
}
