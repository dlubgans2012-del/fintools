import { execFileSync, spawn, type ChildProcess } from 'node:child_process';
import { once } from 'node:events';
import { mkdir, mkdtemp, rm } from 'node:fs/promises';
import { createServer } from 'node:net';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import { expect, test, type Page } from '../frontend/browser-test';

const root = fileURLToPath(new URL('../', import.meta.url));
const screenshots = join(root, 'artifacts', 'screenshots');
const confirmation = 'Подтверждаю, что использую синтетические данные';
const bank = 'Банк Атлас';
const wallet = 'Резерв Атлас';
const loan = 'Кредит Атлас';

async function isolatedPort() {
  const server = createServer().listen(0, '127.0.0.1');
  await once(server, 'listening');
  const address = server.address();
  if (!address || typeof address === 'string') throw new Error('No loopback port assigned');
  await new Promise<void>((resolve, reject) => server.close((error) => error ? reject(error) : resolve()));
  return address.port;
}

function startBook(port: number, dataDir: string) {
  return spawn('python', ['-m', 'uvicorn', 'backend.main:create_app', '--factory', '--host', '127.0.0.1', '--port', String(port), '--no-access-log'], {
    cwd: root, env: { ...process.env, CAPITAL_ATLAS_DATA_DIR: dataDir }, stdio: ['ignore', 'ignore', 'inherit'],
  });
}

async function serverReady(child: ChildProcess, origin: string) {
  for (let attempt = 0; attempt < 100; attempt++) {
    if (child.exitCode !== null || child.signalCode) throw new Error('Analytics server exited before readiness');
    try {
      const response = await fetch(`${origin}/api/v1/health`, { signal: AbortSignal.timeout(400) });
      if (response.ok) return;
    } catch {
      await delay(150);
    }
  }
  throw new Error('Analytics server never became ready');
}

async function stop(child: ChildProcess) {
  if (child.exitCode !== null || child.signalCode !== null) return;
  const exited = once(child, 'exit');
  child.kill();
  await exited;
}

async function addAccount(page: Page, name: string, kind: string, currency?: string) {
  await page.getByRole('button', { name: 'Добавить счёт' }).click();
  await page.getByLabel('Название счёта').fill(name);
  await page.getByRole('combobox', { name: 'Тип счёта' }).selectOption(kind);
  if (currency) await page.locator('select[name="currency_code"]').selectOption(currency);
  await page.getByRole('button', { name: 'Сохранить счёт' }).click();
  await expect(page.getByText(name, { exact: true })).toBeVisible();
}

async function post(page: Page, type: string, amount: string, name: string, options: { category?: string; related?: string; fee?: string; note?: string; date?: string; currency?: string } = {}) {
  await page.getByRole('button', { name: 'Добавить операцию' }).click();
  const form = page.locator('form.ledger-form');
  await form.getByLabel('Тип операции').selectOption(type);
  await form.getByRole('combobox', { name: type === 'transfer' ? 'Со счёта' : 'Счёт', exact: true }).selectOption({ label: `${name} · ${options.currency ?? 'USD'}` });
  await form.locator('input[name="amount"]').fill(amount);
  if (options.category) await form.getByLabel('Категория').selectOption(options.category);
  if (options.related) await form.getByRole('combobox', { name: type === 'transfer' ? 'На счёт' : 'Счёт обязательств', exact: true }).selectOption({ label: `${options.related} · ${options.currency ?? 'USD'}` });
  if (options.fee) await form.getByLabel('Комиссия').fill(options.fee);
  if (options.date) await form.getByLabel('Дата операции').fill(options.date);
  if (options.note) await form.getByLabel('Примечание').fill(options.note);
  const request = page.waitForResponse((response) => response.url().includes('/ledger/events?draft=false') && response.request().method() === 'POST');
  await form.getByRole('button', { name: 'Провести операцию' }).click();
  const response = await request;
  expect(response.ok(), await response.text()).toBeTruthy();
  const { id } = await response.json();
  await expect(page.getByRole('heading', { name: new RegExp(`№ ${id}$`) })).toBeVisible();
  return id as number;
}

function firstOfMonth(offset: number) {
  const today = new Date();
  const first = new Date(today.getFullYear(), today.getMonth() + offset, 1);
  return `${first.getFullYear()}-${String(first.getMonth() + 1).padStart(2, '0')}-01`;
}

function amount(page: Page, key: string) {
  return page.locator(`[data-metric="${key}"]`);
}

