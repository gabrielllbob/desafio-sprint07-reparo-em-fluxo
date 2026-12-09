import { Routes } from '@angular/router';
import { authGuard } from './core/auth.guard';

export const routes: Routes = [
  { path: '', pathMatch: 'full', redirectTo: 'atendimentos' },
  {
    path: 'entrar',
    title: 'Entrar · Reparo em Fluxo',
    loadComponent: () => import('./features/login/login.page').then((m) => m.LoginPage),
  },
  {
    path: 'atendimentos',
    title: 'Atendimentos · Reparo em Fluxo',
    canActivate: [authGuard],
    loadComponent: () => import('./features/requests/requests.page').then((m) => m.RequestsPage),
    // Filhas sem componente: a página lê `:id` e continua montada entre itens.
    children: [
      { path: '', children: [] },
      { path: ':id', children: [] },
    ],
  },
  {
    path: 'catalogo',
    title: 'Catálogo · Reparo em Fluxo',
    canActivate: [authGuard],
    loadComponent: () => import('./features/catalog/catalog.page').then((m) => m.CatalogPage),
    children: [
      { path: '', children: [] },
      { path: ':id', children: [] },
    ],
  },
  { path: '**', redirectTo: 'atendimentos' },
];
