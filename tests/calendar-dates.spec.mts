import { expect, test, type Page } from '../frontend/browser-test';

const zones = ['UTC', 'Asia/Bangkok', 'Asia/Ho_Chi_Minh', 'Asia/Tashkent', 'Europe/Moscow', 'America/New_York'];
const dateLabel = new Intl.DateTimeFormat('ru-RU', {
  day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC',
});

const syntheticPeriods = [
  { button: '1М — 1 месяц', period: '1m',
    dates: ['2026-03-01', '2026-03-07', '2026-03-08', '2026-03-09', '2026-03-31'] },
  { button: '3М — 3 месяца', period: '3m',
    dates: ['2026-09-30', '2026-10-31', '2026-11-01', '2026-11-02', '2026-12-31'] },
] as const;

function coordinate(date: string) {
  return Date.parse(`${date}T00:00:00Z`);
}

function label(date: string) {
  return dateLabel.format(coordinate(date)).replace(/\s?г\.$/, '');
}

async function expectCapitalPoint(page: Page, day: string, value: string, start: string, end: string, interpolated = false) {
  const chart = page.getByRole('img', { name: 'График чистого капитала' });
  const canvas = chart.locator('canvas');
  await canvas.scrollIntoViewIfNeeded();
  const box = await canvas.boundingBox();
  if (!box) throw new Error('Capital chart is not visible');
  const fraction = (coordinate(day) - coordinate(start)) / (coordinate(end) - coordinate(start));
  await canvas.hover({ position: { x: Math.round(64 + (box.width - 77) * fraction), y: 100 } });
  const tip = chart.locator('.chart-tooltip');
  await expect(tip).toBeVisible();
  await expect(tip).toContainText(label(day));
  await expect(tip).toContainText(value);
  if (interpolated) await expect(tip).toContainText('интерполяция');
}

for (const timezoneId of zones) {
  test.describe(timezoneId, () => {
    test.use({ timezoneId, viewport: { width: 1440, height: 900 } });

    test('uses calendar dates at month and year end, leap day and DST changes', async ({ page, request }) => {
      const updated = await request.patch('/api/v1/settings', {
        data: { capital_period: 'all', sidebar_collapsed: false, theme: 'dark', cash_flow_view: 'chart', passive_view: 'trend' },
      });
      expect(updated.ok()).toBeTruthy();
      await page.goto('/');
      await expect(page.getByTestId('capital-date-range')).toHaveText('30 ноября 2022 — 31 октября 2026');

      const response = await request.get('/api/v1/dashboard?period=all');
      expect(response.ok()).toBeTruthy();
      const payload = await response.json();
      const currency = (minor: number) => '$' + new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 2 }).format(minor / 100);
      for (const day of ['2026-04-30', '2025-12-31', '2024-02-29']) {
        const point = payload.capital.points.find((point: { date: string }) => point.date === day);
        expect(point).toBeDefined();
        await expectCapitalPoint(page, day, currency(point.value), payload.capital.start, payload.capital.end);
      }

      for (const fixture of syntheticPeriods) {
        const start = fixture.dates[0];
        const end = fixture.dates[4];
        await page.route(`**/api/v1/dashboard?period=${fixture.period}`, (route) => route.fulfill({ json: {
          ...payload,
          capital: {
            period: fixture.period, start, end, change: 800, change_percent: '0.8',
            points: fixture.dates.map((date, index) => ({
              date, value: 100000 + index * 200, interpolated: index === 2,
            })),
          },
        } }));
        await page.getByRole('button', { name: fixture.button, exact: true }).click();
        await expect(page.getByTestId('capital-date-range')).toHaveText(`${label(start)} — ${label(end)}`);
        await expectCapitalPoint(page, fixture.dates[1], '$1 002', start, end);
        await expectCapitalPoint(page, fixture.dates[2], '$1 004', start, end, true);
        await expectCapitalPoint(page, fixture.dates[3], '$1 006', start, end);
      }
    });
  });
}

test('month-based chart tooltips show the Russian month and the exact amounts', async ({ page, request }) => {
  expect((await request.patch('/api/v1/settings', {
    data: { cash_flow_view: 'chart', passive_view: 'trend', capital_period: '1y', allocation_view: 'categories' },
  })).ok()).toBeTruthy();
  await page.goto('/');
  for (const [name, month, values] of [
    ['График доходов и расходов', 'апрель 2026', ['$8 462', '$4 690']],
    ['График пассивного дохода', 'май 2026', ['$1 140']],
    ['Распределение активов по категориям', 'Недвижимость', ['$135 000']],
  ] as const) {
    const chart = page.getByRole('img', { name });
    const canvas = chart.locator('canvas');
    await canvas.scrollIntoViewIfNeeded();
    const box = await canvas.boundingBox();
    if (!box) throw new Error(`Chart is not visible: ${name}`);
    let x = box.width / 2 + box.height * 0.41;
    if (month === 'апрель 2026') x = 61 + (box.width - 64) * 5.5 / 12;
    if (month === 'май 2026') x = 58 + (box.width - 70) * 6 / 11;
    await canvas.hover({ position: { x: Math.round(x), y: Math.round(box.height * 0.5) } });
    const tip = chart.locator('.chart-tooltip');
    await expect(tip).toBeVisible();
    await expect(tip).toContainText(month);
    for (const value of values) await expect(tip).toContainText(value);
  }
});
