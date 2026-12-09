/** Contrato compartilhado (PLANO.md). Todos os campos vindos da API são tratados como dados. */
/** `pending` aparece apenas enquanto o gateway processa (ver Dtos.cs da API). */
export type RequestStatus = 'answered' | 'escalated' | 'failed' | 'pending';

export interface CatalogEntry {
  id: string;
  title: string;
  version: string | number;
  text: string;
  team: string;
}

export interface RequestEvent {
  type: string;
  at: string;
}

export interface ServiceRequest {
  id: string;
  question: string;
  asset: string;
  status: RequestStatus | string;
  answer: string | null;
  sources: CatalogEntry[];
  ticketId: string | null;
  events: RequestEvent[];
  provider: string | null;
}

export interface NewRequestBody {
  question: string;
  asset: string;
}

export interface SessionResponse {
  token: string;
  expiresAt?: string;
}

/** Resultado do POST /api/requests: 201 = novo; 200 + `Idempotent-Replayed: true` = repetição. */
export interface CreateResult {
  item: ServiceRequest;
  httpStatus: number;
  replayed: boolean;
}

export interface HealthResponse {
  status: string;
}

/** Estado assíncrono genérico usado pelas telas (carregando/erro/vazio/sucesso). */
export type Loadable<T> =
  | { kind: 'idle' }
  | { kind: 'loading' }
  | { kind: 'error'; message: string }
  | { kind: 'ready'; data: T };

/** Igual ao gateway e ao serviço de IA: `^[A-Z]{2,4}-[0-9]{3}$`. */
export const ASSET_PATTERN = /^[A-Z]{2,4}-\d{3}$/;
export const QUESTION_MIN = 3;
export const QUESTION_MAX = 600;
