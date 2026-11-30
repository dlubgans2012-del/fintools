import type { EChartsCoreOption } from 'echarts/core';
import type { Theme } from '../settings/preferences';
import { calendarDateAtCoordinate, calendarDateCoordinate, formatAxisMoney, formatDate, formatLongMonth, formatMoney, formatMonth, formatShortDate } from './format';
import type { CapitalSeries, CashMonth, Share } from './types';

export const allocationColors = ['#6595ff', '#9b82f1', '#51bad0', '#45b892', '#e8b46d', '#e981a0', '#8496b9'];

const chartTheme = {
  dark: {
    text: '#96a7c0', grid: '#28374c', line: '#7ca7ff', fill: 'rgba(100, 151, 255, .23)',
    income: '#56c5a3', expenses: '#8ca7eb', passive: '#a48af7', passiveFill: 'rgba(164, 138, 247, .20)',
    tooltip: '#19263a', foreground: '#eaf0fb', panel: '#131e30',
  },
  light: {
    text: '#526682', grid: '#e4eaf3', line: '#356be2', fill: 'rgba(53, 107, 226, .16)',
    income: '#139771', expenses: '#708ddb', passive: '#7951ce', passiveFill: 'rgba(121, 81, 206, .15)',
    tooltip: '#ffffff', foreground: '#17263e', panel: '#ffffff',
  },
};

export function flowColors(theme: Theme) {
  const { income, expenses } = chartTheme[theme];
  return { income, expenses };
}

function tooltip(theme: Theme, trigger: 'axis' | 'item') {
  const colors = chartTheme[theme];
  return {
    trigger,
    confine: true,
    className: 'chart-tooltip',
    backgroundColor: colors.tooltip,
    borderColor: colors.grid,
    padding: [7, 10],
    textStyle: { color: colors.foreground, fontSize: 12 },
    valueFormatter: (value: unknown) => typeof value === 'number' ? formatMoney(value) : '',
  };
}

function timeSeriesAxis(theme: Theme, dates: string[], labels: string[], boundaryGap: boolean) {
  const colors = chartTheme[theme];
  return {
    type: 'category',
    data: dates,
    boundaryGap,
    axisTick: { show: false },
    axisLine: { lineStyle: { color: colors.grid } },
    axisLabel: {
      color: colors.text,
      fontSize: 10,
      margin: 12,
      hideOverlap: true,
      formatter: (_value: string, index: number) => labels[index] ?? '',
    },
  };
}

const monthTooltipLabel = {
  formatter: ({ value }: { value: string }) => formatLongMonth(value),
};

function moneyAxis(theme: Theme, scale: boolean) {
  const colors = chartTheme[theme];
  return {
    type: 'value',
    scale,
    splitNumber: 4,
    axisLabel: { color: colors.text, fontSize: 10, formatter: formatAxisMoney },
    splitLine: { lineStyle: { color: colors.grid, type: 'dashed' } },
  };
}

function gradient(start: string) {
  return {
    type: 'linear', x: 0, y: 0, x2: 0, y2: 1,
    colorStops: [{ offset: 0, color: start }, { offset: 1, color: 'rgba(0, 0, 0, 0)' }],
  };
}

export function capitalOption(series: CapitalSeries, theme: Theme): EChartsCoreOption {
  const colors = chartTheme[theme];
  const short = series.period === '1m' || series.period === '3m';
  const tickLabel = short ? formatShortDate : formatMonth;
  const interpolated = new Set(series.points.filter((point) => point.interpolated)
    .map((point) => calendarDateCoordinate(point.date)));
  return {
    useUTC: true,
    grid: { top: 16, right: 13, bottom: 29, left: 64 },
    tooltip: {
      ...tooltip(theme, 'axis'),
      axisPointer: {
        snap: true,
        lineStyle: { color: colors.text, type: 'dashed' },
        label: {
          formatter: ({ value }: { value: number }) => {
            const date = formatDate(calendarDateAtCoordinate(value));
            return interpolated.has(value) ? `${date} · интерполяция` : date;
          },
        },
      },
    },
    xAxis: {
      type: 'time', min: calendarDateCoordinate(series.start), max: calendarDateCoordinate(series.end),
      axisTick: { show: false },
      axisLine: { lineStyle: { color: colors.grid } },
      axisLabel: {
        color: colors.text, fontSize: 10, margin: 12, hideOverlap: true,
        formatter: (timestamp: number) => tickLabel(calendarDateAtCoordinate(timestamp)),
      },
    },
    yAxis: moneyAxis(theme, true),
    series: [{
      name: 'Чистый капитал', type: 'line',
      data: series.points.map((point) => [calendarDateCoordinate(point.date), point.value]),
      encode: { x: 0, y: 1, tooltip: [1] },
      symbol: 'circle', symbolSize: 7, showSymbol: false,
      lineStyle: { width: 2.5, color: colors.line }, itemStyle: { color: colors.line },
      areaStyle: { color: gradient(colors.fill) },
    }],
  };
}

export function allocationOption(shares: Share[], theme: Theme): EChartsCoreOption {
  return {
    tooltip: tooltip(theme, 'item'),
    series: [{
      type: 'pie',
      radius: ['71%', '95%'],
      label: { show: false },
      itemStyle: { borderColor: chartTheme[theme].panel, borderWidth: 3, borderRadius: 4 },
      emphasis: { scaleSize: 4 },
      data: shares.map((share, index) => ({
        value: share.amount, name: share.label, itemStyle: { color: allocationColors[index] },
      })),
    }],
  };
}

export function cashFlowOption(months: CashMonth[], theme: Theme): EChartsCoreOption {
  const colors = chartTheme[theme];
  const dates = months.map((month) => month.date);
  return {
    grid: { top: 15, right: 3, bottom: 28, left: 61 },
    tooltip: { ...tooltip(theme, 'axis'), axisPointer: { type: 'shadow', shadowStyle: { color: colors.fill }, label: monthTooltipLabel } },
    xAxis: timeSeriesAxis(theme, dates, dates.map(formatMonth), true),
    yAxis: moneyAxis(theme, false),
    series: [
      { name: 'Доходы', type: 'bar', data: months.map((month) => month.income), barMaxWidth: 16,
        itemStyle: { color: colors.income, borderRadius: [3, 3, 0, 0] } },
      { name: 'Расходы', type: 'bar', data: months.map((month) => month.expenses), barMaxWidth: 16,
        itemStyle: { color: colors.expenses, borderRadius: [3, 3, 0, 0] } },
    ],
  };
}

export function passiveOption(months: CashMonth[], theme: Theme): EChartsCoreOption {
  const colors = chartTheme[theme];
  const dates = months.map((month) => month.date);
  return {
    grid: { top: 15, right: 12, bottom: 28, left: 58 },
    tooltip: { ...tooltip(theme, 'axis'), axisPointer: { label: monthTooltipLabel } },
    xAxis: timeSeriesAxis(theme, dates, dates.map(formatMonth), false),
    yAxis: moneyAxis(theme, true),
    series: [{
      name: 'Пассивный доход', type: 'line', data: months.map((month) => month.passive_income),
      symbol: 'circle', symbolSize: 5, lineStyle: { width: 2, color: colors.passive },
      itemStyle: { color: colors.passive }, areaStyle: { color: gradient(colors.passiveFill) },
    }],
  };
}
