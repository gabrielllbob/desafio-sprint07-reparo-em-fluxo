import { inject, Signal } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { ActivatedRoute, NavigationEnd, Router } from '@angular/router';
import { filter, map, startWith } from 'rxjs';

/**
 * Lê `:param` da rota filha sem recriar a página pai (lista + detalhe na mesma tela,
 * preservando estado do formulário e dos filtros ao trocar de item).
 */
export function childParam(name: string): Signal<string | undefined> {
  const router = inject(Router);
  const route = inject(ActivatedRoute);
  const read = () => route.firstChild?.snapshot?.paramMap.get(name) ?? undefined;
  return toSignal(
    router.events.pipe(
      filter((e) => e instanceof NavigationEnd),
      startWith(null),
      map(read),
    ),
    { initialValue: read() },
  );
}
