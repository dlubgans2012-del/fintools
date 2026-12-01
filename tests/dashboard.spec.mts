import { mkdir } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { expect, test, type Page } from '../frontend/browser-test';

const defaults = {
  theme: 'dark',
  sidebar_collapsed: false,
  capital_period: '1y',
  allocation_view: 'categories',
  passive_view: 'trend',
  cash_flow_view: 'chart',
};

test.beforeEach(async ({ request }) => {
  expect((await request.patch('/api/v1/settings', { data: defaults })).ok()).toBeTruthy();
});

async function openDashboard(page: Page) {
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Обзор капитала' })).toBeVisible();
  await expect(page.getByRole('img', { name: 'График чистого капитала' }).locator('canvas')).toBeVisible();
}

test('dashboard loads the eight KPIs and chart data from the same-origin API', async ({ page }) => {
  const external: string[] = [];
  const errors: string[] = [];
  page.on('pageerror', (error) => errors.push(error.message));
  page.on('request', (request) => {
    if (new URL(request.url()).origin !== 'http://127.0.0.1:4174') external.push(request.url());
  });
  const dashboard = page.waitForResponse((response) => response.url().includes('/api/v1/dashboard?period=1y'));
  await openDashboard(page);
  expect((await dashboard).ok()).toBeTruthy();
  const kpis = page.getByRole('region', { name: 'Основные показатели' });
  await expect(kpis.getByRole('heading')).toHaveCount(8);
  await expect(kpis).toHaveText(/Чистый капитал\$247\s950/);
  await expect(page.getByRole('img', { name: 'Распределение активов по категориям' }).locator('canvas')).toBeVisible();
  await expect(page.getByRole('img', { name: 'График доходов и расходов' }).locator('canvas')).toBeVisible();
  await expect(page.getByRole('img', { name: 'График пассивного дохода' }).locator('canvas')).toBeVisible();
  await expect(page.getByRole('progressbar', { name: 'Резервный фонд' })).toHaveAttribute('value', '77.8');
  await expect(page.getByRole('heading', { name: 'Факторы риска' })).toBeVisible();
  expect(external).toEqual([]);
  expect(errors).toEqual([]);
});

test('desktop navigation opens every module and supports direct reload', async ({ page }) => {
  await openDashboard(page);
  const nav = page.getByRole('navigation', { name: 'Основная навигация' });
  const modules = [
    ['Активы', '/assets'], ['Обязательства', '/liabilities'],
    ['Счета', '/accounts'], ['Доходы и расходы', '/cash-flow'], ['Инвестиции', '/investments'],
    ['Пассивный доход', '/passive-income'], ['Финансовые цели', '/goals'],
    ['Риски', '/risks'], ['Финансовые калькуляторы', '/calculators'], ['ИИ-аналитик', '/ai-analyst'],
  ] as const;
  for (const [name, path] of modules) {
    const link = nav.getByRole('link', { name, exact: true });
    await link.click();
    await expect(page).toHaveURL(new RegExp(`${path}$`));
    await expect(link).toHaveAttribute('aria-current', 'page');
    await expect(page.getByRole('main')).toBeFocused();
    await expect(page.getByRole('heading', { name, exact: true })).toBeVisible();
    if (path === '/accounts' || path === '/cash-flow') {
      await expect(page.getByText('Тестовая финансовая книга')).toBeVisible();
    } else if (path === '/passive-income') {
      await expect(page.getByRole('region', { name: 'Фильтры аналитики' })).toBeVisible();
      await expect(page.getByRole('heading', { name: 'В книге пока нет счетов' })).toBeVisible();
    } else {
      await expect(page.getByRole('heading', { name: 'Будущий модуль' })).toBeVisible();
    }
  }
  await nav.getByRole('link', { name: 'Настройки' }).click();
  await page.reload();
  await expect(page.getByRole('heading', { name: 'Настройки' })).toBeVisible();
  await expect(page.getByRole('combobox', { name: 'Базовая валюта' })).toBeDisabled();
  await nav.getByRole('link', { name: 'Обзор', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Обзор капитала' })).toBeVisible();
  await page.goto('/missing-page');
  await expect(page.getByRole('heading', { name: 'Страница не найдена' })).toBeVisible();
});

test('theme and collapsed navigation survive a reload', async ({ page }) => {
  await openDashboard(page);
  await page.getByRole('button', { name: 'Включить светлую тему' }).click();
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'light');
  await page.getByRole('button', { name: 'Свернуть меню' }).click();
  await expect(page.getByRole('button', { name: 'Развернуть меню' })).toBeVisible();
  await page.reload();
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'light');
  await expect(page.getByRole('button', { name: 'Развернуть меню' })).toBeVisible();

  await page.getByRole('link', { name: 'Настройки' }).click();
  await page.getByRole('button', { name: 'Развёрнутое' }).click();
  await expect(page.getByRole('button', { name: 'Свернуть меню' })).toBeVisible();
  await page.getByRole('button', { name: 'Тёмная', exact: true }).click();
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
});

