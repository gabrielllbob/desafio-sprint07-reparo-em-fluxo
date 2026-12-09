import { defineConfig, devices } from '@playwright/test';

/**
 * E2E CONTRA SERVIÇOS REAIS (gateway .NET :5087 + IA :8057 + SPA :4200 com proxy /api).
 * Esta configuração NÃO sobe nem simula serviços: inicie-os antes.
 *   E2E_PASSCODE   passe de demonstração configurado no gateway (obrigatório; nunca versionar)
 *   E2E_BASE_URL   padrão http://127.0.0.1:4200
 *   E2E_CHANNEL    navegador instalado (msedge | chrome); padrão msedge
 */
const channel = process.env['E2E_CHANNEL'] ?? 'msedge';

export default defineConfig({
  testDir: './e2e/real',
  timeout: 90_000,
  expect: { timeout: 30_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [['list'], ['html', { open: 'never', outputFolder: 'e2e-report/real' }]],
  outputDir: 'test-results/real',
  use: {
    baseURL: process.env['E2E_BASE_URL'] ?? 'http://127.0.0.1:4200',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [
    { name: 'desktop', use: { ...devices['Desktop Chrome'], channel, viewport: { width: 1366, height: 900 } } },
    { name: 'mobile', use: { ...devices['Pixel 7'], channel } },
  ],
});
