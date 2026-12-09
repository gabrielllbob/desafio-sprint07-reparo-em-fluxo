import { ChangeDetectionStrategy, Component, DestroyRef, inject, signal } from '@angular/core';
import { DatePipe } from '@angular/common';
import { NavigationEnd, Router, RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { filter } from 'rxjs';
import { ApiClient } from './core/api.client';
import { RequestSender } from './core/request-sender';
import { SessionStore } from './core/session.store';
import { RequestsStore } from './features/requests/requests.store';
import { Logo } from './shared/ui';

type Health = { kind: 'checking' } | { kind: 'ok'; status: string } | { kind: 'down'; status: string };

@Component({
  selector: 'app-root',
  imports: [RouterOutlet, RouterLink, RouterLinkActive, Logo, DatePipe],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <a class="rf-skip" href="#conteudo" (click)="skip($event)">Ir para o conteúdo</a>
    <div class="rf-shell" [class.rf-shell--public]="!session.isAuthenticated()">
      @if (session.isAuthenticated()) {
        <header class="rf-rail">
          <a routerLink="/atendimentos" class="rf-brand" aria-label="Reparo em Fluxo — início">
            <rf-logo />
            <span class="rf-brand__text"><strong>Reparo em Fluxo</strong><small>Rede Vértice · demo</small></span>
          </a>
          <nav class="rf-nav" aria-label="Seções">
            <a routerLink="/atendimentos" routerLinkActive="is-active" ariaCurrentWhenActive="page" data-testid="nav-requests">Atendimentos</a>
            <a routerLink="/catalogo" routerLinkActive="is-active" ariaCurrentWhenActive="page" data-testid="nav-catalog">Catálogo</a>
          </nav>
          <div class="rf-rail__foot">
            <button type="button" class="rf-health" data-testid="health-badge" [attr.data-health]="health().kind" (click)="checkHealth()" title="Verificar GET /api/health">
              <span class="rf-health__dot" aria-hidden="true"></span>
              <span class="rf-health__text">
                @switch (health().kind) {
                  @case ('ok') { API ok }
                  @case ('down') { API indisponível }
                  @default { Verificando API… }
                }
              </span>
            </button>
            @if (session.expiresAt(); as exp) {
              <small class="rf-rail__exp" data-testid="session-expires">Sessão até {{ exp | date: 'HH:mm' }}</small>
            }
            <button type="button" class="rf-btn rf-btn--rail" data-testid="session-end" (click)="signOut()">Encerrar sessão</button>
          </div>
        </header>
      }
      <main id="conteudo" class="rf-main" tabindex="-1">
        <router-outlet />
      </main>
    </div>
  `,
})
export class App {
  protected readonly session = inject(SessionStore);
  private readonly api = inject(ApiClient);
  private readonly router = inject(Router);
  private readonly requests = inject(RequestsStore);
  private readonly sender = inject(RequestSender);

  protected readonly health = signal<Health>({ kind: 'checking' });
  private firstNavigation = true;

  constructor() {
    this.checkHealth();
    const timer = setInterval(() => this.session.isAuthenticated() && this.checkHealth(), 30_000);
    inject(DestroyRef).onDestroy(() => clearInterval(timer));

    // Gestão de foco: após navegar, leva o foco ao alvo da tela (detalhe) ou ao título.
    this.router.events.pipe(filter((e) => e instanceof NavigationEnd)).subscribe(() => {
      if (this.firstNavigation) {
        this.firstNavigation = false;
        return;
      }
      setTimeout(() => {
        const main = document.getElementById('conteudo');
        const target =
          main?.querySelector<HTMLElement>('[data-focus-target]') ?? main?.querySelector<HTMLElement>('h1');
        target?.focus();
      });
    });
  }

  checkHealth(): void {
    this.health.set({ kind: 'checking' });
    this.api.health().subscribe({
      next: (h) =>
        this.health.set(
          /^(ok|healthy|up)$/i.test(h?.status ?? '')
            ? { kind: 'ok', status: h.status }
            : { kind: 'down', status: h?.status ?? '' },
        ),
      error: () => this.health.set({ kind: 'down', status: 'sem resposta' }),
    });
  }

  signOut(): void {
    this.session.end('signed-out');
    this.requests.reset();
    this.sender.rotateKey();
    void this.router.navigate(['/entrar']);
  }

  skip(ev: Event): void {
    ev.preventDefault();
    document.getElementById('conteudo')?.focus();
  }
}