test('capital periods, chart tooltip and alternative views work and persist', async ({ page }) => {
  await openDashboard(page);
  const external: string[] = [];
  page.on('request', (request) => {
    if (new URL(request.url()).origin !== new URL(page.url()).origin) external.push(request.url());
  });
  const group = page.getByRole('group', { name: 'Период динамики капитала' });
  const ranges = [
    ['1М — 1 месяц', /30 сентября 2026/], ['3М — 3 месяца', /31 июля 2026/],
    ['6М — 6 месяцев', /30 апреля 2026/], ['1Г — 1 год', /31 октября 2025/],
    ['3Г — 3 года', /31 октября 2023/], ['Всё время', /30 ноября 2022/],
  ] as const;
  for (const [name, start] of ranges) {
    const button = group.getByRole('button', { name, exact: true });
    await button.click();
    await expect(button).toHaveAttribute('aria-pressed', 'true');
    await expect(page.getByTestId('capital-date-range')).toHaveText(start);
  }

  const chart = page.getByRole('img', { name: 'График чистого капитала' });
  await chart.locator('canvas').first().hover({ position: { x: 210, y: 100 } });
  await expect(chart.locator('.chart-tooltip')).toContainText('Чистый капитал');
  await expect(chart.locator('.chart-tooltip')).toBeVisible();
  await page.getByRole('button', { name: 'Валюты', exact: true }).click();
  const currencies = page.getByRole('list', { name: 'Валюты активов' });
  await expect(currencies.getByRole('listitem')).toHaveText([
    /USD/, /EUR/, /RUB/, /UZS/, /THB/, /VND/,
  ]);
  await page.getByRole('button', { name: 'Таблица', exact: true }).click();
  await expect(page.getByRole('table').getByRole('row')).toHaveCount(13);
  const october = page.getByRole('table').getByRole('row', { name: /окт\. 26/ });
  await expect(october.getByRole('cell')).toHaveText(['$8 460', '$4 820']);
  await page.getByRole('button', { name: 'Источники', exact: true }).click();
  await expect(page.getByRole('list', { name: 'Источники пассивного дохода' }).getByRole('listitem')).toHaveCount(3);
  await page.reload();
  await expect(group.getByRole('button', { name: 'Всё время' })).toHaveAttribute('aria-pressed', 'true');
  await expect(currencies).toBeVisible();
  await expect(page.getByRole('table')).toBeVisible();
  await expect(page.getByRole('list', { name: 'Источники пассивного дохода' })).toBeVisible();
  await expect(currencies.getByRole('listitem').filter({ hasText: 'USD' })).toContainText('68,7%');
  await expect(page.getByRole('list', { name: 'Источники пассивного дохода' }).getByRole('listitem')
    .filter({ hasText: 'Аренда' })).toContainText('$650');
  expect(external).toEqual([]);
});

test('dashboard can retry a transient API failure', async ({ page }) => {
  await page.route('**/api/v1/dashboard?*', (route) => route.fulfill({ status: 503 }), { times: 1 });
  await page.goto('/');
  await expect(page.getByRole('alert')).toHaveText(/Не удалось загрузить обзор капитала/);
  await page.getByRole('button', { name: 'Повторить' }).click();
  await expect(page.getByRole('heading', { name: 'Обзор капитала' })).toBeVisible();
});

test.describe('mobile drawer', () => {
  test.use({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });

  test('opens and closes, returns keyboard focus and navigates', async ({ page }) => {
    await openDashboard(page);
    const toggle = page.getByRole('button', { name: 'Открыть меню' });
    await toggle.tap();
    const dialog = page.getByRole('dialog', { name: 'Меню Capital Atlas' });
    await expect(dialog).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(dialog).toBeHidden();
    await expect(toggle).toBeFocused();
    await toggle.tap();
    await dialog.getByRole('link', { name: 'Финансовые цели' }).tap();
    await expect(dialog).toBeHidden();
    await expect(page.getByRole('heading', { name: 'Финансовые цели' })).toBeVisible();
    await expect(page.getByRole('main')).toBeFocused();
    await toggle.tap();
    await dialog.getByRole('button', { name: 'Закрыть меню' }).tap();
    await expect(dialog).toBeHidden();

    await page.getByRole('link', { name: 'Вернуться к обзору' }).tap();
    const chart = page.getByRole('img', { name: 'График чистого капитала' });
    const canvas = chart.locator('canvas');
    await canvas.scrollIntoViewIfNeeded();
    const area = await canvas.boundingBox();
    if (!area) throw new Error('Capital chart is not visible on mobile');
    await canvas.tap({ position: { x: Math.round(64 + (area.width - 77) * 181 / 365), y: 90 } });
    await expect(chart.locator('.chart-tooltip')).toContainText('30 апреля 2026');
    await expect(chart.locator('.chart-tooltip')).toContainText('$236 500');
  });
});

