import type { EChartsCoreOption } from 'echarts/core';
import { Chart } from '../dashboard/Chart';
import { formatMonth } from '../dashboard/format';
import { formatMinor, type Currency } from '../ledger/ledger';
import type { Theme } from '../settings/preferences';
import { formatRate, type Window } from './analytics';

interface Series {
  label: string;
  values: (string | null)[];
  type?: 'line' | 'bar';
}

export function AnalyticsChart({ title, windows, labels, series, currency, theme, rate = false, onPoint }: {
  title: string;
  windows?: Window[];
  labels?: string[];
  series: Series[];
  currency: Currency;
  theme: Theme;
  rate?: boolean;
  onPoint?: (index: number, series: number) => void;
}) {
  if (!series.some(({ values }) => values.some((value) => value !== null))) {
    return <p className="ledger-empty">Недостаточно данных для построения графика.</p>;
  }
  const labelsByPoint = windows?.map(({ start }) => formatMonth(start)) ?? labels ?? [];
  const tone = theme === 'dark' ? { muted: '#96a7c0', line: '#28374c', colors: ['#60cfab', '#8aafff', '#b69df8'] }
    : { muted: '#526682', line: '#e4eaf3', colors: ['#167857', '#356be2', '#714cc5'] };
  const scale = 10 ** currency.exponent;
  const display = (value: string) => rate ? formatRate(value) : formatMinor(value, currency.exponent, currency.code);
  const axisFormat = new Intl.NumberFormat('ru-RU', rate ? { style: 'percent', maximumFractionDigits: 1 }
    : { notation: 'compact', maximumFractionDigits: 2 });
  const option: EChartsCoreOption = {
    color: tone.colors,
    grid: { top: 14, bottom: 36, left: 60, right: 12 },
    tooltip: {
      trigger: 'axis', renderMode: 'richText', confine: true,
      formatter: (items: unknown) => Array.isArray(items) ? [
        labelsByPoint[items[0]?.dataIndex],
        ...items.map((item) => `${item.seriesName}  ${item.data?.exact === null ? '—' : display(item.data?.exact ?? '0')}`),
      ].join('\n') : '',
    },
    xAxis: { type: 'category', data: labelsByPoint, axisLabel: { hideOverlap: true, color: tone.muted }, axisLine: { lineStyle: { color: tone.line } } },
    yAxis: { type: 'value', axisLabel: { color: tone.muted, formatter: (value: number) => axisFormat.format(value) }, splitLine: { lineStyle: { color: tone.line } }, splitNumber: 4 },
    series: series.map(({ label, values, type = 'bar' }) => ({
      name: label, type, showSymbol: true, connectNulls: false, barMaxWidth: 42,
      data: values.map((exact) => ({ exact, value: exact === null ? null : Number(exact) / (rate ? 1 : scale) })),
    })),
  };
  return <>
    <Chart name={title} option={option} className="analytics-chart" onPoint={onPoint} />
    <ul className="chart-key">{series.map(({ label }, index) => <li key={label}><i style={{ background: tone.colors[index] }} aria-hidden />{label}</li>)}</ul>
  </>;
}
