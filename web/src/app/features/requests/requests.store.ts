import { Injectable, computed, inject, signal } from '@angular/core';
import { ApiClient } from '../../core/api.client';
import { describeHttpError } from '../../core/http-error';
import { Loadable, ServiceRequest } from '../../core/models';
import { sortRequests } from '../../core/presentation';

@Injectable({ providedIn: 'root' })
export class RequestsStore {
  private readonly api = inject(ApiClient);

  readonly state = signal<Loadable<ServiceRequest[]>>({ kind: 'idle' });
  readonly items = computed(() => {
    const s = this.state();
    return s.kind === 'ready' ? s.data : [];
  });

  load(): void {
    // Mantém a lista visível durante atualização se já houver dados.
    if (this.state().kind !== 'ready') this.state.set({ kind: 'loading' });
    this.api.listRequests().subscribe({
      next: (data) => this.state.set({ kind: 'ready', data: sortRequests(data) }),
      error: (err) => this.state.set({ kind: 'error', message: describeHttpError(err).message }),
    });
  }

  upsert(item: ServiceRequest): void {
    const current = this.items();
    const next = current.some((r) => r.id === item.id)
      ? current.map((r) => (r.id === item.id ? item : r))
      : [item, ...current];
    this.state.set({ kind: 'ready', data: sortRequests(next) });
  }

  find(id: string): ServiceRequest | undefined {
    return this.items().find((r) => r.id === id);
  }

  reset(): void {
    this.state.set({ kind: 'idle' });
  }
}
