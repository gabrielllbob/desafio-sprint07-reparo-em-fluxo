import { CatalogEntry, ServiceRequest } from './models';
import {
  buildTimeline,
  catalogTeams,
  countByStatus,
  eventLabel,
  eventTone,
  excerpt,
  filterByStatus,
  filterCatalog,
  formatDelta,
  formatVersion,
  sortRequests,
  statusView,
} from './presentation';

// Dados sintéticos locais (fixture de teste unitário; não representam o catálogo real).
const CATALOG: CatalogEntry[] = [
  { id: 'PROC-CX-01', title: 'Reinício do leitor do caixa', version: 2, text: 'Reinicie o leitor e teste a leitura.', team: 'Frente de loja' },
  { id: 'PROC-RF-02', title: 'Refrigeração: alarme de temperatura', version: '1.1', text: 'Verifique a porta da câmara.', team: 'Manutenção' },
  { id: 'PROC-CX-03', title: 'Impressora fiscal sem papel', version: 'v3', text: 'Troque a bobina térmica.', team: 'Frente de loja' },
];

function req(id: string, status: string, at?: string): ServiceRequest {
  return {
    id,
    question: 'q',
    asset: 'CX-003',
    status,
    answer: null,
    sources: [],
    ticketId: null,
    events: at ? [{ type: 'received', at }] : [],
    provider: 'test',
  };
}

describe('filterCatalog', () => {
  it('retorna tudo, ordenado por título, sem filtros', () => {
    expect(filterCatalog(CATALOG, { query: '', team: '' }).map((c) => c.id)).toEqual([
      'PROC-CX-03',
      'PROC-RF-02',
      'PROC-CX-01',
    ]);
  });

  it('busca sem acento e exige todos os termos', () => {
    expect(filterCatalog(CATALOG, { query: 'REINICIO leitor', team: '' }).map((c) => c.id)).toEqual(['PROC-CX-01']);
    expect(filterCatalog(CATALOG, { query: 'leitor bobina', team: '' })).toEqual([]);
  });

  it('busca também no id e no texto', () => {
    expect(filterCatalog(CATALOG, { query: 'rf-02', team: '' }).map((c) => c.id)).toEqual(['PROC-RF-02']);
    expect(filterCatalog(CATALOG, { query: 'bobina', team: '' }).map((c) => c.id)).toEqual(['PROC-CX-03']);
  });

  it('filtra por equipe exata e combina com a busca', () => {
    expect(filterCatalog(CATALOG, { query: '', team: 'Frente de loja' })).toHaveLength(2);
    expect(filterCatalog(CATALOG, { query: 'temperatura', team: 'Frente de loja' })).toEqual([]);
  });

  it('não muta a lista de entrada', () => {
    const copy = [...CATALOG];
    filterCatalog(CATALOG, { query: '', team: '' });
    expect(CATALOG).toEqual(copy);
  });
});

describe('apresentação', () => {
  it('lista equipes únicas ordenadas', () => {
    expect(catalogTeams(CATALOG)).toEqual(['Frente de loja', 'Manutenção']);
  });

  it('formata versão sem duplicar o prefixo', () => {
    expect(formatVersion(2)).toBe('v2');
    expect(formatVersion('1.1')).toBe('v1.1');
    expect(formatVersion('v3')).toBe('v3');
    expect(formatVersion('')).toBe('sem versão');
  });

  it('mapeia estados do contrato e tolera estado desconhecido', () => {
    expect(statusView('answered')).toMatchObject({ label: 'Respondido', tone: 'ok' });
    expect(statusView('escalated')).toMatchObject({ label: 'Encaminhado', tone: 'warn' });
    expect(statusView('failed')).toMatchObject({ label: 'Falhou', tone: 'bad' });
    expect(statusView('weird')).toMatchObject({ label: 'weird', tone: 'neutral' });
  });

  it('conta e filtra por estado', () => {
    const items = [req('a', 'answered'), req('b', 'escalated'), req('c', 'escalated'), req('d', 'failed')];
    expect(countByStatus(items)).toEqual({ all: 4, answered: 1, escalated: 2, failed: 1, pending: 0 });
    expect(filterByStatus(items, 'escalated').map((r) => r.id)).toEqual(['b', 'c']);
    expect(filterByStatus(items, 'all')).toHaveLength(4);
  });

  it('ordena mais recentes primeiro', () => {
    const items = [req('old', 'answered', '2026-12-01T10:00:00Z'), req('new', 'answered', '2026-12-02T10:00:00Z'), req('nodate', 'failed')];
    expect(sortRequests(items).map((r) => r.id)).toEqual(['new', 'old', 'nodate']);
  });

  it('corta trechos longos em limite de palavra', () => {
    expect(excerpt('curto')).toBe('curto');
    const out = excerpt('palavra '.repeat(40), 30);
    expect(out.endsWith('…')).toBe(true);
    expect(out.length).toBeLessThanOrEqual(31);
  });
});

describe('trilha de eventos', () => {
  it('mantém a ordem da API, rotula e calcula intervalos', () => {
    const steps = buildTimeline([
      { type: 'received', at: '2026-12-07T13:00:00.000Z' },
      { type: 'provider_retry', at: '2026-12-07T13:00:01.500Z' },
      { type: 'ticket_created', at: '2026-12-07T13:00:02.000Z' },
      { type: 'escalated', at: 'não-é-data' },
    ]);
    expect(steps.map((s) => s.label)).toEqual(['Recebido', 'Retentativa no provedor', 'Registro de manutenção criado', 'Encaminhado']);
    expect(steps.map((s) => s.deltaMs)).toEqual([null, 1500, 500, null]);
    expect(steps[3].date).toBeNull();
  });

  it('classifica tom pelo tipo e usa o nome bruto quando desconhecido', () => {
    expect(eventTone('provider_failed')).toBe('bad');
    expect(eventTone('ai_attempt_failed')).toBe('warn');
    expect(eventTone('ai_unavailable')).toBe('bad');
    expect(eventLabel('ai_answered')).toBe('IA respondeu');
    expect(statusView('pending').label).toBe('Em processamento');
    expect(eventTone('escalated')).toBe('warn');
    expect(eventTone('answered')).toBe('ok');
    expect(eventTone('received')).toBe('neutral');
    expect(eventLabel('custom_step.x')).toBe('custom step x');
  });

  it('lida com eventos ausentes', () => {
    expect(buildTimeline(undefined)).toEqual([]);
  });

  it('formata intervalos', () => {
    expect(formatDelta(null)).toBe('');
    expect(formatDelta(250)).toBe('+250 ms');
    expect(formatDelta(1500)).toBe('+1,5 s');
    expect(formatDelta(120_000)).toBe('+2 min');
  });
});
