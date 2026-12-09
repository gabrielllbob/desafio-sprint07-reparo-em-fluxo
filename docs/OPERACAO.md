# Guia de operação — Reparo em Fluxo (Sprint 07)

Como instalar, executar, testar e diagnosticar os três serviços em uma estação Windows, **sem Docker e sem
privilégios de administrador**. Tudo fica na pasta do projeto e escuta apenas em `127.0.0.1`.
Os comandos usam PowerShell e partem da raiz do repositório, salvo indicação.

| Serviço | Pasta | Porta | Dados |
|---|---|---|---|
| SPA Angular (`ng serve` com proxy `/api`) | `web/` | 4200 | — |
| Gateway ASP.NET Core | `api/` | 5087 | `REPARO_DB_PATH` (padrão `api/src/Reparo.Api/.local/reparo-gateway.db`) |
| Serviço de IA FastAPI | `ai/` | 8057 | `REPARO_AI_DB` (padrão `ai/data/reparo-ai.db`), pesos em `ai/.models/` |

## 1. Pré-requisitos

Versões usadas na validação: Windows 11, Python 3.13.14, .NET SDK 10.0.401, Node.js 24.21.0 (o `web/` exige
24.15 ou superior) com npm, e Microsoft Edge instalado (o Playwright usa o canal `msedge`, sem baixar
navegadores). Todos podem ser instalados no perfil do usuário. Espaço: cerca de 0,8 GB para os pesos do
modelo 0,5B. CPU é suficiente; não há uso de GPU.

O gateway usa `UseAppHost=false`: `dotnet run` executa a DLL com `dotnet`, sem gerar um `.exe` próprio,
o que evita bloqueio de executáveis em pastas como `Downloads` por política local.

## 2. Instalação

```powershell
# Serviço de IA: ambiente virtual local
py -3.13 -m venv ai\.venv
ai\.venv\Scripts\python -m pip install -r ai\requirements-dev.txt

# Pesos do Qwen2.5-0.5B-Instruct ONNX q4 (~786 MB), revisão e sha256 fixados em ai\models.lock.json
cd ai
.venv\Scripts\python -m reparo_ai.weights fetch
.venv\Scripts\python -m reparo_ai.weights verify
cd ..

# Gateway
dotnet build api\Reparo.slnx

# Interface
npm --prefix web ci
```

Sem rede para o Hugging Face, use uma cópia já baixada (o sha256 é conferido do mesmo jeito):
`.venv\Scripts\python -m reparo_ai.weights fetch --from-dir <pasta com model_q4.onnx, tokenizer.json, config.json>`.

## 3. Segredos da sessão

Gere valores novos a cada execução e não os grave em arquivos versionados (`.env` está no `.gitignore`).
Rode no **primeiro** terminal e copie as três linhas `$env:...` exibidas para os demais terminais:

