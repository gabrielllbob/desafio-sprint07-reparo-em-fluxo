import { ChangeDetectionStrategy, Component, DestroyRef, effect, inject, input, signal, untracked } from '@angular/core';
import { RouterLink } from '@angular/router';
import { Subscription } from 'rxjs';
import { ApiClient } from '../../core/api.client';
import { describeHttpError } from '../../core/http-error';
import { Loadable, ServiceRequest } from '../../core/models';
import { excerpt, formatVersion, statusView } from '../../core/presentation';
import { StatePanel, StatusBadge, Timeline } from '../../shared/ui';
import { RequestsStore } from './requests.store';

@Component({
  selector: 'rf-request-detail',
  imports: [RouterLink, StatusBadge, Timeline, StatePanel],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <section class="rf-card rf-detail" aria-labelledby="detail-title" data-testid="request-detail">
      @switch (state().kind) {
        @case ('loading') {
          <h2 id="detail-title" class="rf-sr">Detalhe do atendimento</h2>
          <rf-state kind="loading" title="Carregando atendimento…" testid="detail-loading" />
        }
        @case ('error') {
          <h2 id="detail-title" tabindex="-1" data-focus-target>Detalhe do atendimento</h2>
          <rf-state kind="error" [detail]="errorMessage()" retryLabel="Tentar de novo" testid="detail-error" (retry)="fetch(id())" />
        }
        @case ('ready') {
          @if (item(); as r) {
            <header class="rf-detail__head">
              <div>
                <p class="rf-eyebrow">Atendimento <code data-testid="detail-id">{{ r.id }}</code></p>
                <h2 id="detail-title" tabindex="-1" data-focus-target>
                  <span class="rf-asset">{{ r.asset }}</span>
                </h2>
              </div>
              <rf-status-badge [status]="r.status" data-testid="detail-status" />
            </header>
            <p class="rf-detail__hint">{{ hint(r.status) }}</p>

            <dl class="rf-facts">
              <div>
                <dt>Registro de manutenção</dt>
                <dd data-testid="detail-ticket">
                  @if (r.ticketId) { <code>{{ r.ticketId }}</code> } @else { <span class="rf-muted">sem registro</span> }
                </dd>
              </div>
              <div>
                <dt>Provedor / modo</dt>
                <dd data-testid="detail-provider"><code>{{ r.provider || 'não informado' }}</code></dd>
              </div>
              <div>
                <dt>Fontes citadas</dt>
                <dd>{{ r.sources?.length ?? 0 }}</dd>
              </div>
            </dl>

            <h3>Pergunta</h3>
            <p class="rf-quote" data-testid="detail-question">{{ r.question }}</p>

            <h3>Resposta</h3>
            @if (r.answer) {
              <p class="rf-answer" data-testid="detail-answer">{{ r.answer }}</p>
            } @else {
              <p class="rf-muted" data-testid="detail-answer">Sem resposta textual. Consulte o estado e a trilha.</p>
            }
            <p class="rf-fine">Texto exibido como dado: instruções contidas na resposta ou na fonte não são executadas pela interface.</p>

            <h3>Fontes</h3>
            @if (r.sources?.length) {
              <ul class="rf-sources" data-testid="detail-sources">
                @for (s of r.sources; track s.id + '@' + s.version) {
                  <li class="rf-source" data-testid="source-item" [attr.data-source-id]="s.id">
                    <div class="rf-source__head">
                      <a [routerLink]="['/catalogo', s.id]" class="rf-link">{{ s.title }}</a>
                      <span class="rf-tag">{{ s.id }} · {{ version(s.version) }}</span>
                      <span class="rf-tag rf-tag--team">{{ s.team }}</span>
                    </div>
                    <p>{{ short(s.text) }}</p>
                  </li>
                }
              </ul>
            } @else {
              <p class="rf-muted" data-testid="detail-sources-empty">Nenhuma fonte do catálogo foi citada.</p>
            }

            <h3>Trilha de eventos</h3>
            <rf-timeline [events]="r.events" />
          }
        }
        @default {
          <h2 id="detail-title">Detalhe do atendimento</h2>
          <rf-state kind="empty" title="Selecione um atendimento" detail="Escolha um item da fila ou envie um novo atendimento para ver resposta, fontes e trilha." testid="detail-empty" />
        }
      }
    </section>
  `,
})
export class RequestDetail {
  private readonly api = inject(ApiClient);
  private readonly store = inject(RequestsStore);

  readonly id = input<string | undefined>();

  protected readonly state = signal<Loadable<ServiceRequest>>({ kind: 'idle' });
  private sub?: Subscription;

  constructor() {
    inject(DestroyRef).onDestroy(() => this.sub?.unsubscribe());
    effect(() => {
      const id = this.id();
      untracked(() => this.fetch(id));
    });
  }

  protected item(): ServiceRequest | null {
    const s = this.state();
    return s.kind === 'ready' ? s.data : null;
  }

  protected errorMessage(): string {
    const s = this.state();
    return s.kind === 'error' ? s.message : '';
  }

  fetch(id: string | undefined): void {
    this.sub?.unsubscribe();
    if (!id) {
      this.state.set({ kind: 'idle' });
      return;
    }
    const cached = this.store.find(id);
    this.state.set(cached ? { kind: 'ready', data: cached } : { kind: 'loading' });
    this.sub = this.api.getRequest(id).subscribe({
      next: (data) => {
        this.state.set({ kind: 'ready', data });
        this.store.upsert(data);
      },
      error: (err) => {
        if (!cached) this.state.set({ kind: 'error', message: describeHttpError(err).message });
      },
    });
  }

  protected hint(s: string): string {
    return statusView(s).hint;
  }
  protected version(v: string | number): string {
    return formatVersion(v);
  }
  protected short(t: string): string {
    return excerpt(t, 220);
  }
}
