import { ChangeDetectionStrategy, Component, computed, inject, input, signal } from '@angular/core';
import { Router } from '@angular/router';
import { ApiClient } from '../../core/api.client';
import { describeHttpError } from '../../core/http-error';
import { SessionStore } from '../../core/session.store';
import { Logo } from '../../shared/ui';

@Component({
  selector: 'rf-login-page',
  imports: [Logo],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <section class="rf-login" aria-labelledby="login-title">
      <div class="rf-login__brand">
        <rf-logo />
        <div>
          <p class="rf-eyebrow">Rede Vértice · manutenção de loja</p>
          <h1 id="login-title" tabindex="-1">Reparo em Fluxo</h1>
        </div>
      </div>
      <p class="rf-login__lede">
        Registre dúvidas sobre equipamentos, acompanhe o encaminhamento e consulte procedimentos versionados.
        Ambiente de demonstração com dados sintéticos.
      </p>

      @if (motivo() === 'expirada') {
        <p class="rf-note rf-note--warn" role="status" data-testid="login-expired">
          A sessão expirou ou foi recusada pelo gateway. Entre novamente.
        </p>
      }

      <form class="rf-login__form" data-testid="login-form" (submit)="submit($event)" novalidate>
        <label class="rf-field">
          <span class="rf-field__label">Código de acesso da demonstração</span>
          <input
            class="rf-input"
            type="password"
            name="passcode"
            autocomplete="off"
            required
            data-testid="login-passcode"
            [value]="passcode()"
            (input)="passcode.set($any($event.target).value)"
            [attr.aria-invalid]="error() ? 'true' : null"
            [attr.aria-describedby]="error() ? 'login-error' : 'login-help'"
          />
          <span class="rf-field__help" id="login-help">Configurado no ambiente do gateway. O token fica só na memória desta aba.</span>
        </label>
        @if (error(); as e) {
          <p class="rf-note rf-note--bad" id="login-error" role="alert" data-testid="login-error">{{ e }}</p>
        }
        <button class="rf-btn" type="submit" data-testid="login-submit" [disabled]="busy()">
          {{ busy() ? 'Validando…' : 'Entrar no painel' }}
        </button>
      </form>
    </section>
  `,
})
export class LoginPage {
  private readonly api = inject(ApiClient);
  private readonly session = inject(SessionStore);
  private readonly router = inject(Router);

  /** Query params via withComponentInputBinding. */
  readonly motivo = input<string | undefined>();
  readonly voltar = input<string | undefined>();

  protected readonly passcode = signal('');
  protected readonly busy = signal(false);
  protected readonly error = signal<string | null>(null);
  protected readonly canSubmit = computed(() => this.passcode().trim().length > 0 && !this.busy());

  submit(ev: Event): void {
    ev.preventDefault();
    if (!this.passcode().trim()) {
      this.error.set('Informe o código de acesso.');
      return;
    }
    this.busy.set(true);
    this.error.set(null);
    this.api.createSession(this.passcode()).subscribe({
      next: (res) => {
        this.busy.set(false);
        if (!res?.token) {
          this.error.set('O gateway não devolveu token de sessão.');
          return;
        }
        this.session.start(res.token, res.expiresAt);
        this.passcode.set('');
        const target = this.voltar();
        void this.router.navigateByUrl(target && target.startsWith('/') && !target.startsWith('//') ? target : '/atendimentos');
      },
      error: (err) => {
        this.busy.set(false);
        const e = describeHttpError(err);
        this.error.set(e.code === 'auth' ? 'Código de acesso não aceito.' : e.message);
      },
    });
  }
}
