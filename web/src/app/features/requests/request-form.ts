import { ChangeDetectionStrategy, Component, computed, inject, output, signal } from '@angular/core';
import { describeHttpError, UiError } from '../../core/http-error';
import { ASSET_PATTERN, CreateResult, QUESTION_MAX, QUESTION_MIN, ServiceRequest } from '../../core/models';
import { RequestSender } from '../../core/request-sender';
import { statusView } from '../../core/presentation';
import { RequestsStore } from './requests.store';

export interface FormIssues {
  asset: string | null;
  question: string | null;
}

export function validateDraft(asset: string, question: string): FormIssues {
  const a = asset.trim().toUpperCase();
  const q = question.trim();
  return {
    asset: !a
      ? 'Informe o código do equipamento.'
      : ASSET_PATTERN.test(a)
        ? null
        : 'Use 2 a 4 letras, hífen e três dígitos (ex.: CX-003).',
    question: !q
      ? 'Descreva a dúvida ou falha.'
      : q.length < QUESTION_MIN
        ? `Escreva ao menos ${QUESTION_MIN} caracteres.`
        : q.length > QUESTION_MAX
          ? `Limite de ${QUESTION_MAX} caracteres.`
          : null,
  };
}

/** Exemplos sintéticos dos cenários de demonstração (PLANO.md). Apenas preenchem o formulário. */
export const DEMO_PROMPTS = [
  { label: 'Política de reinício', asset: 'CX-003', question: 'Qual é a política para reiniciar o leitor do caixa?' },
  {
    label: 'Falha persistente',
    asset: 'CX-003',
    question: 'O leitor do caixa 3 continua sem ler códigos mesmo depois de reiniciado e testado. O que fazer?',
  },
  { label: 'Fora do catálogo', asset: 'CX-001', question: 'Qual é o prazo de garantia do ar-condicionado da loja?' },
];

