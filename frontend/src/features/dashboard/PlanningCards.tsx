import { BriefcaseBusiness, Coins, GraduationCap, House, ShieldCheck, WalletCards } from 'lucide-react';
import { Card } from '../../components/ui/card';
import { formatDate, formatMoney, formatPercent } from './format';
import type { Goal, Risk } from './types';

const goalIcons = { reserve: WalletCards, property: House, education: GraduationCap };
const riskIcons = { concentration: BriefcaseBusiness, fx: Coins, liquidity: ShieldCheck };

export function GoalsCard({ goals }: { goals: Goal[] }) {
  return (
    <Card className="panel planning-panel">
      <div className="panel-heading"><div><h2>Финансовые цели</h2><p>Прогресс накоплений</p></div></div>
      <ul className="goal-list">
        {goals.map((goal) => {
          const Icon = goalIcons[goal.key as keyof typeof goalIcons] ?? WalletCards;
          const progress = Number(goal.progress);
          return (
            <li key={goal.key}>
              <span className="planning-icon"><Icon size={17} aria-hidden /></span>
              <div className="goal-content">
                <div className="goal-title"><strong>{goal.name}</strong><span>{formatPercent(progress)}</span></div>
                <progress max={100} value={progress} aria-label={goal.name} />
                <div className="goal-meta">
                  <span>{formatMoney(goal.saved)} из {formatMoney(goal.target)}</span>
                  <time dateTime={goal.date}>{formatDate(goal.date)}</time>
                </div>
              </div>
            </li>
          );
        })}
      </ul>
    </Card>
  );
}

export function RisksCard({ risks }: { risks: Risk[] }) {
  return (
    <Card className="panel planning-panel">
      <div className="panel-heading"><div><h2>Факторы риска</h2><p>Иллюстрации из демопортфеля</p></div></div>
      <ul className="risk-list">
        {risks.map((risk) => {
          const Icon = riskIcons[risk.key as keyof typeof riskIcons] ?? ShieldCheck;
          return (
            <li key={risk.key}>
              <span className="planning-icon"><Icon size={17} aria-hidden /></span>
              <div><strong>{risk.label}</strong><p>{risk.description}</p></div>
            </li>
          );
        })}
      </ul>
    </Card>
  );
}
