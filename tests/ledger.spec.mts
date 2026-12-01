import { mkdir } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { expect, test, type Page } from '../frontend/browser-test';

test.use({ locale: 'ru-RU' });

const screenshots = fileURLToPath(new URL('../artifacts/screenshots/', import.meta.url));
const navigation = (page: Page) => page.getByRole('navigation', { name: 'Финансовая книга' });
const mode = (page: Page) => page.getByRole('checkbox', { name: 'Подтверждаю, что использую синтетические данные' });
const accountRow = (page: Page, name: string) => page.getByRole('region', { name: 'Мои счета' }).getByRole('listitem').filter({ hasText: name });

async function addAccount(page: Page, name: string, kind: string, currency = 'USD') {
  await page.getByRole('button', { name: 'Добавить счёт' }).click();
  await page.getByLabel('Название счёта').fill(name);
  await page.getByRole('combobox', { name: 'Тип счёта' }).selectOption(kind);
  await page.getByRole('combobox', { name: 'Валюта', exact: true }).selectOption(currency);
  await page.getByRole('button', { name: 'Сохранить счёт' }).click();
  await expect(accountRow(page, name)).toBeVisible();
}

async function addEvent(page: Page, kind: string, amount: string, source: string, opts: {
  target?: string; text?: string; fee?: string; interest?: string; category?: string; draft?: boolean
} = {}) {
  await page.getByRole('button', { name: 'Добавить операцию' }).click();
  const form = page.locator('form.ledger-form');
  await form.getByRole('combobox', { name: 'Тип операции' }).selectOption(kind);
  await form.getByRole('combobox', { name: kind === 'transfer' ? 'Со счёта' : 'Счёт', exact: true }).selectOption({ label: source });
  if (opts.target) await form.getByRole('combobox', { name: kind === 'transfer' ? 'На счёт' : 'Счёт обязательств', exact: true }).selectOption({ label: opts.target });
  await form.locator('input[name=amount]').fill(amount);
  if (opts.fee) await form.getByLabel('Комиссия').fill(opts.fee);
  if (opts.interest) await form.getByLabel('Проценты', { exact: true }).fill(opts.interest);
  if (opts.category) await form.getByRole('combobox', { name: 'Категория' }).selectOption(opts.category);
  if (opts.text) await form.getByLabel('Примечание').fill(opts.text);
  const result = page.waitForResponse((response) => response.url().includes('/ledger/events?draft=') && response.request().method() === 'POST');
  await form.getByRole('button', { name: opts.draft ? 'Сохранить черновик' : 'Провести операцию' }).click();
  const response = await result;
  expect(response.ok(), await response.text()).toBeTruthy();
  const { id } = await response.json();
  await expect(page.getByRole('heading', { name: new RegExp(`№ ${id}$`) })).toBeVisible();
  return id;
}

