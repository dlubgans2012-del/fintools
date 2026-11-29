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
    ['Доходы и расходы', '/cash-flow'], ['Инвестиции', '/investments'],
    ['Пассивный доход', '/passive-income'], ['Финансовые цели', '/goals'],
    ['Риски', '/risks'], ['Финансовые калькуляторы', '/calculators'], ['ИИ-аналитик', '/ai-analyst'],
  ] as const;
  for (const [name, path] of modules) {
    const link = nav.getByRole('link', { name, exact: true });
    await link.click();
    await expect(page).toHaveURL(new RegExp(`${path}$`));
    await expect(link).toHaveAttribute('aria-current', 'page');
    await expect(page.getByRole('heading', { name, exact: true })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Будущий модуль' })).toBeVisible();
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
  const group = page.getByRole('group', { name: 'Период динамики капитала' });
  const ranges = [
    ['1 месяц', /30 сентября 2026/], ['3 месяца', /31 июля 2026/],
    ['6 месяцев', /30 апреля 2026/], ['1 год', /31 октября 2025/],
    ['3 года', /31 октября 2023/], ['Всё время', /30 ноября 2022/],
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
  await page.getByRole('button', { name: 'Источники', exact: true }).click();
  await expect(page.getByRole('list', { name: 'Источники пассивного дохода' }).getByRole('listitem')).toHaveCount(3);
  await page.reload();
  await expect(group.getByRole('button', { name: 'Всё время' })).toHaveAttribute('aria-pressed', 'true');
  await expect(currencies).toBeVisible();
  await expect(page.getByRole('table')).toBeVisible();
  await expect(page.getByRole('list', { name: 'Источники пассивного дохода' })).toBeVisible();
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
    await toggle.tap();
    await dialog.getByRole('button', { name: 'Закрыть меню' }).tap();
    await expect(dialog).toBeHidden();
  });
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
