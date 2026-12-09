# Gateway .NET 10 — Reparo em Fluxo (Sprint 07)

API autenticada (JWT) entre a SPA Angular (`web/`, via proxy `/api`) e o serviço de IA FastAPI (`ai/`).
Persistência própria em SQLite (arquivo separado do índice da IA). Somente dados sintéticos; loopback.

## Executar

```bash
cd api
export REPARO_JWT_KEY='<>= 32 bytes aleatórios>'     # obrigatório (HS256)
export REPARO_DEMO_PASSCODE='<passe de demo, >= 8>'  # obrigatório
export REPARO_INTERNAL_TOKEN='<mesmo valor do ai/>'  # obrigatório (header X-Internal-Token)
dotnet run --project src/Reparo.Api                  # escuta http://127.0.0.1:5087
dotnet test Reparo.slnx                              # testes (não exigem ai/ rodando)
```

Swagger UI: `http://127.0.0.1:5087/swagger` (documento: `/openapi/v1.json`, botão *Authorize* com o token).

| Variável | Padrão | Observação |
|---|---|---|
| `REPARO_JWT_KEY` | — | Recusa iniciar se ausente ou < 32 bytes. |
| `REPARO_DEMO_PASSCODE` | — | Comparação em tempo constante (SHA-256 + `FixedTimeEquals`). |
| `REPARO_INTERNAL_TOKEN` | — | Enviado só ao serviço de IA. |
| `REPARO_AI_URL` | `http://127.0.0.1:8057` | **Somente loopback** (127.0.0.1, ::1, localhost); outro host impede a inicialização. |
| `REPARO_DB_PATH` | `.local/reparo-gateway.db` | Relativo ao content root (`src/Reparo.Api/`). Use para um banco de QA separado. |
| `REPARO_JWT_ISSUER` / `REPARO_JWT_AUDIENCE` | `reparo-gateway` / `reparo-web` | Validados no token. |
| `REPARO_JWT_MINUTES` | `60` | 1–480. |
| `REPARO_AI_TIMEOUT_SECONDS` | `100` | Timeout por tentativa (1–120); acima dos timeouts de geração (90 s) + fila (5 s) do `ai/`, para não abortar inferência local legítima. |
| `REPARO_AI_MAX_ATTEMPTS` | `3` | Total de tentativas (1–5). |
| `REPARO_AI_RETRY_DELAY_MS` | `300` | Backoff exponencial: 300, 600 ms… |
| `REPARO_PENDING_LEASE_SECONDS` | `120` | Prazo após o qual um atendimento `pending` órfão (queda do processo) pode ser retomado. |
| `ASPNETCORE_URLS` / `--urls` | `http://127.0.0.1:5087` | Sobrescreve a porta. |

Erros de configuração citam apenas o nome da variável, nunca o valor.
`UseAppHost=false`: `dotnet run` executa `dotnet Reparo.Api.dll` (nesta máquina, o `.exe` nativo em Downloads é bloqueado pela política local).

## Rotas (`/api`)

| Rota | Auth | Semântica |
|---|---|---|
| `GET /health` | anônima | `200 {status:"ok"}` (não consulta a IA). |
| `POST /session` `{passcode}` | anônima, 20/min por IP | `200 {token, expiresAt}`; `400` corpo inválido/vazio; `401` passe incorreto; `429` limite. |
| `POST /requests` + `Idempotency-Key: <uuid>` `{question, asset}` | JWT | `201` novo (header `Location`); `200` repetição idempotente (`Idempotent-Replayed: true`, mesmo objeto); `409` mesma chave com corpo diferente **ou** ainda em processamento (`Retry-After`); `400` chave ausente/não-UUID, pergunta 3–1000 caracteres, `asset` `^[A-Z]{2,5}-\d{3}$` (normalizado para maiúsculas). |
| `GET /requests` | JWT | Até 200 atendimentos, mais recentes primeiro. |
| `GET /requests/{id}` | JWT | Item ou `404`. |
| `GET /catalog` | JWT | Repasse validado de `GET /catalog` da IA → `[{id,title,version,text,team}]`; `503` após tentativas esgotadas; `502` resposta inválida. |

Atendimento (camelCase): `{id, question, asset, status, answer, sources[{id,title,version,text,team}], ticketId, events[{type, at}], provider}`.
**Status HTTP ≠ estado**: uma falha do provedor gera `201` com `status:"failed"`. Durante o processamento o registro aparece como `pending`.

## Regras fixas de encaminhamento (`Workflow/EscalationPolicy.cs`)

O modelo só fornece dados (`answer`, `sources`, `needs_review`, `tool_used` — aceito como booleano, formato do `ai/`, ou texto); campos extras (`status`, `ticket_id`, `review_reasons`…) são ignorados. Toda escrita é decidida pelo gateway:

1. IA indisponível (503/timeout/conexão após N tentativas), token rejeitado (401/403, sem retentativa), erro não transitório (sem retentativa) ou resposta malformada → `failed`, sem ticket, texto fixo sem orientação.
2. Sem fonte do catálogo → `escalated` para revisão humana (`REV-nnnnnn`, um por atendimento); o texto do modelo é descartado (não inventa orientação).
3. `needs_review = true` (ou ausente — padrão seguro) → `escalated` para manutenção (`MNT-nnnnnn`), **reutilizado** enquanto houver registro aberto para o mesmo equipamento; o ticket aberto é enviado à IA como `existing_ticket`.
4. Caso contrário → `answered` com fontes versionadas.

Tickets são registros internos no SQLite; nenhum e-mail ou chamada externa é feita. A numeração é uma sequência única para MNT/REV.

Eventos: `received`, `resumed`, `ai_attempt_failed` (um por tentativa transitória), `ai_answered`, `ai_unavailable`, `ai_rejected`, `ai_invalid_response`, `ai_error`, `answered`, `escalated`, `ticket_created`, `ticket_reused`, `failed`.

## Idempotência durável (`Data/RequestStore.cs`)

- SQLite WAL + `synchronous=FULL`; cada transição em `BEGIN IMMEDIATE` (claim, e finalização + eventos + ticket na mesma transação).
- Hash SHA-256 de `asset` + `question` normalizados; chave única por `idempotency_key`.
- Claim com *lease token*: concorrentes recebem `409`; após o prazo, uma repetição retoma o atendimento e o trabalhador antigo não consegue mais gravar.
- Sobrevive a reinício do processo (testado).

## Logs

Registram id do atendimento, equipamento, tentativa/motivo (`http_503`, `timeout`, `connection_error`), estado e provedor. **Nunca** a pergunta, passe, token JWT, chave JWT ou token interno (headers `X-Internal-Token`/`Authorization` redigidos no log do HttpClient). Verificado por teste com logger em nível Trace.

## Testes (`tests/Reparo.Api.Tests`)

xUnit + `WebApplicationFactory` com um **double HTTP real em loopback** do contrato FastAPI (`FakeAiServer`, porta efêmera, exige `X-Internal-Token`). Cada teste usa um SQLite próprio em `bin/.../qa-data/`.
Cobertura: JWT (expirado, emissor, audiência, chave, `alg:none`), sessão, Swagger, validação de configuração, os cenários 1–4 e 6 do plano, concorrência, reinício, lease, timeouts, 4xx/5xx, resposta malformada, injeção de campos pelo modelo, logs sanitizados, catálogo.

Limites: o double valida contrato e cenários injetados, **não** a qualidade da geração; a integração com o `ai/` real deve ser exercitada separadamente. O cenário 5 (ingestão) pertence ao `ai/`; o gateway apenas repassa `GET /catalog`.
