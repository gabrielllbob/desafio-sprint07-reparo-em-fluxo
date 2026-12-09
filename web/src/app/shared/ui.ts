import { ChangeDetectionStrategy, Component, computed, input, output } from '@angular/core';
import { DatePipe } from '@angular/common';
import { RequestEvent } from '../core/models';
import { buildTimeline, formatDelta, statusView } from '../core/presentation';

/** Selo de estado: cor + símbolo + rótulo (nunca só cor). */
@Component({
  selector: 'rf-status-badge',
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: {
    class: 'rf-badge',
    '[attr.data-tone]': 'view().tone',
    '[attr.data-status]': 'status()',
    '[attr.title]': 'view().hint',
    'data-testid': 'status-badge',
  },
  template: `<span aria-hidden="true" class="rf-badge__sym">{{ view().symbol }}</span>{{ view().label }}`,
})
export class StatusBadge {
  readonly status = input.required<string>();
  protected readonly view = computed(() => statusView(this.status()));
}

/** Trilha de despacho com os eventos do gateway, na ordem recebida. */
@Component({
  selector: 'rf-timeline',
  imports: [DatePipe],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @if (steps().length) {
      <ol class="rf-track" data-testid="timeline" aria-label="Trilha de eventos do atendimento">
        @for (s of steps(); track $index) {
          <li class="rf-track__step" [attr.data-tone]="s.tone" data-testid="timeline-event" [attr.data-event-type]="s.type">
            <span class="rf-track__node" aria-hidden="true"></span>
            <span class="rf-track__label">{{ s.label }}</span>
            <span class="rf-track__meta">
              @if (s.date) {
                <time [attr.datetime]="s.at">{{ s.date | date: 'HH:mm:ss' }}</time>
              } @else {
                <span>{{ s.at }}</span>
              }
              @if (fmt(s.deltaMs); as d) {
                <span class="rf-track__delta">{{ d }}</span>
              }
            </span>
            <code class="rf-track__type">{{ s.type }}</code>
          </li>
        }
      </ol>
    } @else {
      <p class="rf-muted" data-testid="timeline-empty">O gateway não informou eventos para este atendimento.</p>
    }
  `,
})
export class Timeline {
  readonly events = input<RequestEvent[] | null | undefined>([]);
  protected readonly steps = computed(() => buildTimeline(this.events()));
  protected fmt(ms: number | null): string {
    return formatDelta(ms);
  }
}

/** Bloco de estado assíncrono reutilizável: carregando, erro, vazio. */
@Component({
  selector: 'rf-state',
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { '[attr.data-testid]': 'testid()', class: 'rf-state', '[attr.data-kind]': 'kind()' },
  template: `
    @switch (kind()) {
      @case ('loading') {
        <div role="status" aria-live="polite" class="rf-state__row">
          <span class="rf-spinner" aria-hidden="true"></span>{{ title() || 'Carregando…' }}
        </div>
      }
      @case ('error') {
        <div role="alert" class="rf-state__box rf-state__box--bad">
          <strong>{{ title() || 'Não foi possível carregar.' }}</strong>
          @if (detail()) { <p>{{ detail() }}</p> }
          @if (retryLabel()) {
            <button type="button" class="rf-btn rf-btn--ghost" [attr.data-testid]="testid() + '-retry'" (click)="retry.emit()">
              {{ retryLabel() }}
            </button>
          }
        </div>
      }
      @case ('empty') {
        <div class="rf-state__box">
          <strong>{{ title() }}</strong>
          @if (detail()) { <p>{{ detail() }}</p> }
          <ng-content />
        </div>
      }
    }
  `,
})
export class StatePanel {
  readonly kind = input.required<'loading' | 'error' | 'empty'>();
  readonly title = input('');
  readonly detail = input('');
  readonly retryLabel = input('');
  readonly testid = input('state');
  readonly retry = output<void>();
}

/** Marca: vértice (sinal) cortado por uma linha de fluxo. */
@Component({
  selector: 'rf-logo',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <svg viewBox="0 0 40 40" width="36" height="36" aria-hidden="true" focusable="false">
      <rect x="1" y="1" width="38" height="38" rx="7" fill="var(--rf-ink)" stroke="var(--rf-signal)" stroke-width="2"/>
      <path d="M9 11 L20 30 L31 11" fill="none" stroke="var(--rf-signal)" stroke-width="4" stroke-linejoin="round" stroke-linecap="round"/>
      <path d="M6 22 C13 16, 18 26, 25 20 S34 17, 35 18" fill="none" stroke="#7fd6cf" stroke-width="2.4" stroke-linecap="round"/>
    </svg>
  `,
  styles: `:host{display:inline-flex}`,
})
export class Logo {}