```powershell
$py = "ai\.venv\Scripts\python"
$env:REPARO_INTERNAL_TOKEN = & $py -c "import secrets; print(secrets.token_urlsafe(32))"  # IA e gateway (>= 16)
$env:REPARO_JWT_KEY        = & $py -c "import secrets; print(secrets.token_urlsafe(48))"  # gateway (>= 32 bytes)
$env:REPARO_DEMO_PASSCODE  = & $py -c "import secrets; print(secrets.token_urlsafe(18))"  # passe de login (>= 8)
"`$env:REPARO_INTERNAL_TOKEN='$env:REPARO_INTERNAL_TOKEN'"
"`$env:REPARO_JWT_KEY='$env:REPARO_JWT_KEY'"
"`$env:REPARO_DEMO_PASSCODE='$env:REPARO_DEMO_PASSCODE'"
```

O gateway recusa iniciar com variável ausente ou curta e cita só o nome dela, nunca o valor.

## 4. Catálogo de procedimentos

A ingestão é explícita, validada por lote inteiro e registrada em `ingest_attempts`.

```powershell
cd ai
.venv\Scripts\python -m reparo_ai.cli ingest ..\knowledge\batches\catalogo-2026.12.0.json
.venv\Scripts\python -m reparo_ai.cli search "portal antifurto disparando sem motivo" --asset AFT-001   # abstain: true
.venv\Scripts\python -m reparo_ai.cli ingest ..\knowledge\batches\catalogo-2026.12.1.json              # PROC-001 → 1.1, entra PROC-011
.venv\Scripts\python -m reparo_ai.cli search "portal antifurto disparando sem motivo" --asset AFT-001   # PROC-011
.venv\Scripts\python -m reparo_ai.cli ingest ..\knowledge\batches\invalidos\invalido-regressao-versao.json  # rejeitado, código de saída 3
.venv\Scripts\python -m reparo_ai.cli provenance --id PROC-001
cd ..
```

Para outro banco, defina `REPARO_AI_DB` (ou `--db <arquivo>`) antes da ingestão **e** ao subir o serviço.
Transcrição de uma execução real: [`ai/eval/results/ingest-demo.txt`](../ai/eval/results/ingest-demo.txt).

## 5. Execução com o modelo ONNX local

Três terminais, todos com as variáveis da seção 3.

**Terminal 1 — IA** (`REPARO_PROVIDER` padrão é `onnx`):

```powershell
cd ai
.venv\Scripts\python -m uvicorn reparo_ai.main:app_factory --factory --host 127.0.0.1 --port 8057
```

O modelo carrega em segundo plano (cerca de 20 s). Aguarde `provider_state: ready` antes de usar a
interface; durante a carga, `/answer` responde 503 `model_loading` e o gateway pode esgotar as tentativas:

```powershell
Invoke-RestMethod http://127.0.0.1:8057/health
```

**Terminal 2 — gateway:**

```powershell
cd api
dotnet run --project src\Reparo.Api        # http://127.0.0.1:5087 · Swagger em /swagger
```

Alternativa usada nas rodadas de validação, após `dotnet build`:
`cd api\src\Reparo.Api; $env:ASPNETCORE_URLS = "http://127.0.0.1:5087"; dotnet bin\Debug\net10.0\Reparo.Api.dll`.

**Terminal 3 — interface:**

```powershell
cd web
npm start                                   # http://127.0.0.1:4200, proxy /api → 127.0.0.1:5087
```

Abra `http://127.0.0.1:4200`, entre com o valor de `REPARO_DEMO_PASSCODE` e envie, por exemplo, o ativo
`CX-003` com "Qual é a política para reiniciar o leitor do caixa?". Na CPU da validação, cada resposta do
0,5B levou de ≈10 s a ≈90 s; a interface mostra o estado *Em processamento* enquanto isso.

> A captura `docs/assets/screenshots/01-politica-onnx.png` foi obtida com o build de produção
> (`npm --prefix web run build`) servido por um proxy local de loopback para `/api`, com ONNX e só o lote
> `catalogo-2026.12.0` ingerido. O caminho `npm start` acima é o mesmo usado nos testes de navegador com o
> gerador de teste; com o modelo ONNX, ele não tem rodada automatizada registrada.

Para encerrar, `Ctrl+C` em cada terminal.

## 6. Uso direto pela API

Com o gateway ativo, no terminal que tem `REPARO_DEMO_PASSCODE`:

```powershell
$base  = "http://127.0.0.1:5087/api"
$login = @{ passcode = $env:REPARO_DEMO_PASSCODE } | ConvertTo-Json
$token = (Invoke-RestMethod -Method Post -Uri "$base/session" -ContentType "application/json" -Body $login).token

$key   = [guid]::NewGuid().ToString()
$hdr   = @{ Authorization = "Bearer $token"; "Idempotency-Key" = $key }
$body  = [Text.Encoding]::UTF8.GetBytes((@{ question = "Qual é a política para reiniciar o leitor do caixa?"; asset = "CX-003" } | ConvertTo-Json))

$r1 = Invoke-WebRequest -UseBasicParsing -Method Post -Uri "$base/requests" -Headers $hdr -ContentType "application/json; charset=utf-8" -Body $body -TimeoutSec 400
$r1.StatusCode                                   # 201 = novo atendimento
($r1.Content | ConvertFrom-Json) | Select-Object id, status, ticketId, provider

$r2 = Invoke-WebRequest -UseBasicParsing -Method Post -Uri "$base/requests" -Headers $hdr -ContentType "application/json; charset=utf-8" -Body $body
$r2.StatusCode; $r2.Headers["Idempotent-Replayed"]   # 200 e true: mesma chave e corpo, sem duplicar

Invoke-RestMethod -Uri "$base/requests" -Headers @{ Authorization = "Bearer $token" }
Invoke-RestMethod -Uri "$base/catalog"  -Headers @{ Authorization = "Bearer $token" }
```

