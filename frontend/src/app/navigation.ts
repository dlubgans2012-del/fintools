import {
  ArrowLeftRight, Banknote, Bot, Calculator, ListTree, ReceiptText, ChartNoAxesCombined, Coins, CreditCard, Landmark,
  LayoutDashboard, Settings, Shield, Target, Wallet,
  type LucideIcon,
} from 'lucide-react';

export interface Destination {
  path: string;
  label: string;
  icon: LucideIcon;
  description?: string;
}

export const navigation: { label: string; items: Destination[] }[] = [
  {
    label: 'Капитал',
    items: [
      { path: '/', label: 'Обзор', icon: LayoutDashboard },
      { path: '/assets', label: 'Активы', icon: Wallet, description: 'Здесь появится реестр активов с историей оценок.' },
      { path: '/liabilities', label: 'Обязательства', icon: CreditCard, description: 'Здесь появится учёт долгов, ставок и сроков погашения.' },
      { path: '/accounts', label: 'Счета', icon: Landmark },
      { path: '/fx-rates', label: 'Валютные курсы', icon: Banknote },
      { path: '/cash-flow', label: 'Доходы и расходы', icon: ArrowLeftRight },
    ],
  },
  {
    label: 'Планирование',
    items: [
      { path: '/budget', label: 'Бюджет', icon: ReceiptText },
      { path: '/investments', label: 'Инвестиции', icon: ChartNoAxesCombined, description: 'Здесь появится инвестиционный портфель и аналитика его состава.' },
      { path: '/passive-income', label: 'Пассивный доход', icon: Coins },
      { path: '/goals', label: 'Финансовые цели', icon: Target, description: 'Здесь можно будет задавать суммы и сроки целей и вести учёт накоплений.' },
      { path: '/risks', label: 'Риски', icon: Shield, description: 'Сценарный анализ появится после утверждения методологии.' },
    ],
  },
  {
    label: 'Инструменты',
    items: [
      { path: '/calculators', label: 'Финансовые калькуляторы', icon: Calculator, description: 'Здесь появятся расчёты накоплений, кредитов и сценариев.' },
      { path: '/ai-analyst', label: 'ИИ-аналитик', icon: Bot, description: 'Здесь появится анализ финансовых данных с помощью языковой модели.' },
    ],
  },
];

export const settingsDestination: Destination = { path: '/settings', label: 'Настройки', icon: Settings };

export const destinations: Destination[] = [
  ...navigation.flatMap((group) => group.items),
  { path: '/cash-flow/analytics', label: 'Доходы и расходы', icon: ArrowLeftRight },
  { path: '/categories', label: 'Категории', icon: ListTree },
  settingsDestination,
];
