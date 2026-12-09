# web — Reparo em Fluxo (Angular)

Painel operacional da rede fictícia **Vértice**: registrar atendimentos sobre equipamentos,
acompanhar estado e trilha de eventos, consultar o catálogo versionado. Dados sintéticos.
Design system e seletores e2e: [`../docs/DESIGN_SYSTEM.md`](../docs/DESIGN_SYSTEM.md).

- Angular 22.3 (standalone, zoneless, signals), Node 24.15+ e npm locais.
- `/api` → `http://127.0.0.1:5087` via `proxy.conf.json` (porta 4200, loopback).
- Sessão: `POST /api/session` → token **só em memória** (`SessionStore`); o interceptor envia
  `Authorization: Bearer` apenas para `/api/*` protegidas; 401 encerra a sessão.
- Envio: `RequestSender` gera `Idempotency-Key` com `crypto.randomUUID()`, reutiliza a chave ao
  repetir o mesmo corpo após falha, mostra 201 (novo) / 200 + `Idempotent-Replayed` (repetição) e
  trata 409 (corpo diferente ou ainda em processamento).
- Resposta e fontes são renderizadas como texto (sem `innerHTML`).

## Comandos (a partir de `web/`)

```bash
npm ci                      # dependências locais
npm start                   # ng serve em 127.0.0.1:4200 com proxy /api → :5087
npm run build               # build de produção em dist/web
npm test                    # Vitest (unidade + componentes com HttpTestingController)
npm run e2e                 # Playwright CONTRA SERVIÇOS REAIS (precisa gateway, IA e npm start)
npm run e2e:mock            # Playwright de interface com rede SIMULADA (não é evidência de integração)
```

`npm run e2e` lê `E2E_PASSCODE` (obrigatório; sem ele os testes são pulados), `E2E_BASE_URL`
(padrão `http://127.0.0.1:4200`) e `E2E_CHANNEL` (padrão `msedge`; usa o navegador instalado,
sem baixar binários). Relatório em `e2e-report/real`; rastros de falha em `test-results/real`.

## Testes e o que provam

| Suite | Tipo | Prova | Não prova |
|---|---|---|---|
| `src/**/*.spec.ts` | unidade/componente, HTTP simulado | filtros puros do catálogo, trilha, cabeçalhos Bearer/Idempotency-Key, regras de chave, estados de tela, resposta tratada como texto | integração com gateway/IA |
| `e2e/mock` | navegador, **MOCK** de `/api` | estados carregando/vazio/erro, foco após navegação, contraste ≥ 4.5:1 calculado, sem rolagem horizontal (desktop e Pixel 7) | qualquer comportamento do backend |
| `e2e/real` | navegador, serviços reais | cenários 1–4 do PLANO, sessão, validação, catálogo, teclado | qualidade da geração |
