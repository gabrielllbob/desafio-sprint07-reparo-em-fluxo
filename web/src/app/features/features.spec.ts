/**
 * Testes de componente com HttpTestingController (MOCK de HTTP, somente unidade).
 * Provam renderização de estados e interação da UI; não são evidência de integração com o gateway.
 */
import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { LOCALE_ID } from '@angular/core';
import { registerLocaleData } from '@angular/common';
import localePt from '@angular/common/locales/pt';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { RouterTestingHarness } from '@angular/router/testing';
import { routes } from '../app.routes';
import { authInterceptor } from '../core/auth.interceptor';
import { CatalogEntry, ServiceRequest } from '../core/models';
import { UUID_FACTORY } from '../core/request-sender';
import { SessionStore } from '../core/session.store';
import { App } from '../app';
import { validateDraft } from './requests/request-form';

registerLocaleData(localePt, 'pt-BR');

const CATALOG: CatalogEntry[] = [
  { id: 'PROC-CX-01', title: 'Reinício do leitor do caixa', version: 2, text: 'Desligue o leitor por 10 s e teste.', team: 'Frente de loja' },
  { id: 'PROC-RF-02', title: 'Alarme da câmara fria', version: 1, text: 'Verifique a porta.', team: 'Manutenção' },
];

const ESCALATED: ServiceRequest = {
  id: 'RQ-7',
  question: 'Leitor do caixa 3 continua falhando após teste',
  asset: 'CX-003',
  status: 'escalated',
  answer: 'Encaminhado à manutenção. <script>alert(1)</script>',
  sources: [CATALOG[0]],
  ticketId: 'TCK-0042',
  events: [
    { type: 'received', at: '2026-12-07T13:00:00Z' },
    { type: 'answered', at: '2026-12-07T13:00:02Z' },
    { type: 'ticket_created', at: '2026-12-07T13:00:03Z' },
    { type: 'escalated', at: '2026-12-07T13:00:03Z' },
  ],
  provider: 'local:stub',
};

function q<T extends Element = HTMLElement>(root: ParentNode, id: string): T | null {
  return root.querySelector<T>(`[data-testid="${id}"]`);
}
function qa(root: ParentNode, id: string): Element[] {
  return Array.from(root.querySelectorAll(`[data-testid="${id}"]`));
}

let ctl: HttpTestingController | null = null;
beforeEach(() => TestBed.resetTestingModule());
afterEach(() => {
  ctl?.verify();
  ctl = null;
});

async function boot(url: string) {
  TestBed.configureTestingModule({
    providers: [
      provideRouter(routes),
      provideHttpClient(withInterceptors([authInterceptor])),
      provideHttpClientTesting(),
      { provide: LOCALE_ID, useValue: 'pt-BR' },
      { provide: UUID_FACTORY, useValue: () => '11111111-1111-4111-8111-111111111111' },
    ],
  });
  TestBed.inject(SessionStore).start('test-token');
  const http = TestBed.inject(HttpTestingController);
  ctl = http;
  const harness = await RouterTestingHarness.create();
  await harness.navigateByUrl(url);
  return { http, harness, el: harness.routeNativeElement as HTMLElement };
}

async function settle(harness: RouterTestingHarness) {
  harness.detectChanges();
  await harness.fixture.whenStable();
  harness.detectChanges();
}

describe('validateDraft', () => {
  it('valida código do ativo e tamanho da pergunta', () => {
    expect(validateDraft('CX-003', 'Pergunta válida')).toEqual({ asset: null, question: null });
    expect(validateDraft('cx-003', 'Pergunta válida').asset).toBeNull();
    expect(validateDraft('CX3', 'Pergunta válida').asset).toContain('CX-003');
    expect(validateDraft('ABCDE-123', 'Pergunta válida').asset).toBeNull();
    expect(validateDraft('ABCDEF-123', 'Pergunta válida').asset).toBeTruthy();
    expect(validateDraft('', '').question).toBeTruthy();
    expect(validateDraft('CX-003', 'oi').question).toContain('ao menos');
    expect(validateDraft('CX-003', 'ok?').question).toBeNull();
    expect(validateDraft('CX-003', 'x'.repeat(1001)).question).toContain('Limite');
  });
});

