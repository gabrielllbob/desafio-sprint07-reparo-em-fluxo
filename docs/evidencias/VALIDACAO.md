# Validação — Sprint 07

## Evidência da aplicação com modelo local

A captura `../assets/screenshots/01-politica-onnx.png`, fornecida por Gabriel no teste de 9 dez. 2026, mostra o atendimento do ativo CX-003 retornando HTTP 201 e estado Respondido. O painel identifica Qwen2.5 0,5B quantizado em ONNX (`22942cb`), uma fonte (`PROC-001` v1.0) e nenhum registro de manutenção criado para a consulta. A resposta reproduziu o máximo de dois reinícios por turno. A trilha na tela mostra cerca de 11 s entre recebimento e resposta da IA; é uma observação isolada, não uma média. Identificadores operacionais foram ocultados na figura pública.

A demonstração da figura usou o lote inicial, com a versão 1.0. A avaliação separada abaixo carrega também o segundo lote. A versão 1.0 da captura não é a versão vigente no catálogo da avaliação.

## Suítes de engenharia

A [rodada focal de falhas e idempotência](gateway-falhas-idempotencia.txt) teve 13 aprovações, com falhas controladas por servidor HTTP de teste. Não soma casos à suíte principal nem demonstra falhas de um provedor externo.

Execuções locais em Windows 11:

| Camada | Comando | Resultado | Escopo |
|---|---|---|---|
| FastAPI | `ai/.venv/Scripts/python -m pytest tests/ai -q` | 65 passaram, 2 ignorados por opt-in de modelo, um aviso de depreciação | Contratos e regras locais |
| Gateway | `dotnet test api/Reparo.slnx --nologo` | 80 passaram | Inclui retentativas e falhas controladas, persistência e sessão; usa um servidor de teste |
| Angular | `npm --prefix web test`; `npm --prefix web run build` | 36 passaram; build concluído | Interface isolada; 308,78 kB iniciais brutos e 84,03 kB de transferência estimada |
| Navegador | `npm --prefix web run e2e` com serviços ativos e passe válido | 18 passaram em 47,6 s | Edge, desktop e viewport móvel, três serviços ativos e gerador determinístico de teste |

Os nove cenários do navegador, executados nos dois perfis, foram: autenticação e verificação de saúde, senha inválida, entrada inválida, política com fonte versionada, registro de manutenção por falha persistente, revisão de pergunta fora do catálogo, reenvio idempotente/conflito, catálogo e foco por teclado. O roteiro está em `web/e2e/real/scenarios.spec.ts`; o log publicado contém somente as linhas de testes e a contagem final. A rodada não atesta acessibilidade geral, inferência em nuvem ou fidelidade de um LLM.

## Pipeline e avaliação do modelo

- [Ingestão antes/depois e tentativas negativas](../../ai/eval/results/ingest-demo.txt).
- [Perguntas e critérios de avaliação](../../ai/eval/questions.json).
- [Resultados completos do Qwen2.5 0,5B em ONNX](../../ai/eval/results/onnx-qwen2.5-0.5b.json).

No ensaio local de 7 dez. 2026, 23/23 receberam HTTP 200 e 16/16 casos aplicáveis tiveram a fonte esperada. Das 16 respostas avaliadas quanto ao conteúdo, somente 9 incluíram todos os fatos esperados. Foram encontrados 22 de 30 fatos esperados; uma resposta continha número não sustentado. No subconjunto reservado foram 4 de 9 respostas completas pelo critério de fatos. A mediana entre casos respondidos foi 43,13 s. São verificações por critérios definidos no conjunto, não certificação de segurança ou precisão. Nenhuma chamada Gemini ou Amazon Bedrock foi comprovada; o modelo de 1,5B não tem resultado final incluído.
