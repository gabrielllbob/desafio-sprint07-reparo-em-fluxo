import { HttpErrorResponse, HttpInterceptorFn } from '@angular/common/http';
import { inject } from '@angular/core';
import { Router } from '@angular/router';
import { catchError, throwError } from 'rxjs';
import { SessionStore } from './session.store';

/** Rotas públicas do gateway (PLANO.md): saúde e criação de sessão. */
export function isPublicApiUrl(url: string): boolean {
  const path = url.split('?')[0];
  return path === '/api/health' || path === '/api/session';
}

export function isApiUrl(url: string): boolean {
  return url === '/api' || url.startsWith('/api/');
}

/**
 * Anexa `Authorization: Bearer` apenas a chamadas same-origin para /api (nunca a terceiros)
 * e encerra a sessão em memória quando o gateway responde 401.
 */
export const authInterceptor: HttpInterceptorFn = (req, next) => {
  const session = inject(SessionStore);
  const router = inject(Router);
  const protectedCall = isApiUrl(req.url) && !isPublicApiUrl(req.url);
  const token = session.token();

  const outgoing =
    protectedCall && token ? req.clone({ setHeaders: { Authorization: `Bearer ${token}` } }) : req;

  return next(outgoing).pipe(
    catchError((err: unknown) => {
      if (protectedCall && err instanceof HttpErrorResponse && err.status === 401) {
        session.end('expired');
        void router.navigate(['/entrar'], { queryParams: { motivo: 'expirada' } });
      }
      return throwError(() => err);
    }),
  );
};
