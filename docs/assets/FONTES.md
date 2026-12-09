# Origem dos assets públicos — Sprint 07

## Diagramas (`diagrams/`)

| Arquivo | Fonte | Observação |
|---|---|---|
| `arquitetura.png` / `.svg` | `arquitetura.mmd` | Fonte sem alterações. |
| `sequencia.png` / `.svg` | `sequencia.mmd` | Em Mermaid, `;` separa instruções e quebrava a mensagem "Persistir interação e eventos; encaminhar quando aplicável". O ponto e vírgula foi escrito como a entidade `#59;`. O texto exibido continua igual. |
| `der.png` / `.svg` | `der.mmd` | DER extraído do DDL em `api/src/Reparo.Api/Data/RequestStore.cs` (gateway: `requests`, `request_events`, `tickets`) e em `ai/reparo_ai/corpus.py` (IA: `batches`, `procedure_versions`, `current_procedures`, `ingest_attempts`, `procedures_fts`). São dois arquivos SQLite separados, sem chave estrangeira entre eles. Linhas tracejadas são vínculos lógicos sem `FOREIGN KEY` declarada. |

Renderização feita localmente com Mermaid 11.17.2 no Chromium do Playwright, tema `neutral`, `securityLevel: strict` e escala 2x. Nos SVGs, os atributos `data-points` em base64 guardam só as coordenadas das arestas.

## Captura (`screenshots/01-politica-onnx.png`)

Captura real enviada por Gabriel, do teste de 9 dez. 2026 (atendimento CX-003, Qwen2.5 0,5B em ONNX). Os únicos pixels alterados são três tarjas pretas, que cobrem o ID do atendimento no cabeçalho, o `Idempotency-Key` e o ID do atendimento na confirmação. A comparação pixel a pixel com o original não encontrou nenhuma diferença fora dessas tarjas. Pergunta, resposta, fonte (`PROC-001` v1.0), estados, provedor e trilha de eventos estão como no original. A figura não mostra senha, JWT nem token interno. Os metadados PNG de origem não foram copiados.

## Gráfico (`charts/ensaio-onnx-qwen2.5-0.5b.png`)

Gráfico em preto e branco gerado por script a partir de `summary.all` em `ai/eval/results/onnx-qwen2.5-0.5b.json` (`generated_at` 2026-12-07T14:45:01+00:00; SHA-256 `860bae6162b166bb40337f8830d80d936841d727196710a79c27bdfa79b09c6e`). Cada barra usa o denominador indicado no próprio JSON:

- 23/23 HTTP 200;
- abstenção 23/23;
- fonte 16/16;
- revisão 21/23;
- ferramenta 22/22;
- citação 16/16;
- fatos 22/30;
- respostas com todos os fatos 9/16;
- respostas sem número não sustentado 15/16.

Esse último valor é calculado como 16 − 1 (`answers_with_unsupported_numbers`). A latência mostrada é a mediana de 43,13 s, com máximo de 87,72 s. Este é um ensaio local com critérios predefinidos, não uma certificação de precisão. O rodapé da imagem informa a origem.
