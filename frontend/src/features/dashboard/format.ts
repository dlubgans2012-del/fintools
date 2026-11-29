const number = new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 2 });
const decimal = new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 1 });
const fullDate = new Intl.DateTimeFormat('ru-RU', { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' });
const monthDate = new Intl.DateTimeFormat('ru-RU', { month: 'short', year: '2-digit', timeZone: 'UTC' });
const shortDate = new Intl.DateTimeFormat('ru-RU', { day: 'numeric', month: 'short', timeZone: 'UTC' });

function isoDate(value: string) {
  return new Date(`${value}T00:00:00Z`);
}

export function formatDate(value: string) {
  return fullDate.format(isoDate(value)).replace(/\s?г\.$/, '');
}

export function formatMonth(value: string) {
  return monthDate.format(isoDate(value)).replace(/\s?г\.$/, '');
}

export function formatShortDate(value: string) {
  return shortDate.format(isoDate(value));
}

export function formatMoney(minor: number) {
  return `${minor < 0 ? '−' : ''}$${number.format(Math.abs(minor) / 100)}`;
}

export function formatAxisMoney(minor: number) {
  if (Math.abs(minor) >= 100000) return `$${decimal.format(minor / 100000)} тыс.`;
  return formatMoney(minor);
}

export function formatPercent(value: number | string, suffix = '%') {
  return `${decimal.format(Number(value))}${suffix}`;
}

export function formatChange(value: number | string, suffix = '%') {
  const amount = Number(value);
  return `${amount > 0 ? '+' : amount < 0 ? '−' : ''}${formatPercent(Math.abs(amount), suffix)}`;
}

export function formatMoneyChange(minor: number) {
  return `${minor > 0 ? '+' : ''}${formatMoney(minor)}`;
}
