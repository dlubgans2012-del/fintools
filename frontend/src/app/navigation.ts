import {
  ArrowLeftRight, Bot, Calculator, ChartNoAxesCombined, Coins, CreditCard,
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
      { path: '/cash-flow', label: 'Доходы и расходы', icon: ArrowLeftRight, description: 'Здесь появится учёт операций и анализ денежных потоков.' },
    ],
  },
  {
    label: 'Планирование',
    items: [
      { path: '/investments', label: 'Инвестиции', icon: ChartNoAxesCombined, description: 'Здесь появится инвестиционный портфель и аналитика его состава.' },
      { path: '/passive-income', label: 'Пассивный доход', icon: Coins, description: 'Здесь появится учёт источников и график поступлений.' },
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

export const destinations = [...navigation.flatMap((group) => group.items), settingsDestination];
