import { HttpClient, HttpHeaders, HttpResponse } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable, map, timeout } from 'rxjs';
import {
  CatalogEntry,
  CreateResult,
  HealthResponse,
  NewRequestBody,
  ServiceRequest,
  SessionResponse,
} from './models';

/** Limite de espera da interface; o gateway tem seus próprios timeouts para a IA. */
export const API_TIMEOUT_MS = 45_000;

@Injectable({ providedIn: 'root' })
export class ApiClient {
  private readonly http = inject(HttpClient);

  createSession(passcode: string): Observable<SessionResponse> {
    return this.http.post<SessionResponse>('/api/session', { passcode }).pipe(timeout(API_TIMEOUT_MS));
  }

  health(): Observable<HealthResponse> {
    return this.http.get<HealthResponse>('/api/health').pipe(timeout(10_000));
  }

  listRequests(): Observable<ServiceRequest[]> {
    return this.http.get<ServiceRequest[]>('/api/requests').pipe(
      timeout(API_TIMEOUT_MS),
      map((r) => (Array.isArray(r) ? r : [])),
    );
  }

  getRequest(id: string): Observable<ServiceRequest> {
    return this.http.get<ServiceRequest>(`/api/requests/${encodeURIComponent(id)}`).pipe(timeout(API_TIMEOUT_MS));
  }

  createRequest(body: NewRequestBody, idempotencyKey: string): Observable<CreateResult> {
    const headers = new HttpHeaders({ 'Idempotency-Key': idempotencyKey });
    return this.http.post<ServiceRequest>('/api/requests', body, { headers, observe: 'response' }).pipe(
      timeout(API_TIMEOUT_MS),
      map((res: HttpResponse<ServiceRequest>) => ({
        item: res.body as ServiceRequest,
        httpStatus: res.status,
        replayed: (res.headers.get('Idempotent-Replayed') ?? '').toLowerCase() === 'true',
      })),
    );
  }

  catalog(): Observable<CatalogEntry[]> {
    return this.http.get<CatalogEntry[]>('/api/catalog').pipe(
      timeout(API_TIMEOUT_MS),
      map((r) => (Array.isArray(r) ? r : [])),
    );
  }
}
