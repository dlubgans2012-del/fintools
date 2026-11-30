import { SegmentedControl } from '../../components/SegmentedControl';
import { Card } from '../../components/ui/card';
import type { CashFlowView, PassiveView, Theme } from '../settings/preferences';
import { Chart } from './Chart';
import { HistoryTable } from './HistoryTable';
import { allocationColors, cashFlowOption, flowColors, passiveOption } from './chartOptions';
import { formatMoney, formatMonth, formatPercent } from './format';
import type { CashMonth, Share } from './types';

function CashFlowTable({ months }: { months: CashMonth[] }) {
  return (
    <div className="table-frame" tabIndex={0} role="region" aria-label="Прокручиваемая таблица денежных потоков">
      <table className="flow-table">
        <thead><tr><th scope="col">Месяц</th><th scope="col">Доходы</th><th scope="col">Расходы</th></tr></thead>
        <tbody>
          {[...months].reverse().map((month) => (
            <tr key={month.date}>
              <th scope="row"><time dateTime={month.date}>{formatMonth(month.date)}</time></th>
              <td>{formatMoney(month.income)}</td>
              <td>{formatMoney(month.expenses)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function CashFlowCard({ months, theme, view, disabled, onChange }: {
  months: CashMonth[];
  theme: Theme;
  view: CashFlowView;
  disabled: boolean;
  onChange: (view: CashFlowView) => void;
}) {
  const colors = flowColors(theme);
  return (
    <Card className="panel flow-panel">
      <div className="panel-heading">
        <div><h2>Денежные потоки</h2><p>Доходы и расходы за 12 месяцев</p></div>
        <SegmentedControl
          label="Представление денежных потоков"
          items={[{ value: 'chart', label: 'График' }, { value: 'table', label: 'Таблица' }]}
          value={view} disabled={disabled} onChange={onChange}
        />
      </div>
      {view === 'chart' ? (
        <>
          <ul className="chart-key">
            <li><i style={{ backgroundColor: colors.income }} aria-hidden />Доходы</li>
            <li><i style={{ backgroundColor: colors.expenses }} aria-hidden />Расходы</li>
          </ul>
          <Chart className="flow-chart" name="График доходов и расходов" option={cashFlowOption(months, theme)} />
        </>
      ) : <CashFlowTable months={months} />}
    </Card>
  );
}

export function PassiveIncomeCard({ months, sources, theme, view, disabled, onChange }: {
  months: CashMonth[];
  sources: Share[];
  theme: Theme;
  view: PassiveView;
  disabled: boolean;
  onChange: (view: PassiveView) => void;
}) {
  const latest = months.at(-1);
  return (
    <Card className="panel flow-panel passive-panel">
      <div className="panel-heading">
        <div><h2>Пассивный доход</h2><p>{view === 'trend' ? 'Поступления за 12 месяцев' : 'Распределение за последний месяц'}</p></div>
        <SegmentedControl
          label="Представление пассивного дохода"
          items={[{ value: 'trend', label: 'Динамика' }, { value: 'sources', label: 'Источники' }]}
          value={view} disabled={disabled} onChange={onChange}
        />
      </div>
      {view === 'trend' ? (
        <>
          {latest && <span className="passive-current">{formatMoney(latest.passive_income)} <small>за последний месяц</small></span>}
          <Chart className="flow-chart" name="График пассивного дохода" option={passiveOption(months, theme)} />
          <HistoryTable title="История пассивного дохода" monthly
            points={months.map((month) => ({ date: month.date, value: month.passive_income }))} />
        </>
      ) : (
        <ul className="source-list" aria-label="Источники пассивного дохода">
          {sources.map((item, index) => (
            <li key={item.key}>
              <div><span>{item.label}</span><span>{formatMoney(item.amount)} <small>· {formatPercent(item.percent)}</small></span></div>
              <div className="progress-track" aria-hidden><div style={{ width: `${item.percent}%`, backgroundColor: allocationColors[index] }} /></div>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
