import type { ReactNode } from 'react';
import { NavLink } from 'react-router-dom';

export function FinancialNav({ children }: { children?: ReactNode }) {
  return <nav className="ledger-nav analytics-nav" aria-label="Финансовая книга">
    <NavLink to="/accounts" end>Счета</NavLink>
    <NavLink to="/cash-flow" end>Операции</NavLink>
    <NavLink to="/cash-flow/analytics" end>Аналитика</NavLink>
    <NavLink to="/categories" end>Категории</NavLink>
    {children}
  </nav>;
}
