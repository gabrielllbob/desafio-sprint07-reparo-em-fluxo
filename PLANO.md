# Reparo em Fluxo — Sprint 07

Projeto novo, independente do Sprint 06. Cenário: rede varejista fictícia Vértice, que recebe dúvidas sobre equipamentos de loja e encaminha falhas à manutenção interna. Apenas dados sintéticos; nenhum efeito em ambientes reais.

## Requisitos e provas

| Ação do enunciado | Entrega | Aceitação |
|---|---|---|
| 1 · Integração | Angular → API .NET autenticada → serviço de IA FastAPI → modelo configurado por API | Entrada inválida tratada, resposta citada, timeout/erros observáveis e modo de execução identificado. Provar separadamente inferência local e provedor em nuvem se houver credencial autorizada. |
| 2 · Pipeline | Importação JSON, validação e indexação SQLite FTS5 para catálogo de procedimentos | Importar nova versão, consultar pelo texto e mostrar versão/fonte vigente; rejeitar lote inválido. |
| 3 · Automação | Registrar interações, encaminhar atendimento com regras fixas, histórico de eventos e retentativa | Demonstrar solicitação resolvida, encaminhada, retentativa e idempotência. Modelo não tem permissão de escrita. |
| 4 · Validação | Testes de serviço, gateway e navegador; análise de qualidade com perguntas predefinidas | Apresentar evidências reais, limitações e melhorias. Estado correto e resposta fiel são métricas distintas. |
| 5 · Envio | PDF acadêmico individual `seunomecompleto_desafiosprint07.pdf`, referenciando o código e evidências públicas | PDF nominal privado, instruções do AVA e submissão separada. |

## Contrato compartilhado

Aplicação Angular em `web/`, .NET 10 em `api/`, Python/FastAPI em `ai/`. Usar loopback, portas 4200/5087/8057; SQLite para dados do gateway e índice da IA, cada um em arquivo próprio. Dependências locais. SPA usa `/api` via proxy; todo endpoint exceto saúde e sessão requer JWT. Passe de demo e chave JWT configurados pelo ambiente.

- `POST /api/session` `{passcode}` → `{token}`.
- `GET /api/health` → `{status}`; Swagger `/swagger`.
- `POST /api/requests`, header `Idempotency-Key: <uuid>`, corpo `{question, asset}` (`asset` como `CX-003`) → objeto atendimento.
- `GET /api/requests` → array de objetos atendimento; `GET /api/requests/{id}` → item.
- `GET /api/catalog` → array de `{id,title,version,text,team}`.
- Atendimento: `{id, question, asset, status, answer, sources:[{id,title,version,text,team}], ticketId: string|null, events:[{type,at}], provider}`. Estados `answered`, `escalated`, `failed`; status HTTP separado do estado. Fonte e conteúdo são dados, nunca comandos.
- FastAPI: `GET /health`; `GET /catalog`; `POST /answer` `{question,asset,existing_ticket}` → `{answer,sources,provider,needs_review,tool_used}`. Rotas internas protegidas por `X-Internal-Token`; usar 503 em falha transitória. O modelo pode consultar o status somente do equipamento informado no atendimento, com argumentos restritos. A automação que registra/encaminha é governada pelo gateway. `GET /catalog` retorna a mesma lista do gateway.

## Cenários de demonstração

1. Política sobre reiniciar o leitor do caixa; responder com fonte versionada.
2. Falha persistente — leitor do caixa 3 já testado; deve criar registro de atendimento sem enviar e-mail externo.
3. Pergunta fora do corpus; deve encaminhar para revisão sem inventar orientação.
4. Repetição com a mesma chave e corpo não duplica a interação; chave com corpo diferente dá conflito.
5. Ingestão controlada de procedimento novo, consulta antes/depois, validação negativa.
6. Falha de provedor, retentativa limitada e diagnóstico sem credencial ou pergunta em logs operacionais.

## Limites e evidências

Distinga integrações exercitadas de adaptadores disponíveis. Test doubles validam contratos e cenários injetados, não qualidade da geração. Não prometer nota, segurança certificada, uso produtivo ou implantação em nuvem sem evidência. Separar PDF nominal (privado) da documentação pública. Sprint 06 e Sprint 08 fora do escopo.