Reenviar a mesma `$key` com outro corpo resulta em `409` (o PowerShell lança exceção). O status HTTP é
separado do estado: falha do provedor após as tentativas gera `201` com `status: "failed"`.

## 7. Execução com o gerador de teste e testes de navegador

O Playwright de `web/e2e/real` roda contra os serviços reais e **não** os inicia. A rodada registrada
(18 aprovados) usou bancos novos, só o lote `catalogo-2026.12.0` e o gerador determinístico
(`test-double`), que se identifica no campo `provider` e no texto da resposta.

Terminal 1, com os segredos da seção 3:

```powershell
$env:REPARO_PROVIDER = "test-double"; $env:REPARO_ALLOW_TEST_DOUBLE = "1"
$env:REPARO_AI_DB = "$PWD\ai\data\e2e-catalogo.db"
cd ai
.venv\Scripts\python -m reparo_ai.cli ingest ..\knowledge\batches\catalogo-2026.12.0.json
.venv\Scripts\python -m uvicorn reparo_ai.main:app_factory --factory --host 127.0.0.1 --port 8057 --no-access-log
```

Terminal 2: `$env:REPARO_DB_PATH = "$PWD\api\src\Reparo.Api\.local\e2e-gateway.db"; cd api; dotnet run --project src\Reparo.Api`.
Terminal 3: `cd web; npm start`. Terminal 4:

```powershell
$env:E2E_PASSCODE = $env:REPARO_DEMO_PASSCODE   # sem ele os testes são pulados, não aprovados
npm --prefix web run e2e                        # desktop 1366×900 e Pixel 7; relatório em web/e2e-report/real
```

Remova os arquivos `e2e-*.db*` antes de uma nova rodada limpa. `npm --prefix web run e2e:mock` roda só
a interface com rede simulada e não é evidência de integração.

## 8. Testes automatizados e avaliação

```powershell
ai\.venv\Scripts\python -m pytest tests\ai -q          # 65 aprovados, 2 ignorados: sem rede e sem modelo
dotnet test api\Reparo.slnx --nologo                    # 81 aprovados; servidor de teste HTTP no lugar da IA
npm --prefix web test                                   # 36 aprovados (Vitest)
npm --prefix web run build                              # build de produção em web\dist\web

# Inferência real nos 2 testes opcionais (lento; exige os pesos)
$env:REPARO_RUN_MODEL_TESTS = "1"; ai\.venv\Scripts\python -m pytest tests\ai\test_onnx_real.py -q
```

Avaliação de qualidade (23 perguntas de `ai/eval/questions.json`). Não precisa do serviço no ar: cria um
banco temporário, ingere os dois lotes e chama a aplicação em processo. Na CPU da validação, as 23 requisições
somaram cerca de 13 min.

```powershell
cd ai
.venv\Scripts\python -m reparo_ai.evaluate --provider onnx --out eval\results\onnx-qwen2.5-0.5b.json
.venv\Scripts\python -m reparo_ai.report eval\results\onnx-qwen2.5-0.5b.json --out eval\RELATORIO-QUALIDADE.md
```

`--model qwen2.5-1.5b-instruct-onnx-q4` avalia o modelo opcional (pesos com
`reparo_ai.weights fetch --model qwen2.5-1.5b-instruct-onnx-q4`); essa avaliação não foi concluída
neste projeto.

