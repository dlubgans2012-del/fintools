import { performance } from 'node:perf_hooks';
import { chromium } from '../frontend/node_modules/playwright/index.mjs';

const [, , port, count, mode] = process.argv;
const browser = await chromium.launch({ executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH });
try {
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  await context.addInitScript(({ mode }) => {
    localStorage.setItem('capital-atlas-overview', 'ledger');
    localStorage.setItem('capital-atlas-fx-view', mode);
  }, { mode: mode ?? 'native' });
  const page = await context.newPage();
  const samples = [];
  for (let index = 0; index <= Number(count); index++) {
    const start = performance.now();
    await page.goto(`http://127.0.0.1:${port}/`);
    const chart = mode === 'consolidated' ? 'График капитала в базовой валюте' : 'График капитала финансовой книги';
    await page.getByRole('img', { name: chart }).locator('canvas').waitFor({ state: 'visible', timeout: 30000 });
    if (index) samples.push(Number((performance.now() - start).toFixed(2)));
  }
  process.stdout.write(JSON.stringify(samples));
} finally {
  await browser.close();
}