describe('Catálogo (página)', () => {
  it('carregando → lista → filtro → vazio → detalhe', async () => {
    const { http, harness, el } = await boot('/catalogo');
    expect(q(el, 'catalog-loading')).not.toBeNull();
    http.expectOne('/api/catalog').flush(CATALOG);
    await settle(harness);

    expect(qa(el, 'catalog-item')).toHaveLength(2);
    expect(q(el, 'catalog-count')!.textContent).toContain('2 de 2');

    const search = q<HTMLInputElement>(el, 'catalog-search')!;
    search.value = 'leitor';
    search.dispatchEvent(new Event('input'));
    await settle(harness);
    expect(qa(el, 'catalog-item')).toHaveLength(1);

    search.value = 'inexistente';
    search.dispatchEvent(new Event('input'));
    await settle(harness);
    expect(q(el, 'catalog-empty')).not.toBeNull();
    q<HTMLButtonElement>(el, 'catalog-clear')!.click();
    await settle(harness);
    expect(qa(el, 'catalog-item')).toHaveLength(2);

    const team = q<HTMLSelectElement>(el, 'catalog-team')!;
    team.value = 'Manutenção';
    team.dispatchEvent(new Event('change'));
    await settle(harness);
    expect(qa(el, 'catalog-item').map((e) => e.getAttribute('data-catalog-id'))).toEqual(['PROC-RF-02']);

    await harness.navigateByUrl('/catalogo/PROC-CX-01');
    await settle(harness);
    const detail = harness.routeNativeElement as HTMLElement;
    expect(q(detail, 'catalog-detail-version')!.textContent).toContain('v2');
    expect(q(detail, 'catalog-detail-text')!.textContent).toContain('10 s');
  });

  it('mostra erro com ação de repetir', async () => {
    const { http, harness, el } = await boot('/catalogo');
    http.expectOne('/api/catalog').flush(null, { status: 503, statusText: 'Unavailable' });
    await settle(harness);
    expect(q(el, 'catalog-error')!.textContent).toContain('503');
    q<HTMLButtonElement>(el, 'catalog-error-retry')!.click();
    http.expectOne('/api/catalog').flush([]);
    await settle(harness);
    expect(q(el, 'catalog-empty')!.textContent).toContain('vazio');
  });
});

