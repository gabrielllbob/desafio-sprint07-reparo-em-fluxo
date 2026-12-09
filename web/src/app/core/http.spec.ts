/**
 * Testes unitários de HTTP com HttpTestingController (test double do Angular).
 * Validam o contrato do cliente (cabeçalhos, rotas, tratamento de erro); não exercitam o gateway real.
 */
import { HttpErrorResponse, provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideRouter, Router } from '@angular/router';
import { TimeoutError } from 'rxjs';
import { ApiClient } from './api.client';
import { authInterceptor, isPublicApiUrl } from './auth.interceptor';
import { describeHttpError } from './http-error';
import { RequestSender, UUID_FACTORY } from './request-sender';
import { SessionStore } from './session.store';

let ctl: HttpTestingController | null = null;
beforeEach(() => TestBed.resetTestingModule());
afterEach(() => {
  ctl?.verify();
  ctl = null;
});

function setup() {
  let n = 0;
  TestBed.configureTestingModule({
    providers: [
      provideRouter([]),
      provideHttpClient(withInterceptors([authInterceptor])),
      provideHttpClientTesting(),
      { provide: UUID_FACTORY, useValue: () => `00000000-0000-4000-8000-00000000000${++n}` },
    ],
  });
  ctl = TestBed.inject(HttpTestingController);
  return {
    http: ctl,
    api: TestBed.inject(ApiClient),
    session: TestBed.inject(SessionStore),
    sender: TestBed.inject(RequestSender),
  };
}

describe('SessionStore', () => {
  it('guarda o token apenas em memória', () => {
    const { session } = setup();
    const before = { ls: localStorage.length, ss: sessionStorage.length };
    session.start('  tok  ');
    expect(session.token()).toBe('tok');
    expect(session.isAuthenticated()).toBe(true);
    expect(localStorage.length).toBe(before.ls);
    expect(sessionStorage.length).toBe(before.ss);
    session.end('expired');
    expect(session.isAuthenticated()).toBe(false);
    expect(session.lastEndReason()).toBe('expired');
  });

  it('recusa token vazio', () => {
    const { session } = setup();
    expect(() => session.start('  ')).toThrow();
  });
});

describe('authInterceptor', () => {
  it('identifica rotas públicas', () => {
    expect(isPublicApiUrl('/api/health')).toBe(true);
    expect(isPublicApiUrl('/api/session')).toBe(true);
    expect(isPublicApiUrl('/api/requests')).toBe(false);
  });

  it('anexa Bearer às rotas protegidas e não às públicas', () => {
    const { http, api, session } = setup();
    session.start('abc');
    api.listRequests().subscribe();
    api.health().subscribe();
    api.createSession('x').subscribe();
    expect(http.expectOne('/api/requests').request.headers.get('Authorization')).toBe('Bearer abc');
    expect(http.expectOne('/api/health').request.headers.has('Authorization')).toBe(false);
    expect(http.expectOne('/api/session').request.headers.has('Authorization')).toBe(false);
  });

  it('encerra a sessão e volta ao login em 401', async () => {
    const { http, api, session } = setup();
    const router = TestBed.inject(Router);
    const nav = vi.spyOn(router, 'navigate').mockResolvedValue(true);
    session.start('abc');
    let status = 0;
    api.catalog().subscribe({ error: (e: HttpErrorResponse) => (status = e.status) });
    http.expectOne('/api/catalog').flush({ title: 'no' }, { status: 401, statusText: 'Unauthorized' });
    expect(status).toBe(401);
    expect(session.isAuthenticated()).toBe(false);
    expect(nav).toHaveBeenCalledWith(['/entrar'], { queryParams: { motivo: 'expirada' } });
  });

  it('401 em /api/session não derruba sessão existente', () => {
    const { http, api, session } = setup();
    session.start('abc');
    api.createSession('bad').subscribe({ error: () => undefined });
    http.expectOne('/api/session').flush({}, { status: 401, statusText: 'Unauthorized' });
    expect(session.isAuthenticated()).toBe(true);
  });
});