test('users reconcile an opening balance, salary, expense, transfer and loan through the browser', async ({ page, request }) => {
  await request.patch('/api/v1/settings', { data: { theme: 'dark', sidebar_collapsed: false } });
  await page.setViewportSize({ width: 1440, height: 900 });
  const external: string[] = [];
  const errors: string[] = [];
  page.on('request', (request) => { if (new URL(request.url()).origin !== 'http://127.0.0.1:4174') external.push(request.url()); });
  page.on('pageerror', (error) => errors.push(error.message));
  await page.goto('/accounts');
  await expect(page.getByRole('button', { name: 'Добавить счёт' })).toBeDisabled();
  await mode(page).check();
  await addAccount(page, 'Банк Спутник', 'bank');
  await addAccount(page, 'Кошелёк Север', 'cash');
  await addAccount(page, 'Кредит Маяк', 'liability');
  await navigation(page).getByRole('link', { name: 'Операции' }).click();
  const bank = 'Банк Спутник · USD';
  const wallet = 'Кошелёк Север · USD';
  const loan = 'Кредит Маяк · USD';
  await addEvent(page, 'opening', '1000,00', bank);
  await addEvent(page, 'salary', '2500,00', bank, { text: 'Синтетическая зарплата' });
  const expense = await addEvent(page, 'expense', '148.00', bank, { category: 'food', text: 'Продукты за неделю' });
  await addEvent(page, 'transfer', '300.00', bank, { target: wallet, fee: '2.00' });
  await addEvent(page, 'loan_draw', '800.00', bank, { target: loan });
  await addEvent(page, 'loan_payment', '100.00', bank, { target: loan, interest: '10.00' });

  await page.getByText('Сформированные проводки', { exact: true }).click();
  const paymentDetails = page.getByRole('region', { name: /Погашение кредита №/ });
  await expect(paymentDetails.getByText('Погашение основного долга', { exact: true })).toHaveCount(2);
  await expect(paymentDetails.getByText('Проценты по кредиту', { exact: true })).toBeVisible();
  await mkdir(screenshots, { recursive: true });
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: `${screenshots}/ledger-desktop-dark-operations.png`, fullPage: true, animations: 'disabled' });

  await navigation(page).getByRole('link', { name: 'Счета' }).click();
  await expect(accountRow(page, 'Банк Спутник').getByTestId('account-balance')).toHaveText(/3\s740,00\sUSD/);
  await expect(accountRow(page, 'Кошелёк Север').getByTestId('account-balance')).toHaveText(/300,00\sUSD/);
  await expect(accountRow(page, 'Кредит Маяк').getByTestId('account-balance')).toHaveText(/700,00\sUSD/);
  const summary = page.getByRole('region', { name: 'Сверка по валютам' });
  await expect(summary).toContainText(/Активы4\s040,00/);
  await expect(summary).toContainText(/Обязательства700,00/);
  await expect(summary).toContainText(/Чистый капитал3\s340,00/);
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: `${screenshots}/ledger-desktop-dark-accounts.png`, fullPage: true, animations: 'disabled' });

  await accountRow(page, 'Банк Спутник').getByRole('link', { name: 'История' }).click();
  await page.getByRole('combobox', { name: 'Тип в истории' }).selectOption('expense');
  await expect(page.getByRole('button', { name: /Расход.*Банк Спутник/ })).toHaveCount(1);
  await page.getByRole('button', { name: /Расход.*Банк Спутник/ }).click();
  await expect(page.getByRole('heading', { name: `Расход № ${expense}` })).toBeVisible();
  await page.getByRole('button', { name: 'Исправить операцию' }).click();
  const correction = page.locator('form.ledger-form');
  await expect(correction.locator('input[name=amount]')).toHaveValue('148.00');
  await correction.locator('input[name=amount]').fill('150.00');
  await correction.getByLabel('Причина исправления').fill('Уточнена сумма');
  await correction.getByRole('button', { name: 'Сохранить исправление' }).click();
  await expect(page.getByRole('button', { name: `Исправленная запись для № ${expense}` })).toBeVisible();
  await navigation(page).getByRole('link', { name: 'Счета' }).click();
  await expect(accountRow(page, 'Банк Спутник').getByTestId('account-balance')).toHaveText(/3\s738,00\sUSD/);
  await page.getByRole('button', { name: 'Архивировать счёт Кошелёк Север' }).click();
  await page.getByRole('button', { name: 'Подтвердить архивирование' }).click();
  await expect(accountRow(page, 'Кошелёк Север')).toHaveCount(0);
  await page.getByRole('checkbox', { name: 'Показать архивные счета' }).check();
  await expect(accountRow(page, 'Кошелёк Север')).toContainText('300,00');
  expect(external).toEqual([]);
  expect(errors).toEqual([]);
});

test.describe('mobile ledger', () => {
  test.use({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });

  test('posts a large draft exactly and keeps both views usable in the light theme', async ({ page, request }) => {
    await request.patch('/api/v1/settings', { data: { theme: 'light', sidebar_collapsed: false } });
    await page.goto('/');
    await page.getByRole('button', { name: 'Открыть меню' }).tap();
    await page.getByRole('dialog').getByRole('link', { name: 'Счета', exact: true }).tap();
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'light');
    await mode(page).check();
    await addAccount(page, 'Резерв Тест', 'bank', 'VND');
    await navigation(page).getByRole('link', { name: 'Операции' }).tap();
    const id = await addEvent(page, 'opening', '9007199254740993', 'Резерв Тест · VND', { draft: true });
    const draft = page.getByRole('region', { name: `Начальный остаток № ${id}` });
    await expect(draft.getByText('Черновик', { exact: true })).toBeVisible();
    await draft.getByRole('button', { name: 'Провести черновик' }).tap();
    await expect(draft.getByText('Проведена')).toBeVisible();
    await expect(page.getByRole('button', { name: /Начальный остаток.*Резерв Тест/ })).toContainText(/9\s007\s199\s254\s740\s993\sVND/);
    await page.getByRole('combobox', { name: 'Фильтр по счёту' }).selectOption({ label: 'Резерв Тест' });
    await expect(page.locator('.ledger-event')).toHaveCount(1);
    await mkdir(screenshots, { recursive: true });
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.screenshot({ path: `${screenshots}/ledger-mobile-light-operations.png`, fullPage: true, animations: 'disabled' });
    await navigation(page).getByRole('link', { name: 'Счета' }).tap();
    await expect(accountRow(page, 'Резерв Тест').getByTestId('account-balance')).toHaveText(/9\s007\s199\s254\s740\s993\sVND/);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.screenshot({ path: `${screenshots}/ledger-mobile-light-accounts.png`, fullPage: true, animations: 'disabled' });
  });
});

