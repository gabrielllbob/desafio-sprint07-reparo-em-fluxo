# Serviço de IA — Reparo em Fluxo (Sprint 07)

FastAPI em `127.0.0.1:8057`. Responde dúvidas sobre equipamentos da rede fictícia Vértice usando um
catálogo versionado de procedimentos (SQLite FTS5), com fontes citadas, abstenção quando o catálogo não
cobre a pergunta e uma única ferramenta **somente leitura** (status do equipamento do atendimento).
Registrar/encaminhar atendimento é responsabilidade do gateway .NET, a partir de `needs_review`.

## Instalação (local, sem admin, sem Docker)

Python 3.13 (testado com 3.13.14, Windows 11, CPU).

```powershell
cd ai
py -3.13 -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt     # runtime: requirements.txt
.venv\Scripts\python -m reparo_ai.weights fetch                 # baixa Qwen2.5-0.5B-Instruct ONNX q4 (~786 MB) da revisão fixada
#   alternativa sem rede, de uma cópia local já existente (sha256 verificado):
#   .venv\Scripts\python -m reparo_ai.weights fetch --from-dir <pasta com model_q4.onnx, tokenizer.json, config.json>
.venv\Scripts\python -m reparo_ai.weights verify
```

Pesos fixados em `models.lock.json` (repositório, commit e sha256 de cada arquivo):

| Chave | Origem | Revisão | sha256 de `model_q4.onnx` |
|---|---|---|---|
| `qwen2.5-0.5b-instruct-onnx-q4` (padrão) | `onnx-community/Qwen2.5-0.5B-Instruct` | `22942cb7d7ba` | `09235a3b…f3296` |
| `qwen2.5-1.5b-instruct-onnx-q4` (opcional) | `onnx-community/Qwen2.5-1.5B-Instruct` | `d54957e3af1b` | `70c24509…ddea6` |

O serviço recalcula o sha256 completo ao carregar; arquivo ausente ou divergente deixa o `/health` em
`degraded` e `/answer` em 503 `model_unavailable` — não há fallback.

## Ingestão explícita do catálogo

```powershell
cd ai
.venv\Scripts\python -m reparo_ai.cli ingest ..\knowledge\batches\catalogo-2026.12.0.json
.venv\Scripts\python -m reparo_ai.cli ingest ..\knowledge\batches\catalogo-2026.12.1.json
.venv\Scripts\python -m reparo_ai.cli search "portal antifurto disparando" --asset AFT-001
.venv\Scripts\python -m reparo_ai.cli ingest ..\knowledge\batches\invalidos\invalido-regressao-versao.json   # exit 3, nada muda
.venv\Scripts\python -m reparo_ai.cli provenance --id PROC-001
```

Banco: `REPARO_AI_DB` (padrão `ai/data/reparo-ai.db`, arquivo próprio da IA). Regras: lote validado por
inteiro antes de gravar; uma transação; versão `MAJOR.MINOR` só sobe; mesma versão com conteúdo
diferente = conflito; reimportar o mesmo arquivo é idempotente; marcadores de template de chat ou
caracteres de controle no texto rejeitam o lote. Cada tentativa (aceita ou rejeitada) fica em
`ingest_attempts`. Transcrição real: `eval/results/ingest-demo.txt`.

## Execução

```powershell
cd ai
$env:REPARO_INTERNAL_TOKEN = "<segredo com 16+ caracteres, o mesmo configurado no gateway>"
.venv\Scripts\python -m uvicorn reparo_ai.main:app_factory --factory --host 127.0.0.1 --port 8057
```

(bash: `REPARO_INTERNAL_TOKEN=... .venv/Scripts/python -m uvicorn reparo_ai.main:app_factory --factory --host 127.0.0.1 --port 8057`)

O modelo carrega em segundo plano (≈20 s); até lá `/health` mostra `provider_state: loading` e
`/answer` responde 503 `model_loading`.

| Variável | Padrão | Uso |
|---|---|---|
| `REPARO_INTERNAL_TOKEN` | — (obrigatória, ≥16) | valor exigido em `X-Internal-Token` |
| `REPARO_PROVIDER` | `onnx` | `onnx` (local real), `gemini` (nuvem, exige chave), `test-double` (só testes) |
| `REPARO_ONNX_MODEL` | `qwen2.5-0.5b-instruct-onnx-q4` | ou `qwen2.5-1.5b-instruct-onnx-q4` |
| `REPARO_ONNX_DIR` | `ai/.models/<modelo>` | pasta dos pesos |
| `REPARO_ONNX_THREADS` | `6` | threads intra-op do onnxruntime |
| `REPARO_MAX_NEW_TOKENS` | `160` | limite de geração |
| `REPARO_GENERATION_TIMEOUT_S` | `90` | prazo da geração → 503 `model_timeout` |
| `REPARO_QUEUE_TIMEOUT_S` | `5` | espera por vaga (1 geração por vez) → 503 `busy` |
| `REPARO_AI_DB`, `REPARO_ASSETS` | `ai/data/reparo-ai.db`, `knowledge/assets.json` | dados |
| `GEMINI_API_KEY`, `REPARO_GEMINI_MODEL`, `REPARO_GEMINI_TIMEOUT_S` | —, `gemini-2.5-flash`, `20` | adaptador Gemini |
| `REPARO_ALLOW_TEST_DOUBLE`, `REPARO_TEST_DOUBLE_FAIL_FIRST` | —, `0` | test double e falhas injetadas (E2E) |

