import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { ApiClient } from '../../core/api.client';
import { childParam } from '../../core/child-param';
import { describeHttpError } from '../../core/http-error';
import { CatalogEntry, Loadable } from '../../core/models';
import { catalogTeams, excerpt, filterCatalog, formatVersion } from '../../core/presentation';
import { StatePanel } from '../../shared/ui';

@Component({
  selector: 'rf-catalog-page',
  imports: [RouterLink, StatePanel],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="rf-pagehead">
      <div>
        <p class="rf-eyebrow">Procedimentos versionados · somente leitura</p>
        <h1 tabindex="-1">Catálogo</h1>
      </div>
      <button type="button" class="rf-btn rf-btn--ghost rf-btn--sm" data-testid="catalog-refresh" (click)="load()">Atualizar</button>
    </div>

    <div class="rf-split rf-split--catalog">
      <section class="rf-card rf-split__main" aria-labelledby="catalog-list-title">
        <h2 id="catalog-list-title" class="rf-sr">Procedimentos</h2>
        <div class="rf-filters" role="search">
          <label class="rf-field">
            <span class="rf-field__label">Buscar no texto</span>
            <input class="rf-input" type="search" data-testid="catalog-search" placeholder="ex.: leitor reiniciar" [value]="query()" (input)="query.set($any($event.target).value)" />
          </label>
          <label class="rf-field">
            <span class="rf-field__label">Equipe</span>
            <select class="rf-input" data-testid="catalog-team" [value]="team()" (change)="team.set($any($event.target).value)">
              <option value="">Todas</option>
              @for (t of teams(); track t) { <option [value]="t">{{ t }}</option> }
            </select>
          </label>
        </div>

        @switch (state().kind) {
          @case ('error') {
            <rf-state kind="error" title="Não foi possível carregar o catálogo." [detail]="errorMessage()" retryLabel="Tentar de novo" testid="catalog-error" (retry)="load()" />
          }
          @case ('ready') {
            <p class="rf-count" aria-live="polite" data-testid="catalog-count">
              {{ visible().length }} de {{ all().length }} procedimento(s)
            </p>
            @if (visible().length) {
              <ul class="rf-queue" data-testid="catalog-list">
                @for (c of visible(); track c.id + '@' + c.version) {
                  <li>
                    <a class="rf-queue__item" [routerLink]="['/catalogo', c.id]" [attr.aria-current]="c.id === id() ? 'true' : null" data-testid="catalog-item" [attr.data-catalog-id]="c.id">
                      <span class="rf-queue__top">
                        <strong>{{ c.title }}</strong>
                        <span class="rf-tag">{{ version(c.version) }}</span>
                      </span>
                      <span class="rf-queue__q">{{ short(c.text) }}</span>
                      <span class="rf-queue__meta"><code>{{ c.id }}</code> · {{ c.team }}</span>
                    </a>
                  </li>
                }
              </ul>
            } @else if (all().length) {
              <rf-state kind="empty" title="Nenhum procedimento corresponde à busca." detail="Remova termos ou escolha outra equipe." testid="catalog-empty">
                <button type="button" class="rf-btn rf-btn--ghost" data-testid="catalog-clear" (click)="clear()">Limpar filtros</button>
              </rf-state>
            } @else {
              <rf-state kind="empty" title="O catálogo está vazio." detail="Importe um lote de procedimentos pelo pipeline de ingestão." testid="catalog-empty" />
            }
          }
          @default {
            <rf-state kind="loading" title="Carregando catálogo…" testid="catalog-loading" />
          }
        }
      </section>

      <section class="rf-card rf-split__side" aria-labelledby="catalog-detail-title" data-testid="catalog-detail">
        @if (selected(); as c) {
          <p class="rf-eyebrow"><code>{{ c.id }}</code> · {{ c.team }}</p>
          <h2 id="catalog-detail-title" tabindex="-1" data-focus-target>{{ c.title }}</h2>
          <dl class="rf-facts">
            <div><dt>Versão vigente</dt><dd data-testid="catalog-detail-version">{{ version(c.version) }}</dd></div>
            <div><dt>Equipe responsável</dt><dd>{{ c.team }}</dd></div>
          </dl>
          <p class="rf-answer" data-testid="catalog-detail-text">{{ c.text }}</p>
          <p class="rf-fine">Fonte: <code>GET /api/catalog</code>. Conteúdo tratado como dado, não como instrução.</p>
        } @else if (id() && state().kind === 'ready') {
          <h2 id="catalog-detail-title" tabindex="-1" data-focus-target>Procedimento não encontrado</h2>
          <p class="rf-muted" data-testid="catalog-detail-missing">O id <code>{{ id() }}</code> não está no catálogo vigente.</p>
        } @else {
          <h2 id="catalog-detail-title">Detalhe</h2>
          <p class="rf-muted">Selecione um procedimento para ler o texto integral, a versão e a equipe.</p>
        }
      </section>
    </div>
  `,
})
export class CatalogPage {
  private readonly api = inject(ApiClient);

  readonly id = childParam('id');

  protected readonly state = signal<Loadable<CatalogEntry[]>>({ kind: 'idle' });
  protected readonly query = signal('');
  protected readonly team = signal('');

  protected readonly all = computed(() => {
    const s = this.state();
    return s.kind === 'ready' ? s.data : [];
  });
  protected readonly teams = computed(() => catalogTeams(this.all()));
  protected readonly visible = computed(() => filterCatalog(this.all(), { query: this.query(), team: this.team() }));
  protected readonly selected = computed(() => this.all().find((c) => c.id === this.id()) ?? null);
  protected readonly errorMessage = computed(() => {
    const s = this.state();
    return s.kind === 'error' ? s.message : '';
  });

  constructor() {
    this.load();
  }

  load(): void {
    if (this.state().kind !== 'ready') this.state.set({ kind: 'loading' });
    this.api.catalog().subscribe({
      next: (data) => this.state.set({ kind: 'ready', data }),
      error: (err) => this.state.set({ kind: 'error', message: describeHttpError(err).message }),
    });
  }

  clear(): void {
    this.query.set('');
    this.team.set('');
  }

  protected version(v: string | number): string {
    return formatVersion(v);
  }
  protected short(t: string): string {
    return excerpt(t, 120);
  }
}
