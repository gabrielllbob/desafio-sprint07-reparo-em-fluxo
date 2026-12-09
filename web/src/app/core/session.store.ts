import { Injectable, computed, signal } from '@angular/core';

/**
 * Sessão mantida apenas em memória (signal). Nada vai para localStorage/sessionStorage/cookie:
 * recarregar a página encerra a sessão por desenho.
 */
@Injectable({ providedIn: 'root' })
export class SessionStore {
  private readonly tokenSignal = signal<string | null>(null);
  private readonly expires = signal<Date | null>(null);
  private readonly endReason = signal<'expired' | 'signed-out' | null>(null);

  readonly token = this.tokenSignal.asReadonly();
  readonly isAuthenticated = computed(() => this.tokenSignal() !== null);
  readonly lastEndReason = this.endReason.asReadonly();
  readonly expiresAt = this.expires.asReadonly();

  start(token: string, expiresAt?: string): void {
    const clean = token.trim();
    if (!clean) {
      throw new Error('Token vazio');
    }
    this.tokenSignal.set(clean);
    const d = expiresAt ? new Date(expiresAt) : null;
    this.expires.set(d && !Number.isNaN(d.getTime()) ? d : null);
    this.endReason.set(null);
  }

  end(reason: 'expired' | 'signed-out' = 'signed-out'): void {
    this.tokenSignal.set(null);
    this.expires.set(null);
    this.endReason.set(reason);
  }
}
