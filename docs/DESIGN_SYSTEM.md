# Design system — Reparo em Fluxo (Sprint 07)

Interface operacional da rede varejista **fictícia** Vértice. Não é um chat: é um
painel de despacho onde a equipe de loja registra uma dúvida sobre um equipamento,
acompanha o estado do atendimento e consulta o catálogo versionado de procedimentos.
Todos os dados são sintéticos.

Implementação: `web/src/styles.css` (tokens globais) e componentes em `web/src/app/`.

## 1. Princípios

1. **Estado antes de texto.** O estado do atendimento (`answered`, `escalated`,
   `failed`) aparece como selo com cor + rótulo + ícone textual; nunca apenas cor.
2. **Fonte é dado.** Respostas e trechos de procedimento são exibidos como texto
   (interpolação Angular, sem `innerHTML`), sempre com id, versão e equipe da fonte.
3. **Fluxo visível.** Cada atendimento mostra a linha do tempo de eventos
   (`events[]`) como uma trilha de despacho, na ordem recebida da API.
4. **Quatro estados por superfície:** carregando, erro (com ação de repetir),
   vazio (com próximo passo) e sucesso.
5. **Teclado primeiro.** Foco visível de 3 px, link "Ir para o conteúdo", ordem de
   tabulação igual à ordem visual, `aria-live` para mensagens assíncronas.

## 2. Tokens

| Token | Valor | Uso |
|---|---|---|
| `--rf-ink` | `#16202b` | texto principal, barra lateral |
| `--rf-ink-2` | `#3d4a57` | texto secundário (contraste 8.4:1 sobre papel) |
| `--rf-paper` | `#f3f0e8` | fundo da aplicação (papel de oficina) |
| `--rf-surface` | `#fffdf8` | cartões e painéis |
| `--rf-line` | `#cfc7b6` | divisórias |
| `--rf-flow` | `#0b5f5c` | cor da marca/ação primária (7.4:1 sobre branco) |
| `--rf-flow-soft` | `#d7ece9` | realce de seleção |
| `--rf-signal` | `#c2410c` | acento da marca (vértice do logotipo, trilha ativa) |
| `--rf-ok` / `--rf-ok-bg` | `#1d5e35` / `#dcf0e2` | `answered` |
| `--rf-warn` / `--rf-warn-bg` | `#7a4a00` / `#fbe9c8` | `escalated` |
| `--rf-bad` / `--rf-bad-bg` | `#9f1f1a` / `#f9dcd9` | `failed` e erros |
| `--rf-focus` | `#1d4ed8` | anel de foco (contorno 3 px + deslocamento 2 px) |
| `--rf-radius` | `6px` | cantos; deliberadamente discretos |
| `--rf-space-1..6` | `4/8/12/16/24/40px` | escala de espaçamento |
| `--rf-font` | pilha do sistema (Segoe UI, system-ui…) | texto |
| `--rf-mono` | `ui-monospace, Cascadia Mono, Consolas` | ids, chaves, versões |

Pares de contraste medidos (WCAG 2.x): todos os textos sobre `paper`/`surface` e
os pares de selo `cor/fundo` ficam acima de 4.5:1 (o menor é `--rf-warn` sobre
`--rf-warn-bg`, ≈ 6.4:1). Sem fontes externas: a interface funciona offline.

Movimento: transições de 120 ms apenas em cor/borda; `prefers-reduced-motion`
desliga a animação do indicador de carregamento.

## 3. Componentes

| Componente | Seletores e2e (`data-testid`) | Notas |
|---|---|---|
| Tela de sessão | `login-form`, `login-passcode`, `login-submit`, `login-error`, `login-expired` | token só em memória (signal); recarregar a página exige nova sessão; 401 em rota protegida encerra a sessão |
| Trilho / navegação | `nav-requests`, `nav-catalog`, `session-end`, `health-badge` (`data-health` = `ok`/`down`/`checking`) | saúde via `GET /api/health` a cada 30 s ou ao clicar |
| Indicadores | `kpi-answered`, `kpi-escalated`, `kpi-failed` | contagem da fila carregada |
| Formulário de atendimento | `request-form`, `request-asset`, `request-question`, `request-submit`, `example-0..2`, `request-key`, `request-key-attempts`, `request-error` (`data-code`), `request-retry`, `request-success`, `request-resend`, `replay-result` (`data-same`), `pin-key`, `rotate-key` | `asset` validado como no gateway `^[A-Z]{2,5}-\d{3}$`, pergunta 3–1000 caracteres; `Idempotency-Key` = `crypto.randomUUID()`; retentativa do mesmo corpo reutiliza a chave; "Reenviar com a mesma chave" prova idempotência; `pin-key` força a chave anterior com corpo novo (espera 409) |
| Fila | `request-list`, `request-item` (`data-request-id`, `data-status`), `status-filter`, `status-filter-{all,answered,escalated,failed}`, `requests-refresh`, `requests-loading`, `requests-error`, `requests-error-retry`, `requests-empty`, `requests-empty-filter` | mais recentes primeiro (primeiro evento); item ativo com `aria-current` |
| Detalhe do atendimento | `request-detail`, `detail-id`, `detail-status`, `detail-question`, `detail-answer`, `detail-ticket`, `detail-provider`, `detail-sources`, `source-item` (`data-source-id`), `detail-sources-empty`, `detail-loading`, `detail-error`, `detail-empty` | `ticketId` nulo → "sem registro"; resposta e fontes por interpolação (texto) |
| Trilha de eventos | `timeline`, `timeline-event` (`data-event-type`), `timeline-empty` | ordem da API, horário e intervalo desde o evento anterior; tipos desconhecidos aparecem pelo nome bruto |
| Catálogo | `catalog-search`, `catalog-team`, `catalog-count`, `catalog-list`, `catalog-item` (`data-catalog-id`), `catalog-detail`, `catalog-detail-version`, `catalog-detail-text`, `catalog-detail-missing`, `catalog-loading`, `catalog-error`, `catalog-error-retry`, `catalog-empty`, `catalog-clear`, `catalog-refresh` | filtro puro `filterCatalog()` (sem acento, todos os termos, equipe exata) testado sem DOM |
| Selo de estado | `status-badge` (`data-status`) | rótulo PT-BR + símbolo (✓ / ↗ / ✕) |

