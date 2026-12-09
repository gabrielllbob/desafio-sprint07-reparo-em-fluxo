import { HttpErrorResponse } from '@angular/common/http';
import { TimeoutError } from 'rxjs';

export interface UiError {
  /** Mensagem para a pessoa usuária (PT-BR, sem segredos). */
  message: string;
  /** Status HTTP (0 = rede/timeout). */
  status: number;
  /** Pode tentar de novo sem mudar nada? */
  retryable: boolean;
  /** Código curto para seletores/testes. */
  code:
    | 'network'
    | 'timeout'
    | 'validation'
    | 'auth'
    | 'conflict'
    | 'in-progress'
    | 'not-found'
    | 'unavailable'
    | 'server'
    | 'unknown';
}

function problemDetail(body: unknown): string | null {
  if (!body || typeof body !== 'object') {
    return typeof body === 'string' && body.length < 300 ? body : null;
  }
  const b = body as Record<string, unknown>;
  const errors = b['errors'];
  if (errors && typeof errors === 'object') {
    const first = Object.values(errors as Record<string, unknown>).flat()[0];
    if (typeof first === 'string') return first;
  }
  for (const k of ['detail', 'title', 'message', 'error']) {
    const v = b[k];
    if (typeof v === 'string' && v.trim()) return v.trim();
  }
  return null;
}

/** Converte qualquer falha de chamada em mensagem observável e acionável. */
export function describeHttpError(err: unknown): UiError {
  if (err instanceof TimeoutError) {
    return {
      code: 'timeout',
      status: 0,
      retryable: true,
      message: 'O gateway não respondeu a tempo. Tente de novo; a mesma chave evita duplicar o atendimento.',
    };
  }
  if (!(err instanceof HttpErrorResponse)) {
    return { code: 'unknown', status: 0, retryable: true, message: 'Falha inesperada na interface. Tente de novo.' };
  }
  const detail = problemDetail(err.error);
  switch (true) {
    case err.status === 0:
      return {
        code: 'network',
        status: 0,
        retryable: true,
        message: 'Sem conexão com o gateway (/api). Verifique se a API está em execução na porta 5087.',
      };
    case err.status === 400 || err.status === 422:
      return {
        code: 'validation',
        status: err.status,
        retryable: false,
        message: detail ? `Dados recusados: ${detail}` : 'Dados recusados pelo gateway. Revise os campos.',
      };
    case err.status === 401 || err.status === 403:
      return { code: 'auth', status: err.status, retryable: false, message: 'Sessão inválida ou expirada. Entre novamente.' };
    case err.status === 404:
      return { code: 'not-found', status: 404, retryable: false, message: 'Item não encontrado.' };
    case err.status === 409 && (err.headers?.has('Retry-After') || /processamento/i.test(detail ?? '')):
      return {
        code: 'in-progress',
        status: 409,
        retryable: true,
        message: 'O gateway ainda está processando esta chave. Tente de novo em instantes com a mesma chave.',
      };
    case err.status === 409:
      return {
        code: 'conflict',
        status: 409,
        retryable: false,
        message:
          'Esta chave de idempotência já foi usada com outro conteúdo. Gere uma nova chave para enviar uma pergunta diferente.',
      };
    case err.status === 429 || err.status === 502 || err.status === 503 || err.status === 504:
      return {
        code: 'unavailable',
        status: err.status,
        retryable: true,
        message: `Serviço temporariamente indisponível (HTTP ${err.status}). Tente de novo em instantes.`,
      };
    case err.status >= 500:
      return {
        code: 'server',
        status: err.status,
        retryable: true,
        message: `Erro no gateway (HTTP ${err.status}). Tente de novo; se persistir, consulte o diagnóstico da API.`,
      };
    default:
      return {
        code: 'unknown',
        status: err.status,
        retryable: false,
        message: detail ?? `Resposta inesperada (HTTP ${err.status}).`,
      };
  }
}