test('keeps an archived expense on its original account during correction', async ({ page, request }) => {
  await request.patch('/api/v1/settings', { data: { theme: 'dark', sidebar_collapsed: false } });
  await page.goto('/accounts');
  await mode(page).check();
  await addAccount(page, 'Банк Архивный', 'bank');
  await addAccount(page, 'Кошелёк Контроль', 'cash');
  await navigation(page).getByRole('link', { name: 'Операции' }).click();
  await addEvent(page, 'opening', '1000.00', 'Банк Архивный · USD');
  await addEvent(page, 'opening', '300.00', 'Кошелёк Контроль · USD');
  const id = await addEvent(page, 'expense', '149.75', 'Банк Архивный · USD', { category: 'food' });

  await navigation(page).getByRole('link', { name: 'Счета' }).click();
  await page.getByRole('button', { name: 'Архивировать счёт Банк Архивный' }).click();
  await page.getByRole('button', { name: 'Подтвердить архивирование' }).click();
  await expect(accountRow(page, 'Банк Архивный')).toHaveCount(0);
  await page.goto(`/cash-flow?event=${id}`);
  await page.getByRole('button', { name: 'Исправить операцию' }).click();
  const form = page.locator('form.ledger-form');
  await expect(form.getByRole('combobox', { name: 'Счёт', exact: true }).locator('option:checked')).toContainText('Банк Архивный');
  await form.getByLabel('Причина исправления').fill('Ошибка суммы');
  await form.locator('input[name=amount]').fill('148.75');
  const response = page.waitForResponse((r) => r.url().endsWith(`/ledger/events/${id}/correction`));
  await form.getByRole('button', { name: 'Сохранить исправление' }).click();
  const corrected = await response;
  expect(corrected.ok(), await corrected.text()).toBeTruthy();
  const { reversal, replacement } = await corrected.json();
  expect(reversal.lines.find((line: { account_name: string }) => line.account_name === 'Банк Архивный').amount_minor).toBe('14975');
  expect(replacement.lines.find((line: { account_name: string }) => line.account_name === 'Банк Архивный').amount_minor).toBe('-14875');
  expect(replacement.lines.some((line: { account_name: string }) => line.account_name === 'Кошелёк Контроль')).toBe(false);
  await navigation(page).getByRole('link', { name: 'Счета' }).click();
  await page.getByRole('checkbox', { name: 'Показать архивные счета' }).check();
  await expect(accountRow(page, 'Банк Архивный').getByTestId('account-balance')).toHaveText(/851,25\sUSD/);
  await expect(accountRow(page, 'Кошелёк Контроль').getByTestId('account-balance')).toHaveText(/300,00\sUSD/);
});

test('includes hidden archived accounts in totals after an expense is corrected', async ({ page }) => {
  await page.goto('/accounts');
  await mode(page).check();
  await addAccount(page, 'Банк Сверка', 'bank', 'THB');
  await addAccount(page, 'Кошелёк Сверка', 'cash', 'THB');
  await navigation(page).getByRole('link', { name: 'Операции' }).click();
  await addEvent(page, 'opening', '1000.00', 'Банк Сверка · THB');
  await addEvent(page, 'opening', '300.00', 'Кошелёк Сверка · THB');
  const id = await addEvent(page, 'expense', '149.75', 'Банк Сверка · THB', { category: 'food' });

  await navigation(page).getByRole('link', { name: 'Счета' }).click();
  const totals = page.getByRole('region', { name: 'Сверка по валютам' })
    .getByRole('article').filter({ has: page.getByText('THB', { exact: true }) });
  await expect(totals).toContainText(/Чистый капитал1\s150,25/);
  await page.getByRole('button', { name: 'Архивировать счёт Банк Сверка' }).click();
  await page.getByRole('button', { name: 'Подтвердить архивирование' }).click();
  await expect(accountRow(page, 'Банк Сверка')).toHaveCount(0);
  await expect(totals).toContainText(/Чистый капитал1\s150,25/);

  await page.goto(`/cash-flow?event=${id}`);
  await page.getByRole('button', { name: 'Исправить операцию' }).click();
  const form = page.locator('form.ledger-form');
  const source = form.getByRole('combobox', { name: 'Счёт', exact: true });
  await expect(source.locator('option:checked')).toContainText('Банк Сверка');
  await source.selectOption({ label: 'Кошелёк Сверка · THB' });
  await expect(form.getByRole('checkbox', { name: 'Подтверждаю изменение счёта исходной операции' })).not.toBeChecked();
  await expect(form.getByRole('checkbox', { name: 'Подтверждаю изменение счёта исходной операции' })).toHaveJSProperty('required', true);
  await source.selectOption({ label: 'Банк Сверка · THB · В архиве' });
  await expect(form.getByRole('checkbox', { name: 'Подтверждаю изменение счёта исходной операции' })).toHaveCount(0);
  await form.getByLabel('Причина исправления').fill('Сверка суммы расхода');
  await form.locator('input[name=amount]').fill('148.75');
  await form.getByRole('button', { name: 'Сохранить исправление' }).click();
  await expect(page.getByRole('button', { name: `Исправленная запись для № ${id}` })).toBeVisible();

  await navigation(page).getByRole('link', { name: 'Счета' }).click();
  await expect(accountRow(page, 'Банк Сверка')).toHaveCount(0);
  await expect(totals).toContainText(/Чистый капитал1\s151,25/);
  await page.getByRole('checkbox', { name: 'Показать архивные счета' }).check();
  await expect(accountRow(page, 'Банк Сверка').getByTestId('account-balance')).toHaveText(/851,25\sTHB/);
  await expect(accountRow(page, 'Кошелёк Сверка').getByTestId('account-balance')).toHaveText(/300,00\sTHB/);
});
