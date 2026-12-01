import { Box, MoveLeft } from 'lucide-react';
import { lazy, Suspense, useLayoutEffect, useRef } from 'react';
import { Link, Outlet, Route, Routes, useLocation } from 'react-router-dom';
import { Button } from '../components/ui/button';
import { Card } from '../components/ui/card';
import { TooltipProvider } from '../components/ui/tooltip';
import { SettingsPage } from '../features/settings/SettingsPage';
import { usePreferences, type PreferencesContext } from '../features/settings/preferences';
import { ApiError } from '../lib/api';
import { Header } from './Header';
import { Sidebar } from './Sidebar';
import { ErrorPanel, Loading } from './Status';
import { destinations, navigation, type Destination } from './navigation';

const Dashboard = lazy(() => import('../features/dashboard/Dashboard').then((module) => ({ default: module.Dashboard })));

const LedgerPage = lazy(() => import('../features/ledger/LedgerPage').then((module) => ({ default: module.LedgerPage })));

const ReportPage = lazy(() => import('../features/analytics/ReportPage').then((module) => ({ default: module.ReportPage })));
const BudgetPage = lazy(() => import('../features/analytics/BudgetPage').then((module) => ({ default: module.BudgetPage })));
const CategoriesPage = lazy(() => import('../features/analytics/CategoriesPage').then((module) => ({ default: module.CategoriesPage })));

const RatesPage = lazy(() => import('../features/fx/RatesPage').then((module) => ({ default: module.RatesPage })));

function Shell() {
  const { pathname } = useLocation();
  const priorPath = useRef(pathname);
  const main = useRef<HTMLElement>(null);
  const { query, save, reset, saving, saveError } = usePreferences();
  const currentPath = pathname.replace(/\/$/, '') || '/';
  const active = destinations.find((item) => item.path === currentPath);
  const label = active?.label ?? 'Страница не найдена';
  const theme = query.data?.theme ?? 'dark';
  const compact = query.data?.sidebar_collapsed ?? false;
  const invalidSettings = query.error instanceof ApiError && query.error.code === 'settings_invalid';

  useLayoutEffect(() => {
    if (priorPath.current !== pathname) {
      priorPath.current = pathname;
      main.current?.focus();
    }
  }, [pathname]);

  useLayoutEffect(() => {
    document.documentElement.dataset.theme = theme;
    document.title = `${label} · Capital Atlas`;
  }, [theme, label]);

  return (
    <TooltipProvider delayDuration={180}>
      <a className="skip-link" href="#main-content">К содержимому</a>
      <div className={`shell${compact ? ' shell-compact' : ''}`}>
        <Sidebar compact={compact} disabled={!query.data || saving} toggle={() => save({ sidebar_collapsed: !compact })} />
        <div className="workspace">
          <Header label={label} theme={theme} disabled={!query.data || saving} toggleTheme={() => save({ theme: theme === 'dark' ? 'light' : 'dark' })} />
          <main ref={main} className="main-content" id="main-content" tabIndex={-1}>
            {saveError && <p className="action-error" role="alert">Не удалось сохранить настройки. Повторите действие.</p>}
            {query.data ? (
              <Suspense fallback={<Loading label="Загрузка страницы…" />}>
                <Outlet context={{ preferences: query.data, save, saving } satisfies PreferencesContext} />
              </Suspense>
            ) : query.isError ? (
              <ErrorPanel
                label={invalidSettings ? 'Настройки повреждены. Можно восстановить значения по умолчанию.' : 'Не удалось загрузить настройки.'}
                retry={() => void query.refetch()}
                action={invalidSettings ? { label: 'Сбросить настройки', run: reset, disabled: saving } : undefined}
              />
            ) : (
              <Loading label="Загрузка настроек…" />
            )}
          </main>
        </div>
      </div>
    </TooltipProvider>
  );
}

function ModulePage({ item }: { item: Destination }) {
  return (
    <>
      <div className="page-heading"><h1>{item.label}</h1></div>
      <Card className="module-card">
        <span className="module-icon"><item.icon aria-hidden size={23} /></span>
        <h2>Будущий модуль</h2>
        <p>{item.description}</p>
        <Button variant="outline" asChild><Link to="/"><MoveLeft aria-hidden />Вернуться к обзору</Link></Button>
      </Card>
    </>
  );
}

function NotFoundPage() {
  return (
    <Card className="module-card">
      <span className="module-icon"><Box aria-hidden size={23} /></span>
      <h1>Страница не найдена</h1>
      <Button variant="outline" asChild><Link to="/"><MoveLeft aria-hidden />Вернуться к обзору</Link></Button>
    </Card>
  );
}

export function App() {
  return (
    <Routes>
      <Route element={<Shell />}>
        <Route index element={<Dashboard />} />
        <Route path="/accounts" element={<LedgerPage view="accounts" />} />
        <Route path="/cash-flow" element={<LedgerPage view="events" />} />
        <Route path="/cash-flow/analytics" element={<ReportPage key="cash-flow" view="cash-flow" />} />
        <Route path="/passive-income" element={<ReportPage key="passive-income" view="passive-income" />} />
        <Route path="/budget" element={<BudgetPage />} />
        <Route path="/fx-rates" element={<RatesPage />} />
        <Route path="/categories" element={<CategoriesPage />} />
        {navigation.flatMap((group) => group.items).filter((item) => item.description).map((item) => (
          <Route key={item.path} path={item.path} element={<ModulePage item={item} />} />
        ))}
        <Route path="/settings" element={<SettingsPage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  );
}
