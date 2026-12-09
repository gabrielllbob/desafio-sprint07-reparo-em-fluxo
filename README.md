# Reparo em Fluxo — Sprint 07

Integração de sistemas e automação com IA para uma rede varejista **fictícia** (Vértice): a equipe de loja
registra uma dúvida sobre um equipamento, um modelo de linguagem local responde citando um procedimento
versionado e um gateway decide, por regras fixas, se o atendimento é respondido, encaminhado para manutenção
ou enviado para revisão humana. Todos os dados são sintéticos; nada é enviado a sistemas reais.

```
Angular (web/, :4200) ──/api, JWT──▶ Gateway ASP.NET Core .NET 10 (api/, :5087) ──X-Internal-Token──▶ FastAPI (ai/, :8057)
                                       │ SQLite: atendimentos, eventos, registros          │ SQLite FTS5: catálogo versionado
                                       │ regras de encaminhamento, idempotência, retentativa│ ONNX local (Qwen2.5 0,5B q4) · adaptador Gemini
```

Tudo roda em `127.0.0.1`, **sem Docker e sem privilégios de administrador**. Passo a passo em
[`docs/OPERACAO.md`](docs/OPERACAO.md).

## Roteiro para conferir sem instalar

| O que conferir | Onde |
|---|---|
| Registro de validação (comandos, contagens, limites) | [`docs/evidencias/VALIDACAO.md`](docs/evidencias/VALIDACAO.md) |
| Captura da interface com o modelo ONNX local | [`docs/assets/screenshots/01-politica-onnx.png`](docs/assets/screenshots/01-politica-onnx.png) |
| Saída do Playwright (18 casos, serviços locais e gerador de teste) | [`docs/evidencias/playwright.txt`](docs/evidencias/playwright.txt) |
| Ingestão: consulta antes/depois do lote novo e lotes inválidos rejeitados | [`ai/eval/results/ingest-demo.txt`](ai/eval/results/ingest-demo.txt) |
| Perguntas e critérios da avaliação de qualidade | [`ai/eval/questions.json`](ai/eval/questions.json) |
| Resultado completo da avaliação com o modelo 0,5B | [`ai/eval/results/onnx-qwen2.5-0.5b.json`](ai/eval/results/onnx-qwen2.5-0.5b.json) |
| Requisitos e critérios de aceitação | [`PLANO.md`](PLANO.md) |
| Diagramas (fonte Mermaid) | [`arquitetura.mmd`](docs/assets/diagrams/arquitetura.mmd), [`sequencia.mmd`](docs/assets/diagrams/sequencia.mmd) |
| Roteiro dos testes de navegador | [`web/e2e/real/scenarios.spec.ts`](web/e2e/real/scenarios.spec.ts) |
| Design system e seletores de teste | [`docs/DESIGN_SYSTEM.md`](docs/DESIGN_SYSTEM.md) |

![Atendimento respondido pelo Qwen2.5 0,5B ONNX local, com fonte PROC-001 v1.0](docs/assets/screenshots/01-politica-onnx.png)

## O que foi demonstrado e o que não foi

| Item | Situação | Evidência |
|---|---|---|
| Inferência local ONNX (Qwen2.5-0.5B-Instruct q4, revisão `22942cb`) pela API FastAPI | **Executada**: 23 perguntas, CPU, Windows 11 | `ai/eval/results/onnx-qwen2.5-0.5b.json` |
| Mesmo modelo pela interface (Angular → gateway → FastAPI) | **Executada**: um atendimento (CX-003, estado *Respondido*, fonte PROC-001 v1.0, sem registro de manutenção, ≈11 s) | captura + `VALIDACAO.md` |
| Fluxo completo no navegador (Edge, desktop e viewport móvel) | **18/18 aprovados** com os três serviços locais e **gerador determinístico de teste** (`test-double`) no lugar do modelo | `docs/evidencias/playwright.txt` |
| Ingestão versionada, consulta antes/depois, rejeição de lote inválido | **Executada** pela CLI | `ai/eval/results/ingest-demo.txt` |
| Retentativa limitada e falhas do provedor | Coberta por testes automatizados (servidor de teste HTTP no .NET; falhas injetadas no FastAPI); não exercitada no navegador | `api/tests/`, `tests/ai/test_api.py` |
| Adaptador Gemini | **Não validado contra a nuvem** (sem credencial autorizada); só testes de contrato com transporte simulado | `tests/ai/test_gemini_contract.py` |
| Qwen2.5 1,5B | Avaliação **não concluída**; sem resultado final publicado | — |

