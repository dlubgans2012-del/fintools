import { ArrowDownRight, ArrowUpRight } from 'lucide-react';
import { SegmentedControl } from '../../components/SegmentedControl';
import { Card } from '../../components/ui/card';
import type { Period, Theme } from '../settings/preferences';
import { Chart } from './Chart';
import { HistoryTable } from './HistoryTable';
import { capitalOption } from './chartOptions';
import { formatChange, formatDate, formatMoney, formatMoneyChange } from './format';
import type { CapitalSeries } from './types';

export const periodOptions: readonly { value: Period; label: string; accessibleLabel: string }[] = [
  { value: '1m', label: '1М', accessibleLabel: '1М — 1 месяц' },
  { value: '3m', label: '3М', accessibleLabel: '3М — 3 месяца' },
  { value: '6m', label: '6М', accessibleLabel: '6М — 6 месяцев' },
  { value: '1y', label: '1Г', accessibleLabel: '1Г — 1 год' },
  { value: '3y', label: '3Г', accessibleLabel: '3Г — 3 года' },
  { value: 'all', label: 'Всё', accessibleLabel: 'Всё время' },
];

export function CapitalCard({ series, selected, theme, disabled, onChange }: {
  series: CapitalSeries;
  selected: Period;
  theme: Theme;
  disabled: boolean;
  onChange: (period: Period) => void;
}) {
  const change = series.change;
  const tone = change === 0 ? 'neutral' : change > 0 ? 'positive' : 'negative';
  return (
    <Card className="panel capital-panel">
      <div className="panel-heading capital-heading">
        <div>
          <h2>Динамика капитала</h2>
          <p>{series.points.some((point) => point.interpolated) ? 'Чистый капитал, USD · промежуточные точки рассчитаны' : 'Чистый капитал, USD'}</p>
        </div>
        <SegmentedControl label="Период динамики капитала" items={periodOptions} value={selected} disabled={disabled} onChange={onChange} />
      </div>
      <div className="capital-content" aria-busy={disabled && selected !== series.period}>
        <div className="capital-summary">
          <strong>{formatMoney(series.points.at(-1)?.value ?? 0)}</strong>
          <span className={`capital-delta ${tone}`}>
            {change > 0 && <ArrowUpRight size={15} aria-hidden />}
            {change < 0 && <ArrowDownRight size={15} aria-hidden />}
            {formatChange(series.change_percent)}
          </span>
          <span className="capital-summary-label">{formatMoneyChange(change)} за период</span>
        </div>
        <Chart className="capital-chart" name="График чистого капитала" option={capitalOption(series, theme)} />
        <div className="capital-footer">
          <span><i className="capital-key" aria-hidden />Чистый капитал</span>
          <span data-testid="capital-date-range">{formatDate(series.start)} — {formatDate(series.end)}</span>
        </div>
        <HistoryTable title="История капитала" points={series.points} />
      </div>
    </Card>
  );
}
