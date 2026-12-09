import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { DatePipe } from '@angular/common';
import { Router, RouterLink } from '@angular/router';
import { childParam } from '../../core/child-param';
import { ServiceRequest } from '../../core/models';
import { StatusFilter, countByStatus, excerpt, filterByStatus } from '../../core/presentation';
import { StatePanel, StatusBadge } from '../../shared/ui';
import { RequestDetail } from './request-detail';
import { RequestForm } from './request-form';
import { RequestsStore } from './requests.store';

const FILTERS: { value: StatusFilter; label: string }[] = [
  { value: 'all', label: 'Todos' },
  { value: 'answered', label: 'Respondidos' },
  { value: 'escalated', label: 'Encaminhados' },
  { value: 'failed', label: 'Falhas' },
];

@Component({
  selector: 'rf-requests-page',
  imports: [RequestForm, RequestDetail, StatusBadge, StatePanel, RouterLink, DatePipe],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="rf-pagehead">
      <div>
        <p class="rf-eyebrow">Despacho de manutenção · Vértice</p>
        <h1 tabindex="-1">Atendimentos</h1>
      </div>
      <dl class="rf-kpis" aria-label="Resumo da fila">
        <div data-tone="ok"><dt>Respondidos</dt><dd data-testid="kpi-answered">{{ counts().answered }}</dd></div>
        <div data-tone="warn"><dt>Encaminhados</dt><dd data-testid="kpi-escalated">{{ counts().escalated }}</dd></div>
        <div data-tone="bad"><dt>Falhas</dt><dd data-testid="kpi-failed">{{ counts().failed }}</dd></div>
      </dl>
    </div>

    <div class="rf-split">
      <div class="rf-split__main">
        <rf-request-form (created)="open($event)" />

        <section class="rf-card" aria-labelledby="queue-title">
          <header class="rf-card__head">
            <h2 id="queue-title">Fila</h2>
            <button type="button" class="rf-btn rf-btn--ghost rf-btn--sm" data-testid="requests-refresh" (click)="store.load()">
              Atualizar
            </button>
          </header>

          <fieldset class="rf-segmented" data-testid="status-filter">
            <legend class="rf-sr">Filtrar por estado</legend>
            @for (f of filters; track f.value) {
              <label>
                <input type="radio" name="status-filter" [value]="f.value" [checked]="filter() === f.value" (change)="filter.set(f.value)" [attr.data-testid]="'status-filter-' + f.value" />
                <span>{{ f.label }} <small>{{ counts()[f.value] }}</small></span>
              </label>
            }
          </fieldset>

          @switch (store.state().kind) {
            @case ('error') {
              <rf-state kind="error" title="Não foi possível carregar a fila." [detail]="listError()" retryLabel="Tentar de novo" testid="requests-error" (retry)="store.load()" />
            }
            @case ('ready') {
              @if (visible().length) {
                <ul class="rf-queue" data-testid="request-list">
                  @for (r of visible(); track r.id) {
                    <li>
                      <a class="rf-queue__item" [routerLink]="['/atendimentos', r.id]" [attr.aria-current]="r.id === id() ? 'true' : null" data-testid="request-item" [attr.data-request-id]="r.id" [attr.data-status]="r.status">
                        <span class="rf-queue__top">
                          <span class="rf-asset">{{ r.asset }}</span>
                          <rf-status-badge [status]="r.status" />
                        </span>
                        <span class="rf-queue__q">{{ short(r.question) }}</span>
                        <span class="rf-queue__meta">
                          @if (r.events?.length) { <time [attr.datetime]="r.events[0].at">{{ r.events[0].at | date: 'dd/MM HH:mm' }}</time> }
                          @if (r.ticketId) { <span>· registro <code>{{ r.ticketId }}</code></span> }
                        </span>
                      </a>
                    </li>
                  }
                </ul>
              } @else if (store.items().length) {
                <rf-state kind="empty" title="Nenhum atendimento neste estado." detail="Escolha outro filtro." testid="requests-empty-filter" />
              } @else {
                <rf-state kind="empty" title="A fila está vazia." detail="Envie o primeiro atendimento pelo formulário acima ou use um exemplo de demonstração." testid="requests-empty" />
              }
            }
            @default {
              <rf-state kind="loading" title="Carregando fila…" testid="requests-loading" />
            }
          }
        </section>
      </div>

      <div class="rf-split__side">
        <rf-request-detail [id]="id()" />
      </div>
    </div>
  `,
})
export class RequestsPage {
  protected readonly store = inject(RequestsStore);
  private readonly router = inject(Router);

  /** `:id` da rota filha; a página permanece montada ao trocar de item. */
  readonly id = childParam('id');

  protected readonly filters = FILTERS;
  protected readonly filter = signal<StatusFilter>('all');
  protected readonly counts = computed(() => countByStatus(this.store.items()));
  protected readonly visible = computed(() => filterByStatus(this.store.items(), this.filter()));
  protected readonly listError = computed(() => {
    const s = this.store.state();
    return s.kind === 'error' ? s.message : '';
  });

  constructor() {
    this.store.load();
  }

  open(item: ServiceRequest): void {
    void this.router.navigate(['/atendimentos', item.id]);
  }

  protected short(q: string): string {
    return excerpt(q, 110);
  }
}
