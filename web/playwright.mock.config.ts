import { defineConfig, devices } from '@playwright/test';

/**
 * ⚠ E2E COM MOCK DE REDE (page.route) — verifica apenas a INTERFACE (estados, foco, contraste,
 * layout responsivo). Não é evidência de integração com gateway/IA e suas capturas não devem
 * ser usadas como prova do projeto. Sobe `ng serve` próprio na porta 4310.
 */
const channel = process.env['E2E_CHANNEL'] ?? 'msedge';
const port = 4310;

export default defineConfig({
  testDir: './e2e/mock',
  timeout: 60_000,
  workers: 1,
  reporter: [['list']],
  outputDir: 'test-results/mock',
  use: {
    baseURL: `http://127.0.0.1:${port}`,
    trace: 'off',
    screenshot: 'off',
  },
  webServer: {
    command: `node ./node_modules/@angular/cli/bin/ng.js serve --port ${port} --host 127.0.0.1 --no-hmr`,
    url: `http://127.0.0.1:${port}`,
    reuseExistingServer: false,
    timeout: 180_000,
  },
  projects: [
    { name: 'mock-desktop', use: { ...devices['Desktop Chrome'], channel, viewport: { width: 1366, height: 900 } } },
    { name: 'mock-mobile', use: { ...devices['Pixel 7'], channel } },
  ],
});
