import { Page } from '@playwright/test';

/** Seletores estáveis (data-testid) documentados em docs/DESIGN_SYSTEM.md. */
export const tid = (id: string) => `[data-testid="${id}"]`;

export async function login(page: Page, passcode: string): Promise<void> {
  await page.goto('/entrar');
  await page.locator(tid('login-passcode')).fill(passcode);
  await page.locator(tid('login-submit')).click();
  await page.waitForURL(/\/atendimentos/);
}

export async function submitRequest(page: Page, asset: string, question: string): Promise<void> {
  await page.locator(tid('request-asset')).fill(asset);
  await page.locator(tid('request-question')).fill(question);
  await page.locator(tid('request-submit')).click();
}