describe('RequestSender (Idempotency-Key)', () => {
  const body = { question: '  Leitor do caixa travou  ', asset: 'cx-003' };
  const item = { id: 'R1', question: 'q', asset: 'CX-003', status: 'answered', answer: 'a', sources: [], ticketId: null, events: [], provider: 'p' };

  it('envia corpo normalizado e cabeçalho Idempotency-Key', () => {
    const { http, sender } = setup();
    sender.send(body).subscribe();
    const r = http.expectOne('/api/requests');
    expect(r.request.method).toBe('POST');
    expect(r.request.headers.get('Idempotency-Key')).toBe('00000000-0000-4000-8000-000000000001');
    expect(r.request.body).toEqual({ question: 'Leitor do caixa travou', asset: 'CX-003' });
    expect(sender.sending()).toBe(true);
    r.flush(item, { status: 201, statusText: 'Created' });
    expect(sender.sending()).toBe(false);
  });

  it('reutiliza a chave ao repetir o mesmo conteúdo após falha', () => {
    const { http, sender } = setup();
    sender.send(body).subscribe({ error: () => undefined });
    http.expectOne('/api/requests').flush(null, { status: 503, statusText: 'Unavailable' });
    sender.send({ ...body, question: 'Leitor do caixa travou' }).subscribe();
    const second = http.expectOne('/api/requests');
    expect(second.request.headers.get('Idempotency-Key')).toBe('00000000-0000-4000-8000-000000000001');
    expect(sender.attemptsWithKey()).toBe(2);
    second.flush(item);
  });

  it('gera chave nova para conteúdo diferente', () => {
    const { http, sender } = setup();
    sender.send(body).subscribe({ error: () => undefined });
    http.expectOne('/api/requests').flush(null, { status: 503, statusText: 'x' });
    sender.send({ ...body, asset: 'CX-001' }).subscribe();
    expect(http.expectOne('/api/requests').request.headers.get('Idempotency-Key')).toBe('00000000-0000-4000-8000-000000000002');
  });

  it('após sucesso, novo envio recebe chave nova; resendLast repete chave e corpo', () => {
    const { http, sender } = setup();
    sender.send(body).subscribe();
    http.expectOne('/api/requests').flush(item);
    sender.markCompleted();

    let replayed = false;
    sender.resendLast()!.subscribe((res) => (replayed = res.replayed && res.httpStatus === 200));
    const replay = http.expectOne('/api/requests');
    expect(replay.request.headers.get('Idempotency-Key')).toBe('00000000-0000-4000-8000-000000000001');
    expect(replay.request.body).toEqual({ question: 'Leitor do caixa travou', asset: 'CX-003' });
    replay.flush(item, { headers: { 'Idempotent-Replayed': 'true' } });
    expect(replayed).toBe(true);

    sender.send(body).subscribe();
    expect(http.expectOne('/api/requests').request.headers.get('Idempotency-Key')).toBe('00000000-0000-4000-8000-000000000002');
  });

  it('modo demonstração (pinKey) força a mesma chave com corpo diferente', () => {
    const { http, sender } = setup();
    sender.send(body).subscribe();
    http.expectOne('/api/requests').flush(item);
    sender.markCompleted();
    sender.pinKey.set(true);
    sender.send({ question: 'Outra pergunta qualquer', asset: 'CX-003' }).subscribe({ error: () => undefined });
    const r = http.expectOne('/api/requests');
    expect(r.request.headers.get('Idempotency-Key')).toBe('00000000-0000-4000-8000-000000000001');
    r.flush({ title: 'conflict' }, { status: 409, statusText: 'Conflict' });
  });

  it('usa crypto.randomUUID por padrão', () => {
    TestBed.configureTestingModule({ providers: [provideHttpClient(), provideHttpClientTesting()] });
    const factory = TestBed.inject(UUID_FACTORY);
    expect(factory()).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
  });
});

describe('describeHttpError', () => {
  const e = (status: number, error: unknown = null) => new HttpErrorResponse({ status, error });

  it('classifica rede, timeout, validação, conflito e indisponibilidade', () => {
    expect(describeHttpError(e(0)).code).toBe('network');
    expect(describeHttpError(new TimeoutError()).code).toBe('timeout');
    expect(describeHttpError(e(400, { errors: { asset: ['Código inválido'] } })).message).toContain('Código inválido');
    expect(describeHttpError(e(400, { detail: 'pergunta vazia' })).message).toContain('pergunta vazia');
    expect(describeHttpError(e(409, { title: 'Idempotency-Key já usada com outro corpo.' }))).toMatchObject({ code: 'conflict', retryable: false });
    expect(describeHttpError(e(409, { title: 'Atendimento com esta chave ainda em processamento.' }))).toMatchObject({ code: 'in-progress', retryable: true });
    expect(describeHttpError(e(503))).toMatchObject({ code: 'unavailable', retryable: true });
    expect(describeHttpError(e(500))).toMatchObject({ code: 'server', retryable: true });
    expect(describeHttpError(e(401)).code).toBe('auth');
    expect(describeHttpError(e(404)).code).toBe('not-found');
  });

  it('nunca ecoa o corpo de erro em 5xx', () => {
    const msg = describeHttpError(e(500, { detail: 'stack trace secreto Bearer xyz' })).message;
    expect(msg).not.toContain('secreto');
  });
});