test('financial reports reconcile after UI posting, archive, correction and server restart, across both themes', async ({ page }) => {
  test.setTimeout(210_000);
  page.setDefaultTimeout(8000);
  const dataDir = await mkdtemp(join(tmpdir(), 'atlas-report-browser-'));
  const port = await isolatedPort();
  const origin = `http://127.0.0.1:${port}`;
  const route = (path: string) => page.goto(origin + path);
  const start = () => startBook(port, dataDir);
  let child = start();
  const requests: string[] = [];
  const errors: string[] = [];
  page.on('request', (request) => { if (new URL(request.url()).origin !== origin) requests.push(request.url()); });
  page.on('pageerror', (error) => errors.push(error.message));

  try {
    await serverReady(child, origin);
    await page.setViewportSize({ width: 1440, height: 900 });
    await route('/');
    await expect(page.getByRole('img', { name: 'График чистого капитала' })).toBeVisible();
    await page.getByRole('button', { name: 'Финансовая книга', exact: true }).click();
    await expect(page.getByRole('heading', { name: 'В книге пока нет счетов' })).toBeVisible();
    await page.getByRole('link', { name: 'Добавить первый счёт' }).click();
    await page.getByRole('checkbox', { name: confirmation }).check();
    await addAccount(page, bank, 'bank');
    await addAccount(page, wallet, 'cash');
    await addAccount(page, loan, 'liability');
    await page.getByRole('link', { name: 'Операции', exact: true }).click();
    const opening = { date: firstOfMonth(-3) };
    await post(page, 'opening', '1000', bank, opening);
    await post(page, 'opening', '100', wallet, opening);
    await post(page, 'opening', '50', loan, opening);
    await post(page, 'expense', '65', bank, { category: 'housing', date: firstOfMonth(-2) });
    await post(page, 'salary', '100', bank, { date: firstOfMonth(-1) });
    await post(page, 'other_income', '25', bank, { category: 'rent', date: firstOfMonth(-1) });
    await post(page, 'expense', '60', bank, { category: 'food', date: firstOfMonth(-1) });
    await post(page, 'salary', '2500', bank, { note: 'Синтетическая зарплата' });
    const expense = await post(page, 'expense', '140', bank, { category: 'food' });
    await post(page, 'expense', '35', bank, { category: 'health' });
    await post(page, 'transfer', '100', bank, { related: wallet });
    await post(page, 'transfer', '40', bank, { related: wallet, fee: '2' });
    await post(page, 'loan_draw', '800', bank, { related: loan });
    await post(page, 'loan_payment', '100', bank, { related: loan });
    await post(page, 'interest_payment', '10', bank, { related: loan });
    await post(page, 'other_income', '65', bank, { category: 'dividends' });

    await page.getByRole('navigation', { name: 'Основная навигация' }).getByRole('link', { name: 'Бюджет' }).click();
    await page.getByRole('button', { name: 'Задать план' }).click();
    await page.getByLabel('Общий план').fill('200');
    await page.getByRole('button', { name: 'Добавить строку' }).click();
    await page.getByLabel('Категория плана 1').selectOption('food');
    await page.getByLabel('Сумма плана 1').fill('150');
    await page.getByRole('button', { name: 'Сохранить бюджет' }).click();
    await expect(page.getByRole('status').filter({ hasText: 'Бюджет сохранён.' })).toBeVisible();
    await expect(page.locator('.budget-fact').first()).toContainText(/Факт187,00/);
    await expect(page.locator('.budget-fact').first()).toContainText(/Остаток13,00/);

    await route('/');
    await expect(amount(page, 'net_worth')).toHaveText(/3\s428,00\sUSD/);
    await expect(amount(page, 'assets')).toHaveText(/4\s178,00\sUSD/);
    await expect(amount(page, 'liabilities')).toHaveText(/750,00\sUSD/);
    await expect(amount(page, 'passive')).toHaveText(/90,00\sUSD/);
    await route('/cash-flow/analytics');
    await page.getByLabel('Основа доходов и расходов').selectOption('cash_received');
    await expect(amount(page, 'income')).toHaveText(/2\s565,00\sUSD/);
    await expect(amount(page, 'cash_flow')).toHaveText(/3\s078,00\sUSD/);
    await expect(amount(page, 'expense')).toHaveText(/187,00\sUSD/);
    await expect(page.getByRole('heading', { name: 'Сравнение периодов' }).locator('..')).toContainText(/Предыдущий период 125,00/);
    await page.getByRole('button', { name: /Продукты/ }).click();
    await expect(page.getByRole('heading', { name: 'Детализация · Продукты' })).toBeVisible();
    await expect(page.locator('#analytics-detail')).toContainText(/140,00\sUSD/);
    await route('/passive-income');
    await expect(amount(page, 'passive_received')).toHaveText(/65,00\sUSD/);
    await expect(amount(page, 'passive_share')).toHaveText(/2,53\s?%/);
    await expect(page.getByRole('button', { name: /Дивиденды/ })).toBeVisible();

    await route('/accounts');
    await page.getByRole('button', { name: `Архивировать счёт ${bank}` }).click();
    await page.getByRole('button', { name: 'Подтвердить архивирование' }).click();
    await expect(page.getByText(bank, { exact: true })).toHaveCount(0);
    await route(`/cash-flow?event=${expense}`);
    await page.getByRole('button', { name: 'Исправить операцию' }).click();
    const correction = page.locator('form.ledger-form');
    const select = correction.getByRole('combobox', { name: 'Счёт', exact: true });
    await expect(select.locator('option:checked')).toContainText(bank);
    await select.selectOption({ label: `${wallet} · USD` });
    await expect(correction.getByRole('checkbox', { name: 'Подтверждаю изменение счёта исходной операции' })).toBeVisible();
    await select.selectOption({ label: `${bank} · USD · В архиве` });
    await correction.locator('input[name="amount"]').fill('150');
    await correction.getByLabel('Причина исправления').fill('Новая сумма синтетического расхода');
    await correction.getByRole('button', { name: 'Сохранить исправление' }).click();
    await expect(page.getByRole('button', { name: `Исправленная запись для № ${expense}` })).toBeVisible();

    await stop(child);
    child = start();
    await serverReady(child, origin);
    await route('/');
    await expect(amount(page, 'net_worth')).toHaveText(/3\s418,00\sUSD/);
    await expect(amount(page, 'assets')).toHaveText(/4\s168,00\sUSD/);
    await expect(amount(page, 'liabilities')).toHaveText(/750,00\sUSD/);
    const balances = page.getByRole('heading', { name: 'Остатки счетов' }).locator('..');
    await expect(balances.getByRole('listitem').filter({ hasText: bank })).toContainText(/3\s928,00\sUSD/);
    await expect(balances.getByRole('listitem').filter({ hasText: bank })).toContainText('архив');
    await expect(balances.getByRole('listitem').filter({ hasText: wallet })).toContainText(/240,00\sUSD/);
    await expect(balances.getByRole('listitem').filter({ hasText: loan })).toContainText(/750,00\sUSD/);
    const result = await page.request.get(`${origin}/api/v1/analytics/dashboard?period=all&basis=cash_received`);
    expect(result.ok()).toBeTruthy();
    expect((await result.json()).metrics.net_worth.value).toBe('341800');
    await route('/budget');
    await expect(page.locator('.budget-fact').first()).toContainText(/Факт197,00/);
    await expect(page.locator('.budget-fact').first()).toContainText(/Остаток3,00/);

    await mkdir(screenshots, { recursive: true });
    for (const theme of ['dark', 'light']) {
      expect((await page.request.patch(`${origin}/api/v1/settings`, { data: { theme } })).ok()).toBeTruthy();
      for (const [width, height] of [[1920, 1080], [1440, 900], [1280, 720], [390, 844]] as const) {
        await page.setViewportSize({ width, height });
        for (const [path, key, title] of [
          ['/', 'dashboard', 'Обзор капитала'],
          ['/cash-flow/analytics', 'cash-flow', 'Доходы и расходы'],
          ['/budget', 'budget', 'Бюджет'],
          ['/passive-income', 'passive-income', 'Пассивный доход'],
        ] as const) {
          await route(path);
          await expect(page.getByRole('heading', { name: title, exact: true })).toBeVisible();
          await expect(page.locator('html')).toHaveAttribute('data-theme', theme);
          if (key === 'cash-flow') await page.getByLabel('Основа доходов и расходов').selectOption('cash_received');
          if (key === 'budget') await expect(page.locator('.budget-fact').first()).toContainText(/Факт197,00/);
          else await expect(page.getByRole('img', { name: /График.*финансовой книги/ }).first()).toBeVisible();
          expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy();
          await page.screenshot({ path: join(screenshots, `analytics-${key}-${width}x${height}-${theme}.png`), fullPage: true, animations: 'disabled' });
        }
      }
    }
    expect(requests).toEqual([]);
    expect(errors).toEqual([]);
  } finally {
    await stop(child);
    await rm(dataDir, { recursive: true, force: true, maxRetries: 4 });
  }
});