## Contrato HTTP

| Rota | Auth | Resposta |
|---|---|---|
| `GET /health` | aberta | `{status: ok\|degraded, provider, provider_state, catalog:{procedures, latest_batch}, version}` |
| `GET /catalog` | token | `[{id,title,version,text,team}]` vigentes, ordenados por id |
| `GET /catalog/provenance` | token | lotes (arquivo, sha256, data), tentativas e versão vigente por procedimento (aditivo) |
| `POST /answer` | token | corpo `{question (3–600), asset (^[A-Z]{2,4}-\d{3}$, cadastrado), existing_ticket?}` |

`POST /answer` → `{answer, sources:[{id,title,version,text,team}], provider, needs_review, tool_used, review_reasons, request_id}`
(`review_reasons` e `request_id` são aditivos). `version` é string (`"1.1"`).

- `provider`: `onnx-local:qwen2.5-0.5b-instruct-onnx-q4@22942cb`, `gemini:<modelo>`, `test-double:deterministic`
  ou `retrieval-abstention` (modelo **não** invocado: pergunta fora do catálogo, `sources: []`).
- `review_reasons` possíveis: `no_applicable_procedure`, `asset_status_fault`, `persistent_failure_reported`,
  `missing_citation`, `citation_outside_sources`, `unsupported_numbers`, `generation_truncated`, `tool_policy_violation`.
  `needs_review = len(review_reasons) > 0`.
- Erros: 401 `unauthorized`; 422 `invalid_input` (sem eco da entrada) ou `unknown_asset`; 503 com `Retry-After: 2`
  (`model_loading`, `model_unavailable`, `model_timeout`, `busy`, `provider_*`, `injected_transient_failure`);
  502 `provider_rejected`. Corpo: `{error, detail, request_id}`; cabeçalho `X-Request-Id` (aceita o do gateway).
- Logs operacionais (`reparo_ai`): JSON com request_id, provedor, latência, desfecho, motivos e ids de fonte.
  Nunca a pergunta, a resposta, o token ou a chave (há teste para isso).

## Pipeline de resposta

1. Recuperação FTS5 (bm25, termos `[a-z0-9]` com prefixo — o texto do usuário nunca entra na sintaxe FTS5)
   e cobertura ponderada por IDF; cobertura < 0,5 ⇒ abstenção sem chamar o modelo.
2. Seleção de contexto: melhor procedimento (+ segundo se cobertura ≥ 0,6). Se a pergunta relata falha
   persistente e o procedimento remete a outro ("siga o procedimento PROC-002"), o destino vira o principal.
3. Ferramenta `get_asset_status`: presa ao `asset` do atendimento (enum de um valor), 1 chamada, leitura.
   - ONNX/test double: sem chamada de função nativa; o orquestrador chama por **regra fixa** quando a
     pergunta relata falha. Gemini: o **modelo** decide (function calling), o servidor revalida nome/argumento.
4. Geração. ONNX: decodificação gulosa própria com cache KV; o texto começa com o prefixo imposto
   `Segundo o procedimento [PROC-xxx] (vX.Y): ` (a citação vem da recuperação, não do modelo).
5. Verificação determinística: citações ⊆ fontes, números da resposta presentes nas fontes/pergunta/status.

Conteúdo de pergunta, fonte e status entra no prompt delimitado e com `<|`/`|>` neutralizados.

## Provedores — o que foi exercitado

| Provedor | Estado | Evidência |
|---|---|---|
| ONNX local (Qwen2.5 0.5B q4) | **inferência local exercitada** | [Resultado completo](eval/results/onnx-qwen2.5-0.5b.json); não há resultado final publicado para 1.5B |
| Gemini REST | **adaptador disponível, não exercitado contra a nuvem** (sem chave autorizada no ambiente) | `tests/ai/test_gemini_contract.py` usa `httpx.MockTransport`: valida formato, política e erros, não a nuvem |
| Test double | só testes/E2E, exige `REPARO_ALLOW_TEST_DOUBLE=1`, identifica-se em `provider` e no texto | `tests/ai/test_api.py` |

Para exercitar o Gemini quando houver credencial autorizada: `REPARO_PROVIDER=gemini`, `GEMINI_API_KEY=<chave>`,
rodar `python -m reparo_ai.evaluate --provider gemini --out eval/results/gemini.json` (o avaliador inicia a aplicação no próprio processo).

Retentativa controlada para o E2E do gateway (cenário 6):
`REPARO_PROVIDER=test-double REPARO_ALLOW_TEST_DOUBLE=1 REPARO_TEST_DOUBLE_FAIL_FIRST=2` ⇒ as 2 primeiras
gerações devolvem 503 `injected_transient_failure`, a 3ª responde 200.

## Testes e avaliação

```powershell
# da raiz do projeto
ai\.venv\Scripts\python -m pytest tests\ai -q                           # rápidos, sem rede, sem modelo
$env:REPARO_RUN_MODEL_TESTS = "1"; ai\.venv\Scripts\python -m pytest tests\ai\test_onnx_real.py -q   # modelo real (lento)

cd ai
.venv\Scripts\python -m reparo_ai.evaluate --provider onnx --out eval/results/onnx-qwen2.5-0.5b.json
.venv\Scripts\python -m reparo_ai.report eval/results/onnx-qwen2.5-0.5b.json --out eval/RELATORIO-QUALIDADE.md
```

Resultados e limitações medidas: [registro de validação](../docs/evidencias/VALIDACAO.md).