describe('Atendimentos (página)', () => {
  it('fila vazia mostra próximo passo', async () => {
    const { http, harness, el } = await boot('/atendimentos');
    expect(q(el, 'requests-loading')).not.toBeNull();
    http.expectOne('/api/requests').flush([]);
    await settle(harness);
    expect(q(el, 'requests-empty')).not.toBeNull();
    expect(q(el, 'detail-empty')).not.toBeNull();
  });

  it('detalhe mostra estado, registro, fontes versionadas e trilha; resposta como texto', async () => {
    const { http, harness, el } = await boot('/atendimentos/RQ-7');
    http.expectOne('/api/requests').flush([ESCALATED]);
    http.expectOne('/api/requests/RQ-7').flush(ESCALATED);
    await settle(harness);

    expect(q(el, 'detail-status')!.getAttribute('data-status')).toBe('escalated');
    expect(q(el, 'detail-ticket')!.textContent).toContain('TCK-0042');
    expect(q(el, 'detail-provider')!.textContent).toContain('local:stub');
    expect(q(el, 'source-item')!.textContent).toContain('v2');
    const answer = q(el, 'detail-answer')!;
    expect(answer.querySelector('script')).toBeNull();
    expect(answer.textContent).toContain('<script>');
    expect(qa(el, 'timeline-event').map((e) => e.getAttribute('data-event-type'))).toEqual([
      'received',
      'answered',
      'ticket_created',
      'escalated',
    ]);
    expect(q(el, 'kpi-escalated')!.textContent).toBe('1');
    expect(q(el, 'request-item')!.getAttribute('aria-current')).toBe('true');
  });

  it('formulário valida, envia com Idempotency-Key e trata conflito 409', async () => {
    const { http, harness, el } = await boot('/atendimentos');
    http.expectOne('/api/requests').flush([]);
    await settle(harness);

    q<HTMLFormElement>(el, 'request-form')!.dispatchEvent(new Event('submit'));
    await settle(harness);
    expect(el.querySelectorAll('[aria-invalid="true"]').length).toBe(2);
    http.expectNone('/api/requests');

    q<HTMLButtonElement>(el, 'example-0')!.click();
    await settle(harness);
    q<HTMLFormElement>(el, 'request-form')!.dispatchEvent(new Event('submit'));
    const post = http.expectOne((r) => r.method === 'POST' && r.url === '/api/requests');
    expect(post.request.headers.get('Idempotency-Key')).toBe('11111111-1111-4111-8111-111111111111');
    expect(post.request.headers.get('Authorization')).toBe('Bearer test-token');
    post.flush({ ...ESCALATED, id: 'RQ-8', status: 'answered' }, { status: 201, statusText: 'Created' });
    await settle(harness);
    http.expectOne('/api/requests/RQ-8').flush({ ...ESCALATED, id: 'RQ-8', status: 'answered' });
    await settle(harness);
    const root = harness.routeNativeElement as HTMLElement;
    expect(q(root, 'request-success')!.textContent).toContain('RQ-8');

    // Repetição idempotente com a mesma chave
    q<HTMLButtonElement>(root, 'request-resend')!.click();
    const replay = http.expectOne((r) => r.method === 'POST');
    expect(replay.request.headers.get('Idempotency-Key')).toBe('11111111-1111-4111-8111-111111111111');
    replay.flush({ ...ESCALATED, id: 'RQ-8', status: 'answered' }, { headers: { 'Idempotent-Replayed': 'true' } });
    await settle(harness);
    expect(q(root, 'replay-result')!.getAttribute('data-same')).toBe('true');

    // Conflito: mesma chave com corpo diferente
    q<HTMLInputElement>(root, 'pin-key')!.click();
    const ta = q<HTMLTextAreaElement>(root, 'request-question')!;
    ta.value = 'Outra pergunta para provocar conflito';
    ta.dispatchEvent(new Event('input'));
    q<HTMLFormElement>(root, 'request-form')!.dispatchEvent(new Event('submit'));
    http.expectOne((r) => r.method === 'POST').flush({ title: 'Idempotency-Key já usada com outro corpo.' }, { status: 409, statusText: 'Conflict' });
    await settle(harness);
    expect(q(root, 'request-error')!.getAttribute('data-code')).toBe('conflict');
  });
});

describe('App (shell)', () => {
  it('sem sessão redireciona ao login e oferece link de pular', async () => {
    TestBed.configureTestingModule({
      providers: [provideRouter(routes), provideHttpClient(), provideHttpClientTesting()],
    });
    const fixture: ComponentFixture<App> = TestBed.createComponent(App);
    const http = TestBed.inject(HttpTestingController);
    http.expectOne('/api/health').flush({ status: 'ok' });
    const harness = await RouterTestingHarness.create();
    await harness.navigateByUrl('/atendimentos');
    expect(TestBed.inject(SessionStore).isAuthenticated()).toBe(false);
    expect((harness.routeNativeElement as HTMLElement).querySelector('[data-testid="login-form"]')).not.toBeNull();
    fixture.detectChanges();
    expect(fixture.nativeElement.querySelector('.rf-skip')).not.toBeNull();
    expect(fixture.nativeElement.querySelector('[data-testid="nav-requests"]')).toBeNull();
  });
});