test('category changes preserve posted amounts and monthly budgets copy and edit per currency', async ({ page }) => {
  test.setTimeout(90_000);
  page.setDefaultTimeout(8000);
  const dataDir = await mkdtemp(join(tmpdir(), 'atlas-analytics-audit-'));
  const port = await isolatedPort();
  const origin = `http://127.0.0.1:${port}`;
  const child = startBook(port, dataDir);
  const route = (path: string) => page.goto(origin + path);
  const api = (path: string) => `${origin}/api/v1${path}`;
  const postingHeaders = () => ({
    'X-Capital-Atlas-Data': 'synthetic', 'Idempotency-Key': crypto.randomUUID(),
  });

  try {
    await serverReady(child, origin);
    await route('/categories');
    await page.getByRole('checkbox', { name: confirmation }).check();
    const list = page.locator('.analytics-category-group');
    const name = 'Синтетический ремонт';
    await page.getByLabel('Название категории').fill(name);
    await page.getByLabel('Родительская категория').selectOption('housing');
    await page.getByRole('button', { name: 'Создать категорию' }).click();
    await expect(list.getByText(`Жильё / ${name}`, { exact: true })).toBeVisible();
    const category = (await (await page.request.get(api('/analytics/categories'))).json())
      .find((row: { name: string }) => row.name === name).code;
    await page.getByLabel('Тип категории').selectOption('income');
    await page.getByLabel('Название категории').fill('Доход синтетической аренды');
    await page.getByLabel('Родительская категория').selectOption('rent');
    await page.getByLabel('Источник дохода').selectOption('passive');
    await page.getByRole('button', { name: 'Создать категорию' }).click();
    await expect(list.getByText(/Аренда \/ Доход синтетической аренды.*Пассивный/)).toBeVisible();

    async function ledger(path: string, data: object) {
      const response = await page.request.post(api('/ledger' + path), { headers: postingHeaders(), data });
      expect(response.ok(), await response.text()).toBeTruthy();
      return response.json();
    }
    const usd = await ledger('/accounts', { name: 'Бюджетный USD', kind: 'bank' });
    const vnd = await ledger('/accounts', { name: 'Контрольный VND', kind: 'bank', currency_code: 'VND' });
    const effective_date = firstOfMonth(0);
    await ledger('/events', { account_id: usd.id, type: 'opening', amount_minor: '200000', effective_date });
    await ledger('/events', { account_id: usd.id, type: 'expense', amount_minor: '70000', category_code: category, effective_date });
    await ledger('/events', { account_id: vnd.id, type: 'salary', amount_minor: '1', salary_basis: 'net_only', effective_date });
    await ledger('/events', { account_id: vnd.id, type: 'expense', amount_minor: '9007199254740994', category_code: category, effective_date });

    await page.getByRole('button', { name: `Переименовать: ${name}` }).click();
    await page.getByLabel('Новое название').fill('Ремонт после сверки');
    await page.getByRole('button', { name: 'Сохранить название' }).click();
    await page.getByRole('button', { name: 'Архивировать: Ремонт после сверки' }).click();
    await expect(list.getByText('Жильё / Ремонт после сверки', { exact: true })).toHaveCount(0);
    await page.getByRole('checkbox', { name: 'Показывать архивные' }).check();
    await expect(list.getByText('Жильё / Ремонт после сверки · архив', { exact: true })).toBeVisible();
    await mkdir(screenshots, { recursive: true });
    for (const theme of ['dark', 'light']) {
      expect((await page.request.patch(api('/settings'), { data: { theme } })).ok()).toBeTruthy();
      for (const [width, height] of [[1920, 1080], [1440, 900], [1280, 720], [390, 844]] as const) {
        await page.setViewportSize({ width, height });
        await route('/categories');
        await page.getByRole('checkbox', { name: 'Показывать архивные' }).check();
        await expect(list.getByText('Жильё / Ремонт после сверки · архив', { exact: true })).toBeVisible();
        await expect(page.locator('html')).toHaveAttribute('data-theme', theme);
        expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy();
        await page.screenshot({ path: join(screenshots, `integration-categories-${width}x${height}-${theme}.png`), fullPage: true });
      }
    }

    await route('/budget');
    const total = page.locator('.budget-fact').first();
    await expect(total).toContainText(/Факт700,00/);
    await page.getByRole('button', { name: 'Задать план' }).click();
    await page.getByLabel('Общий план').fill('1000');
    await page.getByRole('button', { name: 'Добавить строку' }).click();
    await page.getByLabel('Категория плана 1').selectOption('housing');
    await page.getByLabel('Сумма плана 1').fill('900');
    await page.getByRole('button', { name: 'Сохранить бюджет' }).click();
    await expect(total).toContainText(/Остаток300,00/);
    await expect(total).toContainText(/Исполнение70\s*%/);
    await expect(page.locator('.budget-lines')).toContainText(/Жильё.*Факт700,00/);
    await page.getByRole('button', { name: 'Изменить план' }).click();
    await page.getByLabel('Общий план').fill('600');
    await page.getByRole('button', { name: 'Сохранить бюджет' }).click();
    await expect(total).toContainText(/Превышение100,00/);
    await expect(page.getByText(/Планы по категориям превышают .*300,00/)).toBeVisible();

    await page.getByLabel('Месяц бюджета').fill(firstOfMonth(1).slice(0, 7));
    await page.getByRole('button', { name: 'Скопировать предыдущий месяц' }).click();
    await expect(total).toContainText(/План600,00/);
    await expect(total).toContainText(/Факт0,00/);
    await page.getByRole('button', { name: 'Изменить план' }).click();
    await page.getByLabel('Общий план').fill('1100');
    await page.getByRole('button', { name: 'Сохранить бюджет' }).click();
    await expect(total).toContainText(/План1\s100,00/);
    await page.getByLabel('Валюта бюджета').selectOption('VND');
    await expect(page.getByText('План на этот месяц не задан.')).toBeVisible();
    await expect(total).toContainText(/Факт0\sVND/);

    await route('/cash-flow/analytics');
    await page.getByRole('combobox', { name: 'Валюта', exact: true }).selectOption('VND');
    await page.getByLabel('Основа доходов и расходов').selectOption('cash_received');
    await expect(amount(page, 'expense')).toHaveText(/9\s007\s199\s254\s740\s994\sVND/);
    await expect(amount(page, 'savings_rate')).toHaveText(/−900\s719\s925\s474\s099\s300\s%/);
    await page.getByRole('button', { name: /Ремонт после сверки/ }).click();
    await expect(page.locator('#analytics-detail')).toContainText(/9\s007\s199\s254\s740\s994\sVND/);
  } finally {
    await stop(child);
    await rm(dataDir, { recursive: true, force: true, maxRetries: 4 });
  }
});