O gerador de teste valida contratos e cenários; não mede qualidade de geração. A captura com ONNX é uma
observação isolada e usou só o lote inicial do catálogo (PROC-001 v1.0); a avaliação carregou os dois lotes
(PROC-001 vigente em v1.1).

## Suítes de teste (execução local, Windows 11)

| Camada | Comando (da raiz) | Resultado |
|---|---|---|
| FastAPI | `ai/.venv/Scripts/python -m pytest tests/ai -q` | 65 aprovados, 2 ignorados (inferência real só com `REPARO_RUN_MODEL_TESTS=1`) |
| Gateway .NET | `dotnet test api/Reparo.slnx --nologo` | 80 aprovados |
| Angular | `npm --prefix web test` e `npm --prefix web run build` | 36 aprovados; build de produção concluído |
| Navegador | `npm --prefix web run e2e` (serviços ativos, `E2E_PASSCODE`) | 18 aprovados em 47,6 s, gerador `test-double` |

## Avaliação de qualidade do modelo 0,5B (7 dez. 2026)

Conjunto de 23 perguntas (11 de desenvolvimento, 12 reservadas), executado na CPU local
(`python -m reparo_ai.evaluate`). Estado correto e resposta fiel são medidos em separado.

| Métrica | Resultado |
|---|---|
| HTTP 200 | 23/23 |
| Decisão correta entre responder e abster-se (fora do catálogo, o modelo não é chamado) | 23/23 |
| Fonte esperada recuperada | 16/16 |
| Citação dentro das fontes recuperadas | 16/16 |
| `needs_review` igual ao esperado | 21/23 (H05: revisão desnecessária por número não sustentado; H11: falha recorrente não sinalizada) |
| Fatos esperados presentes (comparação lexical) | 22/30; 9 de 16 respostas com todos os fatos; 4 de 9 no subconjunto reservado |
| Respostas com número não sustentado | 1 |
| Latência dos casos respondidos | mediana 43,13 s; máximo 87,72 s |

A presença lexical de fatos não equivale a correção factual, e o conjunto é pequeno. Os resultados não
certificam precisão, segurança ou adequação a decisões reais. `onnx-qwen2.5-0.5b-prompt-v1.json` guarda uma
rodada anterior do mesmo modelo com outro prompt (9/30 fatos), mantida para comparação.

## Regras centrais

- **O modelo não escreve.** Ele devolve texto, fontes e um sinal de revisão; o gateway decide o estado
  (`answered`, `escalated`, `failed`) e cria registros internos `MNT-`/`REV-` no SQLite. Nenhum e-mail ou
  chamada externa é feito.
- **Fonte é dado.** Conteúdo de pergunta, procedimento e status entra delimitado no prompt; a interface exibe
  tudo como texto. A única ferramenta é de leitura e fica presa ao equipamento do atendimento.
- **Idempotência durável.** `Idempotency-Key` repetida com o mesmo corpo devolve o mesmo atendimento (200);
  com corpo diferente, 409.
- **Logs sem conteúdo sensível.** Não registram pergunta, resposta, passe, JWT ou token interno (há testes).

## Estrutura

| Pasta | Conteúdo | Detalhes |
|---|---|---|
| `web/` | SPA Angular 22 (standalone, signals), Vitest, Playwright | [`web/README.md`](web/README.md) |
| `api/` | Gateway ASP.NET Core .NET 10, JWT, SQLite, xUnit | [`api/README.md`](api/README.md) |
| `ai/` | FastAPI, recuperação SQLite FTS5, ONNX Runtime, adaptador Gemini | [`ai/README.md`](ai/README.md) |
| `knowledge/` | Lotes JSON de procedimentos e cadastro de equipamentos (sintéticos) | [`knowledge/README.md`](knowledge/README.md) |
| `tests/ai/` | Testes do serviço de IA | — |
| `docs/` | Operação, evidências, design system, diagramas | [`docs/OPERACAO.md`](docs/OPERACAO.md) |

Pesos do modelo, bancos SQLite, logs e segredos não são versionados (`.gitignore`); os pesos são baixados
de uma revisão fixada e conferidos por sha256 (`ai/models.lock.json`).

## Limites

Projeto acadêmico de demonstração, sem implantação em nuvem e sem uso produtivo. Os testes de contraste,
foco e controle de acesso são verificações delimitadas, não auditoria de segurança nem conformidade de
acessibilidade; não houve teste com leitor de tela. A latência na CPU (dezenas de segundos por resposta)
limita o uso interativo do modelo local.
