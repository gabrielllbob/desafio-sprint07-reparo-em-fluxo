/**
 * Cenários de demonstração (PLANO.md) exercitados no navegador CONTRA OS SERVIÇOS REAIS.
 * Sem mocks. Requer E2E_PASSCODE; sem ele, os testes são pulados (não "passam" falsamente).
 * As perguntas de recuperação não levam marcadores de teste: a chave UUID isola as requisições.
 */
import { expect, test } from '@playwright/test';
import { login, submitRequest, tid } from '../selectors';

const PASSCODE = process.env['E2E_PASSCODE'] ?? '';
const RUN = Date.now().toString(36);

test.skip(!PASSCODE, 'Defina E2E_PASSCODE para rodar contra os serviços reais.');

test.describe.configure({ mode: 'serial' });

test.beforeEach(async ({ page }) => {
  await login(page, PASSCODE);
});

test('sessão e saúde: token em memória, API ok, recarregar exige nova sessão', async ({ page }) => {
  await expect(page.locator(tid('health-badge'))).toHaveAttribute('data-health', 'ok');
  const stored = await page.evaluate(() => JSON.stringify({ ...localStorage }) + JSON.stringify({ ...sessionStorage }));
  expect(stored).not.toMatch(/ey[A-Za-z0-9_-]{10,}\./); // nenhum JWT persistido
  await page.reload();
  await expect(page.locator(tid('login-form'))).toBeVisible();
});

test('senha inválida mostra erro acessível', async ({ page }) => {
  await page.locator(tid('session-end')).click();
  await page.locator(tid('login-passcode')).fill(`invalido-${RUN}`);
  await page.locator(tid('login-submit')).click();
  await expect(page.locator(tid('login-error'))).toBeVisible();
});

test('entrada inválida é tratada antes do envio', async ({ page }) => {
  await submitRequest(page, 'CX3', 'oi');
  await expect(page.locator('[aria-invalid="true"]')).toHaveCount(2);
});

test('cenário 1 · política de reinício responde com fonte versionada', async ({ page }) => {
  await submitRequest(page, 'CX-003', 'Qual é a política para reiniciar o leitor do caixa?');
  await expect(page.locator(tid('request-success'))).toBeVisible();
  const detail = page.locator(tid('request-detail'));
  await expect(detail.locator(tid('detail-status'))).toHaveAttribute('data-status', 'answered');
  await expect(detail.locator(tid('source-item')).first()).toContainText(/v\S+/);
  await expect(detail.locator(tid('timeline-event')).first()).toBeVisible();
  await expect(detail.locator(tid('detail-provider'))).not.toHaveText('');
});

test('cenário 2 · falha persistente cria registro de manutenção', async ({ page }) => {
  await submitRequest(
    page,
    'CX-003',
    'O leitor do caixa 3 continua sem ler códigos mesmo depois de reiniciado e testado.',
  );
  const detail = page.locator(tid('request-detail'));
  await expect(detail.locator(tid('detail-status'))).toHaveAttribute('data-status', 'escalated');
  await expect(detail.locator(tid('detail-ticket')).locator('code')).toBeVisible();
});

test('cenário 3 · pergunta fora do corpus é encaminhada para revisão', async ({ page }) => {
  await submitRequest(page, 'CX-001', 'Qual é o prazo de garantia do ar-condicionado da loja?');
  const detail = page.locator(tid('request-detail'));
  await expect(detail.locator(tid('detail-status'))).toHaveAttribute('data-status', 'escalated');
});

test('cenário 4 · mesma chave e corpo não duplica; corpo diferente dá conflito', async ({ page }) => {
  await submitRequest(page, 'CX-003', 'Qual é a política para reiniciar o leitor do caixa?');
  await expect(page.locator(tid('request-success'))).toBeVisible();
  const before = await page.locator(tid('request-item')).count();
  await page.locator(tid('request-resend')).click();
  await expect(page.locator(tid('replay-result'))).toHaveAttribute('data-same', 'true');
  await expect(page.locator(tid('request-item'))).toHaveCount(before);

  await page.locator('summary', { hasText: 'idempotência' }).click();
  await page.locator(tid('pin-key')).check();
  await submitRequest(page, 'CX-003', `Pergunta diferente com a mesma chave (conflito ${RUN})`);
  await expect(page.locator(tid('request-error'))).toHaveAttribute('data-code', 'conflict');
});

test('catálogo · consulta textual, filtro e versão vigente', async ({ page }) => {
  await page.locator(tid('nav-catalog')).click();
  await expect(page.locator(tid('catalog-item')).first()).toBeVisible();
  const total = await page.locator(tid('catalog-item')).count();
  await page.locator(tid('catalog-search')).fill('leitor');
  const filtered = await page.locator(tid('catalog-item')).count();
  expect(filtered).toBeGreaterThan(0);
  expect(filtered).toBeLessThanOrEqual(total);
  await page.locator(tid('catalog-item')).first().click();
  await expect(page.locator(tid('catalog-detail-version'))).toHaveText(/v\S+/);
  await page.locator(tid('catalog-search')).fill(`zzz-inexistente-${RUN}`);
  await expect(page.locator(tid('catalog-empty'))).toBeVisible();
});

test('teclado · link de pular e navegação com foco visível', async ({ page }) => {
  // Uma carga inicial começa no documento. Após login, a SPA direciona o foco ao título.
  await page.goto('/entrar');
  await expect(page.locator(tid('login-form'))).toBeVisible();
  await page.keyboard.press('Tab');
  await expect(page.locator('.rf-skip')).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(page.locator('#conteudo')).toBeFocused();
});
