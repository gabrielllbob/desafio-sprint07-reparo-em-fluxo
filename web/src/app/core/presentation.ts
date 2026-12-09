import { CatalogEntry, RequestEvent, RequestStatus, ServiceRequest } from './models';

/* ------------------------------------------------------------------ estados */

export interface StatusView {
  label: string;
  symbol: string;
  tone: 'ok' | 'warn' | 'bad' | 'neutral';
  hint: string;
}

const STATUS: Record<RequestStatus, StatusView> = {
  answered: { label: 'Respondido', symbol: '✓', tone: 'ok', hint: 'Resposta com fonte versionada do catálogo.' },
  escalated: {
    label: 'Encaminhado',
    symbol: '↗',
    tone: 'warn',
    hint: 'Encaminhado à manutenção ou à revisão humana pelas regras do gateway.',
  },
  failed: { label: 'Falhou', symbol: '✕', tone: 'bad', hint: 'O gateway registrou falha; veja a trilha de eventos.' },
  pending: { label: 'Em processamento', symbol: '…', tone: 'neutral', hint: 'O gateway ainda está processando; atualize em instantes.' },
};

export function statusView(status: string): StatusView {
  return (
    STATUS[status as RequestStatus] ?? {
      label: status || 'desconhecido',
      symbol: '?',
      tone: 'neutral',
      hint: 'Estado não previsto no contrato.',
    }
  );
}

export type StatusFilter = 'all' | RequestStatus;

export function filterByStatus(items: ServiceRequest[], filter: StatusFilter): ServiceRequest[] {
  return filter === 'all' ? items : items.filter((r) => r.status === filter);
}

function firstEventTime(r: ServiceRequest): number {
  const t = r.events?.length ? Date.parse(r.events[0].at) : NaN;
  return Number.isNaN(t) ? -Infinity : t;
}

/** Mais recentes primeiro; sem data, mantém a ordem da API (sort estável). */
export function sortRequests(items: ServiceRequest[]): ServiceRequest[] {
  return [...items].sort((a, b) => firstEventTime(b) - firstEventTime(a));
}

export function countByStatus(items: ServiceRequest[]): Record<StatusFilter, number> {
  const out: Record<StatusFilter, number> = { all: items.length, answered: 0, escalated: 0, failed: 0, pending: 0 };
  for (const r of items) {
    if (r.status === 'answered' || r.status === 'escalated' || r.status === 'failed' || r.status === 'pending') out[r.status]++;
  }
  return out;
}

/* ------------------------------------------------------------------ trilha */

export interface TimelineStep {
  type: string;
  label: string;
  tone: 'ok' | 'warn' | 'bad' | 'neutral';
  at: string;
  /** Data válida ou null quando `at` não é ISO. */
  date: Date | null;
  /** Milissegundos desde o evento anterior (null no primeiro ou sem data). */
  deltaMs: number | null;
}

const EVENT_LABELS: Record<string, string> = {
  received: 'Recebido',
  created: 'Registrado',
  request_received: 'Recebido',
  validated: 'Validado',
  ai_requested: 'Consulta à IA',
  ai_called: 'Consulta à IA',
  ai_answered: 'IA respondeu',
  ai_attempt_failed: 'Tentativa à IA falhou',
  ai_unavailable: 'IA indisponível',
  resumed: 'Processamento retomado',
  answered: 'Respondido',
  resolved: 'Resolvido',
  escalated: 'Encaminhado',
  needs_review: 'Revisão humana',
  review_requested: 'Revisão humana',
  ticket_created: 'Registro de manutenção criado',
  ticket_reused: 'Registro existente reutilizado',
  retry: 'Retentativa',
  retried: 'Retentativa',
  provider_retry: 'Retentativa no provedor',
  provider_error: 'Erro do provedor',
  provider_failed: 'Provedor falhou',
  failed: 'Falhou',
  idempotent_replay: 'Repetição idempotente',
};

export function eventTone(type: string): TimelineStep['tone'] {
  const t = type.toLowerCase();
  if (/attempt_failed/.test(t)) return 'warn'; // falha transitória seguida de retentativa
  if (/(fail|error|timeout|unavailable)/.test(t)) return 'bad';
  if (/(escalat|retry|retried|ticket|review|replay|resumed)/.test(t)) return 'warn';
  if (/(answer|resolv)/.test(t)) return 'ok';
  return 'neutral';
}

export function eventLabel(type: string): string {
  const key = type.trim().toLowerCase();
  return EVENT_LABELS[key] ?? (type.replace(/[_.-]+/g, ' ').trim() || 'evento');
}

/** Mantém a ordem recebida da API (é o registro do gateway) e calcula intervalos. */
export function buildTimeline(events: RequestEvent[] | null | undefined): TimelineStep[] {
  let prev: Date | null = null;
  return (events ?? []).map((e) => {
    const parsed = new Date(e.at);
    const date = Number.isNaN(parsed.getTime()) ? null : parsed;
    const deltaMs = date && prev ? date.getTime() - prev.getTime() : null;
    if (date) prev = date;
    return { type: e.type, label: eventLabel(e.type), tone: eventTone(e.type), at: e.at, date, deltaMs };
  });
}

export function formatDelta(ms: number | null): string {
  if (ms === null || ms < 0) return '';
  if (ms < 1000) return `+${ms} ms`;
  const s = ms / 1000;
  if (s < 60) return `+${s.toLocaleString('pt-BR', { maximumFractionDigits: 1 })} s`;
  return `+${Math.round(s / 60)} min`;
}

/* ------------------------------------------------------------------ catálogo */

export interface CatalogFilter {
  query: string;
  team: string; // '' = todas
}

export function normalizeText(s: string): string {
  return s
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase();
}

/** Filtro puro: todos os termos devem aparecer em id, título, texto ou equipe. */
export function filterCatalog(items: CatalogEntry[], f: CatalogFilter): CatalogEntry[] {
  const terms = normalizeText(f.query).split(/\s+/).filter(Boolean);
  return items
    .filter((it) => !f.team || it.team === f.team)
    .filter((it) => {
      if (!terms.length) return true;
      const hay = normalizeText(`${it.id} ${it.title} ${it.text} ${it.team}`);
      return terms.every((t) => hay.includes(t));
    })
    .sort((a, b) => a.title.localeCompare(b.title, 'pt-BR'));
}

export function catalogTeams(items: CatalogEntry[]): string[] {
  return [...new Set(items.map((i) => i.team).filter(Boolean))].sort((a, b) => a.localeCompare(b, 'pt-BR'));
}

export function formatVersion(v: string | number | null | undefined): string {
  if (v === null || v === undefined || v === '') return 'sem versão';
  const s = String(v);
  return /^v/i.test(s) ? s : `v${s}`;
}

/** Trecho curto para listas, sem cortar no meio da palavra quando possível. */
export function excerpt(text: string, max = 140): string {
  const t = (text ?? '').replace(/\s+/g, ' ').trim();
  if (t.length <= max) return t;
  const cut = t.slice(0, max);
  const sp = cut.lastIndexOf(' ');
  return `${cut.slice(0, sp > max * 0.6 ? sp : max)}…`;
}