test('six-currency book reconciles UI, consolidated valuation and SQLite after exchange corrections', async ({ page }, testInfo) => {
  test.setTimeout(210_000);
  page.setDefaultTimeout(8000);
  const dataDir = await mkdtemp(join(tmpdir(), 'atlas-fx-browser-'));
  const port = await isolatedPort();
  const origin = `http://127.0.0.1:${port}`;
  const api = (path: string) => origin + '/api/v1' + path;
  const route = (path: string) => page.goto(origin + path);
  const [open, moved, close] = [firstOfMonth(-1), firstOfMonth(-1).slice(0, -2) + '02', firstOfMonth(-1).slice(0, -2) + '03'];
  const book = [
    { currency: 'USD', name: 'Банк USD', units: '1000', minor: '101000' },
    { currency: 'USD', name: 'Кошелёк USD', units: '100', minor: '15000' },
    { currency: 'EUR', name: 'Кошелёк EUR', units: '100', minor: '18500' },
    { currency: 'RUB', name: 'Кошелёк RUB', units: '10000', minor: '1000000' },
    { currency: 'UZS', name: 'Кошелёк UZS', units: '1250000', minor: '125000000' },
    { currency: 'THB', name: 'Кошелёк THB', units: '1000', minor: '100000' },
    { currency: 'VND', name: 'Кошелёк VND', units: '2500000', minor: '2500000' },
    { currency: 'EUR', name: 'Долг EUR', units: '50', minor: '4000', kind: 'liability' },
    { currency: 'EUR', name: 'Запасной EUR', units: '1', minor: '100' },
  ];
  const fx = page.locator('[data-fx-metric="net_worth"]');
  const select = (name: string) => page.getByRole('combobox', { name, exact: true });
  const setDate = (value: string) => page.getByLabel('Дата оценки', { exact: true }).fill(value);
  const form = page.locator('form.ledger-form');
  const errors: string[] = [];
  const external: string[] = [];
  page.on('pageerror', (error) => errors.push(error.message));
  page.on('request', (request) => { if (new URL(request.url()).origin !== origin) external.push(request.url()); });
  let child = startBook(port, dataDir);

  async function manual(code: string, rate: string, day: string) {
    await select('Исходная валюта').selectOption(code);
    await setDate(day);
    await page.getByRole('button', { name: 'Добавить ручной курс' }).click();
    await form.locator('input[name="rate"]').fill(rate);
    await form.getByLabel('Источник курса').fill('Синтетическая сводка');
    await form.getByLabel('Основание').fill('Проверка курса по истории');
    await form.getByRole('button', { name: 'Сохранить курс' }).click();
    await expect(page.getByRole('status').filter({ hasText: 'Курс сохранён.' })).toBeVisible();
  }

  async function enterExchange(sold: string, received: string, fee?: string, target = 'Кошелёк EUR') {
    await page.getByRole('button', { name: 'Добавить операцию' }).click();
    await form.getByLabel('Тип операции').selectOption('exchange');
    await select('Со счёта').selectOption({ label: 'Банк USD · USD' });
    await select('На счёт').selectOption({ label: `${target} · EUR` });
    await form.getByLabel('Дата операции').fill(moved);
    await form.locator('input[name="amount"]').fill(sold);
    await form.locator('input[name="received"]').fill(received);
    if (fee) await select('Счёт комиссии').selectOption({ label: 'Кошелёк THB · THB' });
    await form.locator('input[name="fee"]').fill(fee ?? '0');
  }

  async function review() {
    await form.getByRole('button', { name: 'Предварительный просмотр' }).click();
    await expect(form.getByRole('button', { name: 'Подтвердить обмен' })).toBeVisible();
    await expect(form.getByText(/За 1 USD/)).toBeVisible();
  }

  async function finishExchange(suffix: string) {
    const pending = page.waitForResponse((res) => res.request().method() === 'POST' && res.url().includes(suffix));
    await form.getByRole('button', { name: 'Подтвердить обмен' }).click();
    const response = await pending;
    expect(response.ok(), await response.text()).toBeTruthy();
    const data = await response.json();
    const id = data.replacement?.id ?? data.id;
    await expect(page.getByRole('heading', { name: new RegExp(`№ ${id}$`) })).toBeVisible();
    return id;
  }

  async function evaluate() {
    const response = await page.request.get(api(`/fx/valuation?period=custom&start=${moved}&end=${close}`));
    expect(response.ok(), await response.text()).toBeTruthy();
    return response.json();
  }

  try {
    await serverReady(child, origin);
    await page.setViewportSize({ width: 1440, height: 900 });
    await route('/accounts');
    await page.getByRole('checkbox', { name: confirmation }).check();
    for (const row of book) await addAccount(page, row.name, row.kind ?? 'bank', row.currency);
    await route('/cash-flow');
    for (const row of book) await post(page, 'opening', row.units, row.name, { date: open, currency: row.currency });
    await route('/fx-rates');
    await expect(select('Базовая валюта книги')).toHaveValue('USD');
    for (const [code, rate] of [['EUR', '1.1'], ['RUB', '0.01'], ['UZS', '0.00008'], ['THB', '0.03'], ['VND', '0.00004']] as const) {
      await manual(code, rate, open);
    }
    await manual('EUR', '1.2', moved);
    await manual('EUR', '1.3', close);
    await route('/cash-flow');
    await post(page, 'salary', '200', 'Банк USD', { date: moved });
    await post(page, 'expense', '40', 'Банк USD', { date: moved, category: 'food' });
    await post(page, 'transfer', '50', 'Банк USD', { date: moved, related: 'Кошелёк USD' });
    await post(page, 'other_income', '10', 'Кошелёк EUR', { date: moved, currency: 'EUR', category: 'dividends' });
    await post(page, 'loan_payment', '10', 'Кошелёк EUR', { date: moved, currency: 'EUR', related: 'Долг EUR' });

    await enterExchange('100', '80');
    await review();
    const original = await finishExchange('/ledger/events?draft=false');
    await enterExchange('50', '40', '10');
    await review();
    await expect(form.getByText(/Кошелёк THB.*990/)).toBeVisible();
    const withFee = await finishExchange('/ledger/events?draft=false');
    const before = await evaluate();
    expect(before.capital.net_worth.value).toBe('167500');
    expect(before.bridge.components.fees).toBe('-30');
    expect(before.flows.income.value).toBe('21200');

    await route('/');
    await page.getByRole('button', { name: 'Финансовая книга', exact: true }).click();
    await page.getByRole('button', { name: 'В базовой валюте' }).click();
    await expect(fx).toHaveText(/1\s675,00\sUSD/);
    await expect(page.getByRole('heading', { name: 'Валютная структура капитала' }).locator('..').locator(':scope > .fx-structure > li')).toHaveCount(6);

    await route('/fx-rates');
    await setDate(close);
    await page.getByRole('listitem').filter({ hasText: '1,3' }).getByRole('button', { name: 'Исправить курс' }).click();
    await form.locator('input[name="rate"]').fill('1.4');
    await form.getByLabel('Основание').fill('Синтетическая корректировка');
    await form.getByRole('button', { name: 'Сохранить курс' }).click();
    await expect(page.getByRole('status').filter({ hasText: 'Новая версия курса сохранена.' })).toBeVisible();
    await expect(page.getByText(/версия № .*заменена/)).toHaveCount(1);
    expect((await evaluate()).capital.net_worth.value).toBe('169310');

    await route(`/cash-flow?event=${withFee}`);
    await page.getByRole('button', { name: 'Сторнировать', exact: true }).click();
    await page.getByLabel('Причина сторно').fill('Синтетический возврат обмена');
    await page.getByRole('button', { name: 'Подтвердить сторно' }).click();
    await expect(page.getByText('Исходная операция', { exact: false })).toBeVisible();
    expect((await evaluate()).bridge.components.fees).toBe('0');
    await route('/accounts');
    await page.getByRole('button', { name: 'Архивировать счёт Кошелёк EUR' }).click();
    await page.getByRole('button', { name: 'Подтвердить архивирование' }).click();
    await expect(page.getByText('Кошелёк EUR', { exact: true })).toHaveCount(0);

    await route(`/cash-flow?event=${original}`);
    await page.getByRole('button', { name: 'Исправить операцию' }).click();
    await expect(select('На счёт').locator('option:checked')).toHaveText('Кошелёк EUR · EUR · В архиве');
    await select('На счёт').selectOption({ label: 'Запасной EUR · EUR' });
    await expect(form.getByRole('checkbox', { name: 'Подтверждаю изменение счёта исходной операции' })).toBeVisible();
    await select('На счёт').selectOption({ label: 'Кошелёк EUR · EUR · В архиве' });
    await form.getByLabel('Причина исправления').fill('Синтетическая сверка полученной суммы');
    await form.locator('input[name="received"]').fill('85');
    await review();
    const replacement = await finishExchange(`/events/${original}/correction`);
    await expect(page.locator('.ledger-detail dd').getByText('Кошелёк EUR', { exact: true })).toBeVisible();

    await route('/');
    await expect(fx).toHaveText(/1\s694,40\sUSD/);
    await select('Базовая валюта').selectOption('EUR');
    await expect(fx).toHaveText(/1\s274,57\sEUR/);
    await select('Базовая валюта').selectOption('USD');
    await expect(fx).toHaveText(/1\s694,40\sUSD/);

    await stop(child);
    child = startBook(port, dataDir);
    await serverReady(child, origin);
    await route('/');
    await expect(fx).toHaveText(/1\s694,40\sUSD/);
    await expect(page.getByRole('img', { name: 'График капитала в базовой валюте' }).locator('canvas')).toBeVisible();
    const report = await evaluate();
    expect(report.capital.assets.value).toBe('175040');
    expect(report.capital.liabilities.value).toBe('5600');
    expect(report.opening.net_worth.value).toBe('148610');
    expect(report.bridge.components).toMatchObject({ operations: '17200', openings: '0', execution: '200', fees: '0', revaluation: '3430' });
    expect(Object.fromEntries(report.accounts.map((row: { name: string; native_minor: string }) => [row.name, row.native_minor])))
      .toEqual(Object.fromEntries(book.map((row) => [row.name, row.minor])));
    expect(report.accounts.find((row: { name: string }) => row.name === 'Кошелёк EUR')).toMatchObject({ archived: true, native_minor: '18500', base_minor: '25900' });
    const detail = await (await page.request.get(api(`/ledger/events/${replacement}`))).json();
    expect(detail.command).toMatchObject({ amount_minor: '10000', received_minor: '8500' });

    const sqlite = JSON.parse(execFileSync('python', ['-c', `
import json, sqlite3, sys
c = sqlite3.connect(sys.argv[1])
assert c.execute('PRAGMA integrity_check').fetchone() == ('ok',)
assert not c.execute('PRAGMA foreign_key_check').fetchall()
assert not c.execute('SELECT event_id, currency_code FROM journal_lines GROUP BY event_id, currency_code HAVING sum(amount_minor) <> 0').fetchall()
print(json.dumps(dict(c.execute(
    "SELECT a.name, abs(sum(l.amount_minor)) FROM accounts a JOIN journal_lines l ON l.account_id=a.id JOIN financial_events e ON e.id=l.event_id WHERE e.status='posted' AND a.name IN (` + book.map(() => '?').join(',') + `) GROUP BY a.id",
    sys.argv[2:]
))))
`, join(dataDir, 'settings.sqlite3'), ...book.map((row) => row.name)], { encoding: 'utf8' }));
    expect(sqlite).toEqual(Object.fromEntries(book.map((row) => [row.name, Number(row.minor)])));

    for (const theme of ['light', 'dark']) {
      expect((await page.request.patch(api('/settings'), { data: { theme } })).ok()).toBeTruthy();
      for (const [width, height] of [[1920, 1080], [1440, 900], [1280, 720], [390, 844]] as const) {
        await page.setViewportSize({ width, height });
        for (const [name, path] of [['dashboard', '/'], ['rates', '/fx-rates'], ['exchange', '/cash-flow']] as const) {
          await route(path);
          await expect(page.locator('html')).toHaveAttribute('data-theme', theme);
          if (name === 'dashboard') await expect(fx).toHaveText(/1\s694,40\sUSD/);
          else if (name === 'exchange') {
            await enterExchange('100', '80', undefined, 'Запасной EUR');
            await review();
          } else {
            await expect(page.getByRole('heading', { name: 'История котировок' })).toBeVisible();
            await expect(select('Базовая валюта книги')).toHaveValue('USD');
          }
          expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy();
          const image = testInfo.outputPath(`${name}-${width}x${height}-${theme}.png`);
          await page.screenshot({ path: image, fullPage: true, animations: 'disabled' });
          if (name === 'dashboard') {
            await page.getByRole('heading', { name: 'Валютная структура капитала' }).locator('..').screenshot({
              path: testInfo.outputPath(`structure-${width}x${height}-${theme}.png`), animations: 'disabled',
            });
          }
        }
      }
    }
    expect(external).toEqual([]);
    expect(errors).toEqual([]);
  } finally {
    await stop(child);
    await rm(dataDir, { recursive: true, force: true, maxRetries: 4, retryDelay: 100 });
  }
});