## 9. Falha do provedor e retentativa

O gateway faz até `REPARO_AI_MAX_ATTEMPTS` (padrão 3) tentativas com espera de 300 ms, 600 ms… e grava
um evento `ai_attempt_failed` por falha transitória. Para observar o comportamento à mão, suba a IA no modo
da seção 7 acrescentando:

```powershell
$env:REPARO_TEST_DOUBLE_FAIL_FIRST = "2"   # as 2 primeiras gerações devolvem 503 injected_transient_failure
```

O esperado é um atendimento `answered` com dois eventos `ai_attempt_failed` na trilha; com valor maior que
as tentativas, `failed` sem registro de manutenção. Essa combinação é coberta pelos testes automatizados
(`api/tests`, `tests/ai/test_api.py`); a demonstração manual não tem registro publicado.

## 10. Adaptador Gemini (não validado)

O adaptador existe, mas **nenhuma chamada à nuvem foi feita**: não havia credencial autorizada no
ambiente. Os testes de `tests/ai/test_gemini_contract.py` usam transporte HTTP simulado. Com uma chave
autorizada:

```powershell
$env:GEMINI_API_KEY = "<chave autorizada>"         # não versionar; não colar em logs
cd ai
.venv\Scripts\python -m reparo_ai.evaluate --provider gemini --out eval\results\gemini.json
```

Para o serviço, `REPARO_PROVIDER=gemini` (modelo em `REPARO_GEMINI_MODEL`, padrão `gemini-2.5-flash`).
Só trate o Gemini como validado se houver um resultado gerado dessa forma.

## 11. Logs e dados

- IA: linhas JSON do logger `reparo_ai` com `request_id`, provedor, latência, desfecho, motivos de revisão
  e ids de fonte. Gateway: id do atendimento, equipamento, tentativa/motivo, estado e provedor.
- Nenhum dos dois registra pergunta, resposta, passe, JWT, chave JWT ou token interno.
- Reiniciar do zero: pare os serviços e apague `ai\data\*.db*` e `api\src\Reparo.Api\.local\*.db*`
  (ou os arquivos indicados em `REPARO_AI_DB`/`REPARO_DB_PATH`). Bancos, logs e pesos estão no `.gitignore`.

## 12. Diagnóstico

| Sintoma | Causa provável | Ação |
|---|---|---|
| Serviço não sobe: endereço em uso | porta 4200, 5087 ou 8057 ocupada | `netstat -ano \| findstr :5087`; encerre o processo do próprio usuário ou troque a porta |
| `/health` da IA `degraded`, `/answer` 503 `model_unavailable` | pesos ausentes ou sha256 divergente | `ai\.venv\Scripts\python -m reparo_ai.weights verify` (em `ai/`) e `fetch` |
| 503 `model_loading` | modelo ainda carregando | aguarde `provider_state: ready` |
| 503 `busy` ou `model_timeout` | uma geração por vez; fila de 5 s; geração limitada a 90 s | aguarde e reenvie com a mesma chave |
| Gateway encerra na inicialização | `REPARO_JWT_KEY` curta, variável ausente ou `REPARO_AI_URL` fora do loopback | revise a seção 3 |
| Atendimento `failed` com evento `ai_unavailable` | IA parada ou ainda carregando | confira o `/health` da IA e reenvie |
| Atendimento `failed` com evento `ai_rejected` | `REPARO_INTERNAL_TOKEN` diferente entre IA e gateway | use o mesmo valor nos dois terminais |
| 409 com `Retry-After` | a mesma chave ainda está em processamento | aguarde e repita a mesma chave |
| Testes de navegador "pulados" | `E2E_PASSCODE` ausente | defina com o mesmo valor do gateway |
| Login falha após recarregar a página | o token fica só em memória, por desenho | entre novamente |

Referências por camada: [`ai/README.md`](../ai/README.md), [`api/README.md`](../api/README.md),
[`web/README.md`](../web/README.md), [`knowledge/README.md`](../knowledge/README.md).
