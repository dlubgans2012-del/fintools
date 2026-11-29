import {
  ArrowDownLeft, ArrowDownRight, ArrowUpRight, CirclePercent, HandCoins, Landmark,
  Layers3, PiggyBank, Wallet, type LucideIcon,
} from 'lucide-react';
import { Card } from '../../components/ui/card';
import { formatChange, formatMoney, formatPercent } from './format';
import type { Metric, MetricKey } from './types';

const details: Record<MetricKey, { label: string; icon: LucideIcon; color: string; lowerIsBetter?: boolean }> = {
  net_worth: { label: 'Чистый капитал', icon: Layers3, color: 'blue' },
  assets: { label: 'Активы', icon: Landmark, color: 'violet' },
  liabilities: { label: 'Обязательства', icon: HandCoins, color: 'amber', lowerIsBetter: true },
  liquid: { label: 'Ликвидный капитал', icon: Wallet, color: 'cyan' },
  income: { label: 'Доход за месяц', icon: ArrowUpRight, color: 'green' },
  expenses: { label: 'Расходы за месяц', icon: ArrowDownLeft, color: 'rose', lowerIsBetter: true },
  passive: { label: 'Пассивный доход', icon: PiggyBank, color: 'violet' },
  savings: { label: 'Норма сбережений', icon: CirclePercent, color: 'cyan' },
};

export function Metrics({ metrics }: { metrics: Metric[] }) {
  return (
    <section className="metrics-grid" aria-label="Основные показатели">
      {metrics.map((metric) => {
        const { label, icon: Icon, color, lowerIsBetter } = details[metric.key];
        const change = Number(metric.change);
        const tone = change === 0 ? 'neutral' : (change < 0) === Boolean(lowerIsBetter) ? 'positive' : 'negative';
        return (
          <Card className={`metric-card${metric.key === 'net_worth' ? ' metric-primary' : ''}`} key={metric.key}>
            <div className="metric-heading">
              <h2>{label}</h2>
              <span className={`metric-icon tone-${color}`}><Icon size={16} strokeWidth={1.8} aria-hidden /></span>
            </div>
            <div className="metric-value">
              {metric.unit === 'usd_minor' ? formatMoney(Number(metric.value)) : formatPercent(metric.value)}
            </div>
            <div className="metric-comparison">
              <span className={`metric-delta ${tone}`}>
                {change > 0 && <ArrowUpRight size={13} aria-hidden />}
                {change < 0 && <ArrowDownRight size={13} aria-hidden />}
                {formatChange(change, metric.change_unit === 'percent' ? '%' : ' п. п.')}
              </span>
              <span className="metric-comparison-label">за месяц</span>
            </div>
          </Card>
        );
      })}
    </section>
  );
}
