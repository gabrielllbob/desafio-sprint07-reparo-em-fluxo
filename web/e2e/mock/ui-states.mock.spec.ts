/**
 * ⚠ MOCK — TESTE DE INTERFACE ISOLADO.
 * Todas as respostas de /api abaixo são FIXTURES SINTÉTICAS servidas por page.route; nenhum gateway,
 * IA ou banco é exercitado. Serve para verificar estados (carregando/erro/vazio/sucesso), foco,
 * contraste e layout responsivo. NÃO usar como evidência de integração do projeto.
 */
import { expect, Page, Route, test } from '@playwright/test';
import { login, tid } from '../selectors';

const MOCK_SOURCE = { id: 'MOCK-PROC-1', title: '[MOCK] Reinício do leitor', version: 2, text: '[MOCK] texto sintético.', team: 'Frente de loja' };
const MOCK_ITEM = {
  id: 'MOCK-RQ-1',
  question: '[MOCK] pergunta sintética',
  asset: 'CX-003',
  status: 'escalated',
  answer: '[MOCK] resposta sintética',
  sources: [MOCK_SOURCE],
  ticketId: 'MOCK-TCK-1',
  events: [
    { type: 'received', at: '2026-12-07T13:00:00Z' },
    { type: 'provider_retry', at: '2026-12-07T13:00:01Z' },
    { type: 'ticket_created', at: '2026-12-07T13:00:02Z' },
    { type: 'escalated', at: '2026-12-07T13:00:02Z' },
  ],
  provider: 'mock',
};

interface MockState {
  requests: 'ok' | 'empty' | 'error' | 'slow';
}

async function mockApi(page: Page, state: MockState): Promise<void> {
  await page.route('**/api/**', async (route: Route) => {
    const url = new URL(route.request().url());
    const json = (body: unknown, status = 200) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) });
    switch (`${route.request().method()} ${url.pathname}`) {
      case 'GET /api/health':
        return json({ status: 'ok' });
      case 'POST /api/session':
        return json({ token: 'mock.jwt.token' });
      case 'GET /api/catalog':
        return json([MOCK_SOURCE]);
      case 'GET /api/requests':
        if (state.requests === 'error') return json({ title: 'mock' }, 503);
        if (state.requests === 'empty') return json([]);
        if (state.requests === 'slow') {
          await new Promise((r) => setTimeout(r, 1500));
          return json([MOCK_ITEM]);
        }
        return json([MOCK_ITEM]);
      case 'GET /api/requests/MOCK-RQ-1':
        return json(MOCK_ITEM);
      default:
        return json({ title: 'not mocked' }, 404);
    }
  });
}

test('MOCK · estados: carregando → sucesso, vazio, erro com repetir', async ({ page }) => {
  await mockApi(page, { requests: 'slow' });
  await login(page, 'mock');
  await expect(page.locator(tid('requests-loading'))).toBeVisible();
  await expect(page.locator(tid('request-item'))).toHaveCount(1);

  await page.unrouteAll();
  await mockApi(page, { requests: 'empty' });
  await page.locator(tid('requests-refresh')).click();
  await expect(page.locator(tid('requests-empty'))).toBeVisible();

  await page.unrouteAll();
  await mockApi(page, { requests: 'error' });
  await page.locator(tid('session-end')).click();
  await login(page, 'mock');
  await expect(page.locator(tid('requests-error'))).toContainText('503');
  await expect(page.locator(tid('requests-error-retry'))).toBeVisible();
});

test('MOCK · detalhe com trilha e foco movido ao título do detalhe', async ({ page }) => {
  await mockApi(page, { requests: 'ok' });
  await login(page, 'mock');
  await page.locator(tid('request-item')).first().click();
  await expect(page.locator(tid('timeline-event'))).toHaveCount(4);
  await expect(page.locator('#detail-title')).toBeFocused();
});

test('MOCK · contraste AA dos elementos de texto principais', async ({ page }) => {
  await mockApi(page, { requests: 'ok' });
  await login(page, 'mock');
  await page.locator(tid('request-item')).first().click();
  await expect(page.locator(tid('timeline-event')).first()).toBeVisible();
  const failures = await page.evaluate(() => {
    const parse = (c: string) => (c.match(/[\d.]+/g) ?? []).map(Number);
    const lum = ([r, g, b]: number[]) => {
      const f = (v: number) => {
        v /= 255;
        return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
      };
      return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
    };
    const bgOf = (el: Element | null): number[] => {
      while (el) {
        const c = parse(getComputedStyle(el).backgroundColor);
        if (c.length >= 3 && (c[3] ?? 1) > 0.9) return c;
        el = el.parentElement;
      }
      return [243, 240, 232];
    };
    const sel = '.rf-badge, .rf-btn, .rf-field__label, .rf-field__help, .rf-queue__meta, .rf-eyebrow, .rf-track__label, .rf-track__meta, .rf-nav a, .rf-tag, .rf-chip, h1, h2, h3, p';
    const out: string[] = [];
    document.querySelectorAll(sel).forEach((el) => {
      if (!(el as HTMLElement).offsetParent || !el.textContent?.trim()) return;
      const fg = parse(getComputedStyle(el).color);
      const bg = bgOf(el);
      const [a, b] = [lum(fg), lum(bg)].sort((x, y) => y - x);
      const ratio = (a + 0.05) / (b + 0.05);
      if (ratio < 4.5) out.push(`${el.className || el.tagName}: ${ratio.toFixed(2)}`);
    });
    return out;
  });
  expect(failures).toEqual([]);
});

test('MOCK · sem rolagem horizontal e navegação por teclado', async ({ page }) => {
  await mockApi(page, { requests: 'ok' });
  await login(page, 'mock');
  await expect(page.locator(tid('request-item'))).toHaveCount(1);
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBeLessThanOrEqual(0);

  await page.locator(tid('nav-catalog')).focus();
  await page.keyboard.press('Enter');
  await expect(page).toHaveURL(/\/catalogo/);
  await expect(page.locator('h1')).toBeFocused();
  const outline = await page.locator(tid('nav-requests')).evaluate((el) => {
    (el as HTMLElement).focus();
    return getComputedStyle(el).outlineStyle;
  });
  expect(outline).not.toBe('none');
});
