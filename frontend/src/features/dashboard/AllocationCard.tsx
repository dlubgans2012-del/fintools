import { SegmentedControl } from '../../components/SegmentedControl';
import { Card } from '../../components/ui/card';
import type { AllocationView, Theme } from '../settings/preferences';
import { Chart } from './Chart';
import { allocationColors, allocationOption } from './chartOptions';
import { formatMoney, formatPercent } from './format';
import type { Share } from './types';

export function AllocationCard({ categories, currencies, total, theme, view, disabled, onChange }: {
  categories: Share[];
  currencies: Share[];
  total: number;
  theme: Theme;
  view: AllocationView;
  disabled: boolean;
  onChange: (view: AllocationView) => void;
}) {
  const shares = view === 'categories' ? categories : currencies;
  return (
    <Card className="panel allocation-panel">
      <div className="panel-heading allocation-heading">
        <h2>Структура активов</h2>
        <SegmentedControl
          label="Представление структуры активов"
          items={[{ value: 'categories', label: 'Активы' }, { value: 'currencies', label: 'Валюты' }]}
          value={view} disabled={disabled} onChange={onChange}
        />
      </div>
      <div className="donut">
        <Chart name={view === 'categories' ? 'Распределение активов по категориям' : 'Распределение активов по валютам'} option={allocationOption(shares, theme)} />
        <div className="donut-center"><span>Всего активов</span><strong>{formatMoney(total)}</strong></div>
      </div>
      <ul className="allocation-legend" aria-label={view === 'categories' ? 'Категории активов' : 'Валюты активов'}>
        {shares.map((share, index) => (
          <li key={share.key} title={formatMoney(share.amount)}>
            <span><i style={{ backgroundColor: allocationColors[index] }} aria-hidden />{share.label}</span>
            <span>{formatPercent(share.percent)}</span>
          </li>
        ))}
      </ul>
      {view === 'currencies' && <p className="allocation-note">Доли от оценки активов в USD.</p>}
    </Card>
  );
}