test('consolidated filters are keyboard accessible and missing debt is never a complete capital total', async ({ page }) => {
  test.setTimeout(60_000);
  const dataDir = await mkdtemp(join(tmpdir(), 'atlas-fx-audit-browser-'));
  const port = await isolatedPort();
  const origin = `http://127.0.0.1:${port}`;
  const day = firstOfMonth(-1);
  const child = startBook(port, dataDir);
  const unexpected: string[] = [];
  page.on('pageerror', (error) => unexpected.push(error.message));
  const metric = (name: string) => page.locator(`[data-fx-metric="${name}"]`);

  try {
    await serverReady(child, origin);
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto(origin + '/accounts');
    await page.getByRole('checkbox', { name: confirmation }).check();
    await addAccount(page, 'Синтетический резерв', 'bank', 'USD');
    await addAccount(page, 'Синтетический долг', 'liability', 'VND');
    await page.goto(origin + '/cash-flow');
    await post(page, 'opening', '1200', 'Синтетический резерв', { date: day });
    await post(page, 'opening', '9007199254740995', 'Синтетический долг', { date: day, currency: 'VND' });
    await post(page, 'expense', '30', 'Синтетический резерв', { date: day, category: 'food' });
    await page.goto(origin + '/');
    await page.getByRole('button', { name: 'Финансовая книга', exact: true }).click();
    await page.getByRole('button', { name: 'В базовой валюте' }).click();
    await expect(metric('assets')).toHaveText(/1\s170,00\sUSD/);
    await expect(metric('net_worth')).toHaveText('—');
    await expect(metric('net_worth').locator('..')).toContainText(/Известная часть\s1\s170,00\sUSD/);
    await expect(metric('liabilities')).toHaveText('—');

    const disclosure = page.getByText('Фильтры доходов и расходов', { exact: true });
    await disclosure.focus();
    await disclosure.press('Enter');
    await expect(page.getByRole('combobox', { name: 'Валюта операции' })).toBeVisible();
    await page.getByRole('combobox', { name: 'Валюта операции' }).selectOption('USD');
    const requested = page.waitForResponse((response) => response.url().includes('category=food'));
    await page.getByRole('combobox', { name: 'Категория потока' }).selectOption('food');
    expect((await requested).ok()).toBeTruthy();
    await page.getByRole('combobox', { name: 'Тип потока' }).selectOption('expense');
    await expect(metric('expense')).toHaveText(/30,00\sUSD/);
    await expect(metric('net_worth')).toHaveText('—');

    await page.goto(origin + '/fx-rates');
    await page.getByRole('combobox', { name: 'Исходная валюта', exact: true }).selectOption('VND');
    await page.getByLabel('Дата оценки', { exact: true }).fill(day);
    await page.getByRole('button', { name: 'Добавить ручной курс' }).click();
    const rateForm = page.locator('form.ledger-form');
    await rateForm.locator('[name="rate"]').fill('0.00004');
    await rateForm.getByLabel('Источник курса').fill('Синтетический источник');
    await rateForm.getByLabel('Основание').fill('Контроль округления');
    await rateForm.getByRole('button', { name: 'Сохранить курс' }).click();
    await expect(page.getByRole('status').filter({ hasText: 'Курс сохранён.' })).toBeVisible();
    await page.goto(origin + '/');
    await expect(metric('liabilities')).toHaveText(/360\s287\s970\s189,64\sUSD/);
    await expect(page.getByText(/9\s007\s199\s254\s740\s995\sVND/)).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy();
    expect(unexpected).toEqual([]);
  } finally {
    await stop(child);
    await rm(dataDir, { recursive: true, force: true, maxRetries: 4, retryDelay: 100 });
  }
});
