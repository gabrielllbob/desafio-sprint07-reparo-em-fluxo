import { Injectable, InjectionToken, inject, signal } from '@angular/core';
import { Observable, finalize } from 'rxjs';
import { ApiClient } from './api.client';
import { CreateResult, NewRequestBody } from './models';

/** Fábrica de UUID injetável para que os testes sejam determinísticos. */
export const UUID_FACTORY = new InjectionToken<() => string>('UUID_FACTORY', {
  providedIn: 'root',
  factory: () => () => crypto.randomUUID(),
});

export function normalizeBody(body: NewRequestBody): NewRequestBody {
  return { question: body.question.trim(), asset: body.asset.trim().toUpperCase() };
}

export function fingerprint(body: NewRequestBody): string {
  const n = normalizeBody(body);
  return JSON.stringify([n.asset, n.question]);
}

/**
 * Envia atendimentos com `Idempotency-Key`.
 *
 * Regras:
 * - Uma chave nova (crypto.randomUUID) por conteúdo novo.
 * - Se o envio falhar e o mesmo conteúdo for reenviado, a MESMA chave é reutilizada
 *   (retentativa segura: o gateway não duplica a interação).
 * - Após sucesso, `resendLast()` repete exatamente chave + corpo (demonstra idempotência).
 * - `pinKey` (modo demonstração) força reutilizar a chave anterior mesmo com corpo diferente,
 *   o que deve produzir 409 no gateway.
 */
@Injectable({ providedIn: 'root' })
export class RequestSender {
  private readonly api = inject(ApiClient);
  private readonly uuid = inject(UUID_FACTORY);

  private lastFingerprint: string | null = null;
  private lastBody: NewRequestBody | null = null;

  readonly currentKey = signal<string | null>(null);
  readonly sending = signal(false);
  readonly pinKey = signal(false);
  /** Quantas vezes a chave atual já foi enviada (1 = primeiro envio). */
  readonly attemptsWithKey = signal(0);

  /** Chave que será usada para este corpo, gerando uma nova quando necessário. */
  keyFor(body: NewRequestBody): string {
    const fp = fingerprint(body);
    const existing = this.currentKey();
    if (existing && (fp === this.lastFingerprint || this.pinKey())) {
      return existing;
    }
    const key = this.uuid();
    this.currentKey.set(key);
    this.attemptsWithKey.set(0);
    this.lastFingerprint = fp;
    return key;
  }

  send(body: NewRequestBody): Observable<CreateResult> {
    const clean = normalizeBody(body);
    const key = this.keyFor(clean);
    return this.dispatch(clean, key);
  }

  /** Reenvia a última combinação chave + corpo. */
  resendLast(): Observable<CreateResult> | null {
    const key = this.currentKey();
    if (!key || !this.lastBody) return null;
    return this.dispatch(this.lastBody, key);
  }

  get lastSentBody(): NewRequestBody | null {
    return this.lastBody;
  }

  /**
   * Após sucesso: um novo envio (mesmo com texto igual) é uma nova intenção e recebe chave nova;
   * a chave anterior continua disponível para `resendLast()` e para o modo `pinKey`.
   */
  markCompleted(): void {
    this.lastFingerprint = null;
  }

  /** Descarta a chave atual; o próximo envio gera outra. */
  rotateKey(): void {
    this.currentKey.set(null);
    this.lastFingerprint = null;
    this.attemptsWithKey.set(0);
  }

  private dispatch(body: NewRequestBody, key: string): Observable<CreateResult> {
    this.sending.set(true);
    this.lastBody = body;
    this.attemptsWithKey.update((n) => n + 1);
    return this.api.createRequest(body, key).pipe(finalize(() => this.sending.set(false)));
  }
}