Foco: após cada navegação o foco vai para `[data-focus-target]` (título do detalhe) ou para o `h1`
da página; `scroll-margin-top` evita que o cabeçalho fixo do mobile cubra o título.

## 4. Wireframes

Desktop (≥ 1024 px) — painel de atendimentos:

```
┌──────────┬──────────────────────────────────────────────────────────────┐
│ ◇ Reparo │  Atendimentos                         [● API ok]  [Encerrar] │
│ em Fluxo │ ┌───────────────────────┐ ┌────────────────────────────────┐ │
│ Vértice  │ │ Novo atendimento      │ │ RQ-… · CX-003   [↗ Encaminhado]│ │
│          │ │ Ativo [CX-003]        │ │ Pergunta                       │ │
│ ▸ Atend. │ │ Pergunta [.........]  │ │ Resposta (texto, não comando)  │ │
│   Catál. │ │ Chave: 3f2a…  [Enviar]│ │ Registro: TCK-12 · prov: local │ │
│          │ ├───────────────────────┤ │ Fontes: PROC-01 v2 · Operações │ │
│          │ │ Fila  [todos ▾]       │ │ Trilha ●──●──●──●              │ │
│          │ │ ▸ CX-003 ↗ 10:31      │ │  recebido  resposta  encaminh. │ │
│          │ │   CX-001 ✓ 10:12      │ └────────────────────────────────┘ │
│          │ └───────────────────────┘                                    │
└──────────┴──────────────────────────────────────────────────────────────┘
```

Mobile (< 720 px): barra superior com marca e navegação em abas; colunas
empilham (formulário → fila → detalhe); a trilha vira lista vertical.

```
┌─────────────────────────┐
│ ◇ Reparo em Fluxo   [⏻] │
│ [Atendimentos][Catálogo]│
├─────────────────────────┤
│ Novo atendimento        │
│ Fila                    │
│ Detalhe + trilha  ●     │
│                   │     │
│                   ●     │
└─────────────────────────┘
```

Catálogo: busca textual + filtro por equipe + contador "n de m" à esquerda;
detalhe (título, id, versão, equipe, texto integral) à direita, empilhado no
mobile.

## 5. Escrita

- PT-BR, frases curtas, verbos de ação ("Enviar atendimento", "Tentar de novo").
- Erros dizem o que aconteceu e o que fazer; nunca mostram token ou stack.
- `409` (mesma chave, corpo diferente) → "Esta chave de idempotência já foi usada com
  outro conteúdo. Gere uma nova chave para enviar uma pergunta diferente."
- `409` com `Retry-After` (chave ainda em processamento) → pede nova tentativa com a mesma chave.
- `201` = atendimento novo; `200` + `Idempotent-Replayed: true` = repetição reconhecida.
- Estado `pending` (em processamento) é exibido como selo neutro "Em processamento".
- Provedor e modo de execução são exibidos como dado (`provider`), sem prometer
  qualidade.

## 6. Limites

Este documento descreve a interface; não certifica acessibilidade. Verificações
automatizadas em `web/`: testes unitários (Vitest), e um teste de navegador **com
rede simulada** (`e2e/mock`, identificado como MOCK) que mede contraste calculado
dos textos visíveis, foco, ausência de rolagem horizontal e estados
carregando/vazio/erro em desktop e mobile. Esse teste valida só a interface; as
evidências de execução contra os serviços reais vêm de `e2e/real`, executado na
integração com gateway e IA ativos. Não houve teste com leitor de tela.