test('keyboard can open both histories and read real values', async ({ page }) => {
  await openDashboard(page);
  const periods = page.getByRole('group', { name: 'Период динамики капитала' });
  const buttons = periods.getByRole('button');
  for (const button of await buttons.all()) {
    const label = await button.innerText();
    await expect(button).toHaveAccessibleName(new RegExp('^' + label));
  }
  const period = periods.getByRole('button', { name: '1М — 1 месяц', exact: true });
  await period.focus();
  await page.keyboard.press('Enter');
  await expect(period).toHaveAttribute('aria-pressed', 'true');
  await expect(period).toBeFocused();
  await expect(page.getByTestId('capital-date-range')).toContainText('30 сентября 2026');

  const capital = page.locator('summary').filter({ hasText: /^История капитала$/ });
  await capital.focus();
  await page.keyboard.press('Enter');
  const table = page.getByRole('table', { name: 'История капитала, USD' });
  await expect(table).toBeVisible();
  await expect(table.getByRole('row', { name: /31 октября 2026/ }).getByRole('cell')).toHaveText('$247 950');
  await expect(table.getByRole('row', { name: /3 октября 2026.*интерполяция/ })).toBeAttached();

  const passive = page.locator('summary').filter({ hasText: /^История пассивного дохода$/ });
  await passive.focus();
  await page.keyboard.press('Space');
  const income = page.getByRole('table', { name: 'История пассивного дохода, USD' });
  await expect(income).toBeVisible();
  await expect(income.getByRole('row', { name: /октябрь 2026/ }).getByRole('cell')).toHaveText('$1 345');
});

test('invalid settings offer a user-initiated reset', async ({ page, request }) => {
  await request.patch('/api/v1/settings', { data: { theme: 'light' } });
  await page.route('**/api/v1/settings', (route) => route.fulfill({
    status: 503, json: { error: 'settings_invalid' },
  }), { times: 1 });
  await page.goto('/');
  await expect(page.getByRole('alert')).toContainText('Настройки повреждены');
  expect((await (await request.get('/api/v1/settings')).json()).theme).toBe('light');
  const reset = page.waitForResponse((response) => response.url().endsWith('/settings/reset'));
  await page.getByRole('button', { name: 'Сбросить настройки' }).click();
  expect((await reset).request().method()).toBe('PUT');
  await expect(page.getByRole('heading', { name: 'Обзор капитала' })).toBeVisible();
  expect((await (await request.get('/api/v1/settings')).json()).theme).toBe('dark');
});

const viewports = [
  { width: 1920, height: 1080 }, { width: 1440, height: 900 },
  { width: 1280, height: 720 }, { width: 390, height: 844 },
];
const themes = ['dark', 'light'] as const;
const screenshotDir = fileURLToPath(new URL('../artifacts/screenshots/', import.meta.url));

for (const theme of themes) {
  for (const viewport of viewports) {
    test(`dashboard layout ${viewport.width}×${viewport.height}, ${theme}`, async ({ page, request }) => {
      if (theme !== defaults.theme) {
        expect((await request.patch('/api/v1/settings', { data: { theme } })).ok()).toBeTruthy();
      }
      await page.setViewportSize(viewport);
      await openDashboard(page);
      await expect(page.locator('html')).toHaveAttribute('data-theme', theme);
      const layout = await page.evaluate(() => {
        const main = document.querySelector('main')!;
        const cards = [...main.querySelectorAll('.metric-card, .panel')].map((card) => card.getBoundingClientRect());
        const intersecting = cards.some((card, index) => cards.slice(index + 1).some((other) => (
          card.left < other.right - 1 && card.right > other.left + 1 &&
          card.top < other.bottom - 1 && card.bottom > other.top + 1
        )));
        const clipped = [...main.querySelectorAll<HTMLElement>('.metric-card, .panel, .metric-value, .segmented')]
          .filter((element) => element.scrollWidth > element.clientWidth + 1)
          .map((element) => element.className);
        return {
          horizontalOverflow: document.documentElement.scrollWidth > window.innerWidth,
          outOfBounds: cards.some((card) => card.left < 0 || card.right > window.innerWidth + 1),
          intersecting,
          clipped,
        };
      });
      expect(layout).toEqual({ horizontalOverflow: false, outOfBounds: false, intersecting: false, clipped: [] });

      if (viewport.width === 1440 || viewport.width === 390) {
        const device = viewport.width === 1440 ? 'desktop' : 'mobile';
        await mkdir(screenshotDir, { recursive: true });
        await page.screenshot({ path: `${screenshotDir}${device}-${theme}.png`, fullPage: true, animations: 'disabled' });
      }
    });
  }
}