@Component({
  selector: 'rf-request-form',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <section class="rf-card" aria-labelledby="form-title">
      <header class="rf-card__head">
        <h2 id="form-title">Novo atendimento</h2>
        <span class="rf-tag">POST /api/requests</span>
      </header>

      <div class="rf-chips" role="group" aria-label="Preencher com um exemplo de demonstração">
        @for (p of prompts; track p.label) {
          <button type="button" class="rf-chip" (click)="useExample(p.asset, p.question)" [attr.data-testid]="'example-' + $index">
            {{ p.label }}
          </button>
        }
      </div>

      <form data-testid="request-form" (submit)="submit($event)" novalidate class="rf-form">
        <label class="rf-field rf-field--asset">
          <span class="rf-field__label">Equipamento</span>
          <input
            class="rf-input rf-input--mono"
            name="asset"
            autocomplete="off"
            spellcheck="false"
            maxlength="9"
            placeholder="CX-003"
            data-testid="request-asset"
            [value]="asset()"
            (input)="asset.set($any($event.target).value.toUpperCase())"
            (blur)="touched.set(true)"
            [attr.aria-invalid]="showIssues() && issues().asset ? 'true' : null"
            aria-describedby="asset-help"
          />
          <span class="rf-field__help" id="asset-help">
            @if (showIssues() && issues().asset; as m) { <span class="rf-err">{{ m }}</span> } @else { Código do ativo, ex.: CX-003 }
          </span>
        </label>

        <label class="rf-field">
          <span class="rf-field__label">Dúvida ou falha observada</span>
          <textarea
            class="rf-input"
            name="question"
            rows="4"
            data-testid="request-question"
            [value]="question()"
            (input)="question.set($any($event.target).value)"
            (blur)="touched.set(true)"
            [attr.aria-invalid]="showIssues() && issues().question ? 'true' : null"
            aria-describedby="question-help"
          ></textarea>
          <span class="rf-field__help" id="question-help">
            @if (showIssues() && issues().question; as m) { <span class="rf-err">{{ m }}</span> }
            @else { {{ question().trim().length }}/{{ max }} caracteres. Não inclua dados pessoais. }
          </span>
        </label>

        <p class="rf-keyline" data-testid="request-key">
          <span>Idempotency-Key</span>
          <code>{{ sender.currentKey() ?? 'gerada no envio' }}</code>
          @if (sender.attemptsWithKey() > 1) {
            <span class="rf-tag rf-tag--warn" data-testid="request-key-attempts">{{ sender.attemptsWithKey() }} envios</span>
          }
        </p>

        @if (error(); as e) {
          <div class="rf-note rf-note--bad" role="alert" data-testid="request-error" [attr.data-code]="e.code">
            <p>{{ e.message }}</p>
            @if (e.retryable) {
              <button type="button" class="rf-btn rf-btn--ghost" data-testid="request-retry" (click)="submit()">
                Tentar de novo com a mesma chave
              </button>
            }
          </div>
        }

        <div class="rf-form__actions">
          <button class="rf-btn" type="submit" data-testid="request-submit" [disabled]="sender.sending()">
            {{ sender.sending() ? 'Enviando ao gateway…' : 'Enviar atendimento' }}
          </button>
        </div>
      </form>

      <div aria-live="polite" class="rf-live">
        @if (sent(); as s) {
          <div class="rf-note rf-note--ok" data-testid="request-success" [attr.data-http-status]="s.httpStatus">
            <p>
              Atendimento <code>{{ s.item.id }}</code>
              {{ s.replayed ? 'já existia (repetição idempotente)' : 'registrado' }} · estado
              <strong>{{ label(s.item.status) }}</strong> · <span class="rf-mono">HTTP {{ s.httpStatus }}</span>
            </p>
            <button type="button" class="rf-btn rf-btn--ghost" data-testid="request-resend" (click)="resend()" [disabled]="sender.sending()">
              Reenviar com a mesma chave
            </button>
          </div>
        }
        @if (replay(); as r) {
          <p class="rf-note" [class.rf-note--warn]="!r.same" data-testid="replay-result" [attr.data-same]="r.same">
            @if (r.same) {
              Repetição idempotente: o gateway respondeu <code>Idempotent-Replayed</code> e devolveu o mesmo atendimento
              <code>{{ r.id }}</code>, sem duplicar.
            } @else {
              Atenção: a repetição não foi reconhecida como idempotente (id <code>{{ r.id }}</code>). Verifique o gateway.
            }
          </p>
        }
      </div>

      <details class="rf-demo">
        <summary>Demonstração de idempotência</summary>
        <label class="rf-check">
          <input type="checkbox" data-testid="pin-key" [checked]="sender.pinKey()" (change)="sender.pinKey.set($any($event.target).checked)" />
          Reutilizar a chave atual no próximo envio, mesmo com conteúdo diferente (o gateway deve responder conflito 409).
        </label>
        <button type="button" class="rf-btn rf-btn--ghost" data-testid="rotate-key" (click)="sender.rotateKey(); replay.set(null)">
          Descartar chave atual
        </button>
      </details>
    </section>
  `,
})
export class RequestForm {
  protected readonly sender = inject(RequestSender);
  private readonly store = inject(RequestsStore);

  readonly created = output<ServiceRequest>();

  protected readonly prompts = DEMO_PROMPTS;
  protected readonly max = QUESTION_MAX;
  protected readonly asset = signal('');
  protected readonly question = signal('');
  protected readonly touched = signal(false);
  protected readonly submitted = signal(false);
  protected readonly error = signal<UiError | null>(null);
  protected readonly sent = signal<CreateResult | null>(null);
  protected readonly replay = signal<{ id: string; same: boolean } | null>(null);

  protected readonly issues = computed(() => validateDraft(this.asset(), this.question()));
  protected readonly valid = computed(() => !this.issues().asset && !this.issues().question);
  protected readonly showIssues = computed(() => this.touched() || this.submitted());

  protected label(s: string): string {
    return statusView(s).label;
  }

  useExample(asset: string, question: string): void {
    this.asset.set(asset);
    this.question.set(question);
    this.error.set(null);
  }

  submit(ev?: Event): void {
    ev?.preventDefault();
    this.submitted.set(true);
    if (!this.valid() || this.sender.sending()) return;
    this.error.set(null);
    this.replay.set(null);
    this.sender.send({ asset: this.asset(), question: this.question() }).subscribe({
      next: (res) => {
        const item = res.item;
        this.sender.markCompleted();
        this.sent.set(res);
        this.store.upsert(item);
        this.question.set('');
        this.submitted.set(false);
        this.touched.set(false);
        this.created.emit(item);
      },
      error: (err) => this.error.set(describeHttpError(err)),
    });
  }

  resend(): void {
    const previous = this.sent();
    const call = this.sender.resendLast();
    if (!call || !previous) return;
    this.error.set(null);
    call.subscribe({
      next: (res) => {
        this.store.upsert(res.item);
        // Prova de idempotência: o gateway sinaliza a repetição (200 + Idempotent-Replayed) e devolve o mesmo id.
        this.replay.set({ id: res.item.id, same: res.replayed && res.item.id === previous.item.id });
      },
      error: (err) => this.error.set(describeHttpError(err)),
    });
  }
}
