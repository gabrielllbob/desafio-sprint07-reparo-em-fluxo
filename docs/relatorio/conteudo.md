<!-- Fonte única do relatório. Gerado por scripts/build_report.py. Não usar ponto e vírgula nem barra vertical dentro de células de tabela. -->
@meta|resumo|Este relatório descreve o Reparo em Fluxo, protótipo de assistente interno para uma rede varejista fictícia, desenvolvido para o Desafio Sprint 07. O objetivo foi integrar uma aplicação a um modelo de linguagem por API, construir um pipeline de conhecimento versionado e automatizar o registro e o encaminhamento de atendimentos. A solução combina interface Angular, gateway ASP.NET Core com SQLite, serviço FastAPI com busca textual FTS5 e o modelo Qwen2.5 0,5B quantizado em ONNX, executado em CPU. O gateway decide, por regras fixas, se o atendimento é respondido, encaminhado à manutenção ou enviado à revisão, e evita duplicidade com chave de idempotência. Em 23 perguntas sintéticas, a fonte esperada foi recuperada em 16 de 16 casos aplicáveis, mas apenas 9 de 16 respostas continham todos os fatos previstos, com mediana de 43,13 s por resposta. Os testes de navegador usaram um gerador determinístico e não medem a qualidade do modelo. Não houve validação em nuvem. Os resultados demonstram a integração em ambiente acadêmico e indicam melhorias, sem certificar precisão ou segurança para uso real.
@meta|palavras|integração por API; automação de fluxo de trabalho; recuperação textual; idempotência; inteligência artificial generativa.
@meta|abstract|This report describes Reparo em Fluxo, an internal assistant prototype for a fictional retail chain, built for Challenge Sprint 07. The goal was to integrate an application with a language model through an API, build a versioned knowledge pipeline and automate the recording and routing of support requests. The solution combines an Angular interface, an ASP.NET Core gateway backed by SQLite, a FastAPI service with FTS5 full-text search and the Qwen2.5 0.5B model quantized to ONNX and run on CPU. The gateway uses fixed rules to decide whether a request is answered, routed to maintenance or sent to human review, and an idempotency key prevents duplicates. On 23 synthetic questions the expected source was retrieved in 16 of 16 applicable cases, but only 9 of 16 answers contained every expected fact, with a median of 43.13 s per answer. The browser tests used a deterministic generator and do not measure model quality. No cloud validation took place. The results show the integration in an academic setting and point to improvements, without certifying accuracy or security for real use.
@meta|keywords|API integration; workflow automation; text retrieval; idempotency; generative artificial intelligence.

# 1 INTRODUÇÃO

A Vértice é uma rede varejista fictícia. Em suas lojas, dúvidas operacionais surgem enquanto o atendimento ao público continua: um leitor deixa de registrar códigos, uma impressora atola ou um portal antifurto dispara sem causa aparente. Quando a orientação depende de mensagens dispersas e de confirmação informal com a manutenção, o mesmo problema é descrito mais de uma vez e a equipe responsável pode receber um chamado sem o histórico das tentativas já realizadas. Não se assume que uma empresa real tenha esses problemas nem que a solução economize determinado tempo: o cenário foi construído para testar a integração e tornar as decisões inspecionáveis.

## 1.1 Problema e justificativa

O enunciado do Desafio 07 propõe um assistente capaz de receber perguntas, consultar uma base de conhecimento, gerar respostas com um modelo integrado por API e registrar as interações, executando automaticamente as etapas do atendimento (DESAFIO 07, [2026]). A questão deste trabalho é: como integrar uma aplicação a um modelo de linguagem por API para produzir orientação apoiada em procedimentos vigentes e, quando necessário, registrar um atendimento rastreável sem delegar ao modelo a autoridade de executar ações?

A justificativa para automatizar não é eliminar a revisão humana, e sim separar a rotina repetitiva de registro e encaminhamento da decisão que exige julgamento técnico. Um erro na resposta precisa ser rastreável ao procedimento recuperado, à geração ou à transição do fluxo, em vez de desaparecer em uma conversa sem histórico.

## 1.2 Objetivos

O objetivo geral é implementar e validar um protótipo de atendimento interno. Os objetivos específicos são:

a) integrar interface, gateway e serviço de IA com autenticação, validação de entradas e contratos de erro;

b) ingerir e disponibilizar procedimentos versionados em uma base consultável;

c) persistir perguntas, respostas e eventos, com reenvio seguro;

d) encaminhar os casos segundo regras explícitas e testáveis;

e) medir separadamente a integração, a fidelidade das respostas e o comportamento em falhas.

## 1.3 Método e escopo

O método combina estudo aplicado de caso sintético, implementação em três serviços, ensaio de ingestão antes e depois de um lote novo, testes automatizados por camada, testes de navegador e avaliação com perguntas predefinidas. A prática cobre ativos e procedimentos representativos de loja. Ficam fora do escopo: dados pessoais, ordens de serviço reais, mensageria externa, implantação em nuvem e uso produtivo.

O enunciado admite Amazon Bedrock, OpenAI API ou equivalente para o modelo, e Step Functions, n8n ou equivalente para a automação (DESAFIO 07, [2026]). Este trabalho adotou equivalentes locais: um modelo compacto em ONNX, executado em CPU, e um fluxo programado no gateway. A escolha evita depender de credencial externa, mas impõe latência elevada e menor capacidade de redação. Nenhuma chamada a serviço de nuvem foi feita (seção 8).

## 1.4 Organização do relatório

A seção 2 trata da integração por API e da arquitetura. A seção 3 descreve o pipeline de dados. A seção 4 detalha a automação do fluxo e o modelo de dados. A seção 5 apresenta a demonstração no navegador. A seção 6 reúne a validação e a análise de erros. A seção 7 trata de monitoramento, segurança e melhorias. A seção 8 explica como reproduzir o trabalho, e a seção 9 apresenta as considerações finais. A correspondência com os 13 passos do enunciado está no Quadro 1.

@table|quadro|Correspondência entre os passos do enunciado e as evidências|Elaboração própria, a partir de Desafio 07 ([2026]).|Passo;Situação;Onde verificar|1 Selecionar modelo acessível por API;Atendido com modelo local. Qwen2.5 0,5B em ONNX, acessado pela API HTTP do FastAPI. Bedrock não foi usado;Seções 1.3, 2.3 e 8|2 Aplicação que envia solicitações e recebe respostas;Atendido. Angular, gateway e FastAPI;Seções 2 e 5|3 Tratamento de erros e validação de entradas;Atendido nas três camadas;Seção 2.4|4 Base de conhecimento;Atendido. 11 procedimentos sintéticos em dois lotes versionados;Seção 3.1|5 Ingestão e processamento;Atendido. CLI com validação do lote inteiro, versões e procedência;Seção 3.2|6 Disponibilizar para consulta;Atendido. Índice FTS5 e rotas do catálogo;Seção 3.3|7 Registrar perguntas e respostas;Atendido. Tabelas requests e request_events;Seção 4.1|8 Notificações ou registros de atendimento;Atendido só como registro interno. Não há envio de notificação externa;Seção 4.2|9 Documentar a automação;Atendido. Estados, eventos e diagramas;Seção 4|10 Testar perguntas diferentes;Atendido. 23 perguntas, 18 cenários de navegador e suítes por camada;Seção 6|11 Avaliar a qualidade das respostas;Atendido, com limites. Critérios lexicais em amostra pequena;Seção 6.3|12 Limitações e melhorias;Atendido;Seções 6.4 e 7.4|13 Envio no AVA com link e PDF;PDF com o link do repositório. O envio é feito pelo estudante;Seção 8 e formulário final

# 2 ARQUITETURA E INTEGRAÇÃO POR API

## 2.1 Visão geral

A interface Angular coleta ativo e pergunta e exibe fila, estado, provedor, fonte e trilha de eventos. O gateway ASP.NET Core recebe a chamada HTTP, valida sessão, corpo e chave de idempotência, registra a interação no SQLite e chama o serviço interno FastAPI. A interface usa a mesma origem, com o prefixo `/api`, por meio do proxy do servidor de desenvolvimento. O FastAPI valida o token de serviço, recupera procedimentos em seu SQLite FTS5 e, quando há base aplicável, chama o Qwen2.5-0.5B-Instruct quantizado em ONNX (RAMÍREZ, [s. d.]; ONNX RUNTIME, [s. d.]). A API devolve texto, fontes, indicação de revisão e metadados. O gateway é o responsável pela persistência e pelas transições. A resposta do modelo é texto, não código, e não autoriza escrita. Os dois bancos têm responsabilidades distintas e não compartilham arquivo.

@figure|docs/assets/diagrams/arquitetura.png|Arquitetura da aplicação e limites entre serviços|Elaboração própria, a partir da implementação.

## 2.2 Endpoints, autorização e contrato de erro

O gateway expõe `POST /api/session`, `GET /api/health`, `POST /api/requests`, `GET /api/requests`, `GET /api/requests/{id}` e `GET /api/catalog`, além do documento `/openapi/v1.json` e da interface Swagger em `/swagger`. Os métodos e códigos de status seguem a semântica do HTTP (FIELDING; NOTTINGHAM; RESCHKE, 2022). Os erros de validação são devolvidos no formato de detalhes de problema (NOTTINGHAM; WILDE; DALAL, 2023).

A autenticação do usuário usa JWT (JONES; BRADLEY; SAKIMURA, 2015), assinado com HS256, com emissor, audiência e expiração obrigatórios, tolerância de relógio de 30 s e validade padrão de 60 minutos. O passe de demonstração é comparado em tempo constante, e a rota de sessão aceita 20 requisições por minuto por endereço. A configuração segue as práticas descritas pela documentação do ASP.NET Core (MICROSOFT, 2026). Na interface, o token fica apenas em memória e é anexado às chamadas protegidas por um interceptador. A comunicação entre o gateway e o FastAPI usa um segredo interno no cabeçalho `X-Internal-Token`, comparado em tempo constante. Não há CORS configurado, porque a interface e a API compartilham origem.

@table|quadro|Rotas, proteção e finalidade|Elaboração própria, a partir do código-fonte.|Serviço;Rota;Proteção;Finalidade|Gateway;POST /api/session;Passe da demonstração e limite de taxa;Emite JWT temporário|Gateway;GET /api/health;Anônima;Saúde do gateway|Gateway;POST /api/requests;JWT e Idempotency-Key;Registra e processa o atendimento|Gateway;GET /api/requests e /api/requests/{id};JWT;Lista ou detalha atendimento e eventos|Gateway;GET /api/catalog;JWT;Catálogo vigente de procedimentos|FastAPI;POST /answer;X-Internal-Token;Responde com fonte ou se abstém|FastAPI;GET /catalog e /catalog/provenance;X-Internal-Token;Catálogo e procedência dos lotes|FastAPI;GET /health;Aberta, em loopback;Estado do provedor e do índice

A criação de um atendimento retorna 201. Repetir a mesma chave com o mesmo corpo devolve o registro anterior com 200 e o cabeçalho `Idempotent-Replayed: true`. Reutilizar a chave com outro corpo gera 409, e o mesmo código com `Retry-After` indica que o atendimento ainda está em processamento. O status HTTP descreve a requisição e não se confunde com o estado do atendimento: uma falha do provedor após as tentativas resulta em 201 com estado `failed`. O cabeçalho `Idempotency-Key` segue a proposta em discussão na IETF, ainda não publicada como padrão (JENA; DALAL; TISHKIN, 2026).

## 2.3 Escolha e uso do modelo

O modelo escolhido é o Qwen2.5-0.5B-Instruct, de uma família de modelos de linguagem descrita por Yang et al. (2024), na quantização de quatro bits e execução em CPU pelo ONNX Runtime. A quantização reduz o tamanho dos pesos e o custo de memória, ao preço de possível perda de qualidade (ONNX RUNTIME, [s. d.]). Os critérios da escolha foram: executar sem credencial externa e sem GPU, ter pesos verificáveis por SHA-256 e atender português em instruções curtas. O contraponto é a latência, que na CPU da validação chegou a dezenas de segundos por resposta.

Os parâmetros de inferência foram fixados no serviço. A decodificação é gulosa, escolhendo sempre o token de maior pontuação, sem temperatura nem amostragem. Há penalidade de repetição de 1,1, limite de 160 novos tokens, seis threads de CPU e uma geração por vez, com fila de espera de 5 s e prazo de 90 s por geração. A resposta começa com um prefixo forçado que cita o procedimento e a versão. A escolha de decodificação gulosa favorece respostas reproduzíveis e fiéis ao trecho, mas elimina a diversidade que a temperatura e o parâmetro topP controlariam em serviços como o Amazon Bedrock (AMAZON WEB SERVICES, [s. d.]a; AMAZON WEB SERVICES, [s. d.]c). Um adaptador para Gemini existe no código, com temperatura 0,1, mas nunca foi executado contra a nuvem.

## 2.4 Validação de entradas e tratamento de erros

Cada camada valida de forma independente. No gateway, a pergunta tem de 3 a 600 caracteres após remoção de espaços, o código do ativo segue `^[A-Z]{2,4}-[0-9]{3}$` (normalizado para maiúsculas), a chave é um UUID obrigatório e o corpo é limitado a 16 KiB, com 413 acima disso. O FastAPI repete essas regras, recusa campos extras e confere se o ativo existe no cadastro, devolvendo 422 sem ecoar a entrada. A interface aplica os mesmos limites antes de enviar. Essas verificações acompanham as recomendações sobre validação de propriedades e consumo irrestrito de recursos em APIs (OWASP API SECURITY PROJECT, 2023).

Durante esta revisão, a leitura do código revelou uma divergência: o gateway aceitava perguntas de até 1.000 caracteres e códigos de ativo com cinco letras, enquanto o FastAPI aceitava 600 caracteres e quatro letras. Uma entrada nessa faixa passava pelo gateway, era recusada pela IA com 422 e terminava como atendimento `failed`, sem orientação ao usuário. Os limites do gateway e da interface foram alinhados aos do serviço de IA, o teste de entrada inválida passou a cobrir 601 caracteres e cinco letras, e a suíte do gateway subiu de 80 para 81 testes aprovados. Os 18 cenários de navegador não foram reexecutados depois desse alinhamento.

# 3 PIPELINE DE DADOS E RECUPERAÇÃO

## 3.1 Base de conhecimento

A base é sintética: 11 procedimentos em dois lotes JSON versionados (`catalogo-2026.12.0` e `catalogo-2026.12.1`), mais um cadastro de equipamentos com tipo, descrição e estado. Cada procedimento tem identificador, versão no formato maior.menor, título, texto, equipe responsável, tipos de ativo atendidos e palavras-chave. Nenhum conteúdo foi extraído de uma empresa real.

## 3.2 Ingestão e processamento

A ingestão é explícita, por linha de comando, e o lote inteiro é validado antes de qualquer alteração. A importação é transacional, de modo que um lote com erro não deixa o catálogo parcialmente atualizado. Uma versão só pode subir, e o mesmo lote reimportado com conteúdo idêntico não altera nada. Conteúdo diferente sob o mesmo identificador de lote é rejeitado, assim como texto com marcação de modelo de conversa, que poderia ser interpretado como instrução. Cada tentativa, aceita ou rejeitada, é registrada com arquivo, SHA-256, resultado e detalhe, o que permite verificar a origem de cada versão. A preparação do texto normaliza caixa e acentos, descarta termos curtos e palavras vazias e reduz termos longos ao radical, uma etapa de limpeza análoga à preparação de dados descrita para catálogos de dados em serviços gerenciados (AMAZON WEB SERVICES, [s. d.]e).

@table|quadro|Ensaio de ingestão incremental|Elaboração própria, a partir de ai/eval/results/ingest-demo.txt.|Etapa;Observação|Lote catalogo-2026.12.0;10 procedimentos incluídos. A busca sobre o portal antifurto no ativo AFT-001 se abstém|Lote catalogo-2026.12.1;PROC-011 é inserido e PROC-001 passa à versão 1.1|Mesma consulta após o segundo lote;PROC-011 v1.0 é recuperado com cobertura 1,0|Lote com regressão de versão;A importação é rejeitada, com código de saída 3, e a versão vigente é preservada

A captura da seção 5 usa só o primeiro lote e por isso mostra PROC-001 v1.0. A avaliação da seção 6 carregou os dois lotes e, para o mesmo procedimento, usou a v1.1. Trata-se de uma diferença de contexto, não de contradição entre figura e resultados.

@link|Transcrição da atualização e da rejeição|ai/eval/results/ingest-demo.txt

## 3.3 Consulta e abstenção

O FTS5 é o mecanismo de busca textual do SQLite e não um índice de vetores semânticos (SQLITE, 2026). A consulta monta uma expressão de prefixos a partir dos radicais da pergunta, sem inserir o texto do usuário na sintaxe de busca. O ranking BM25 do FTS5, com pesos diferentes para título, texto e palavras-chave, serve apenas de critério de desempate. A pontuação principal é a cobertura: a soma do peso (idf) dos radicais encontrados dividida pela soma do peso de todos os radicais da pergunta, com acréscimo de 0,1 quando o tipo do ativo corresponde ao procedimento. Se a melhor cobertura fica abaixo de 0,5, o serviço se abstém, não chama o modelo, devolve uma mensagem padrão sem fontes e marca o caso para revisão.

Na avaliação de integração, um sufixo artificial no texto da pergunta reduziu a cobertura do procedimento correto de 1,0 para 0,3194. O sufixo foi retirado do roteiro de teste, já que a chave UUID isola cada atendimento, e o algoritmo de busca não foi alterado. O episódio evidencia a sensibilidade da cobertura a termos irrelevantes. O limiar 0,5 foi escolhido com as perguntas de desenvolvimento e não foi validado em um conjunto independente.

# 4 AUTOMAÇÃO DO FLUXO E MODELO DE DADOS

## 4.1 Estados, eventos e decisão

O `POST /api/requests` autenticado é o gatilho do fluxo. O gateway reserva o atendimento com estado `pending` e um prazo de posse (lease) de 120 s, chama a API de IA e finaliza com um de três estados. A decisão é feita por regras fixas no gateway, nunca pelo modelo:

a) se a IA não responde de forma válida, o estado é `failed`, a resposta é um texto fixo sem fontes e nenhum registro de manutenção é criado;

b) se a resposta não traz fontes, o estado é `escalated` com um registro de revisão (REV), e o texto do modelo é descartado;

c) se a IA sinaliza necessidade de revisão, o estado é `escalated` com um registro de manutenção (MNT), preservando resposta e fontes;

d) nos demais casos, o estado é `answered`.

Cada passo gera um evento na trilha: `received`, `ai_attempt_failed` (uma vez por tentativa transitória), `ai_answered`, `answered` ou `escalated`, `ticket_created` ou `ticket_reused`, e, nas falhas, um dos eventos `ai_unavailable`, `ai_rejected`, `ai_invalid_response` ou `ai_error` seguido de `failed`. Se um processo morre durante o atendimento e o prazo expira, o reenvio com a mesma chave gera o evento `resumed` e retoma o atendimento. A chamada à IA não é cancelada se o cliente desconecta.

@table|quadro|Regras de decisão do gateway|Elaboração própria, a partir de EscalationPolicy.cs.|Condição observada;Estado final;Registro criado;Conteúdo devolvido|IA indisponível, rejeitada ou com resposta inválida;failed;Nenhum;Texto fixo de falha, sem fontes|Resposta sem fontes;escalated;REV;Texto fixo de ausência de base|Resposta com sinal de revisão;escalated;MNT, reaproveitado se já houver um aberto para o ativo;Resposta e fontes do modelo|Resposta com fontes e sem sinal de revisão;answered;Nenhum;Resposta e fontes do modelo

O sinal de revisão é produzido pelo serviço de IA a partir de verificações determinísticas, e não pelo modelo: ausência de procedimento aplicável, citação fora das fontes recuperadas, citação ausente, números na resposta que não existem no contexto, estado do ativo em falha ou manutenção, relato de falha persistente na pergunta (por exemplo, “já reiniciei” ou “não resolveu”), resposta truncada por limite de tokens e violação da política de ferramenta.

## 4.2 Registros em vez de notificações

O passo 8 do enunciado pede notificações ou registros de atendimento (DESAFIO 07, [2026]). O protótipo cria registros internos no SQLite, com identificador sequencial de seis dígitos e prefixo MNT- ou REV-. Os dois tipos compartilham a mesma sequência, e um registro de manutenção aberto é reaproveitado para o mesmo ativo, garantido por um índice único parcial. Nenhum e-mail, mensagem ou chamada externa é feito, e nenhum código fecha um registro. Isso foi uma decisão de escopo: um envio real exigiria destinatários, consentimento e política de retenção que o ambiente sintético não tem.

## 4.3 Idempotência e retentativas

A idempotência impede que um reenvio duplique o atendimento. O gateway calcula o SHA-256 do ativo e da pergunta já normalizados e o associa à chave. A reserva ocorre em transação imediata do SQLite, e a chave é única na tabela. Uma chave nova cria o atendimento. A mesma chave com o mesmo conteúdo e estado final devolve o registro anterior. A mesma chave com conteúdo diferente gera 409, e um atendimento em andamento gera 409 com `Retry-After`.

Falhas transitórias da IA, que são HTTP 503, expiração de prazo e erro de conexão, recebem retentativa limitada: até três tentativas, com espera de 300 ms e depois de 600 ms (300 ms multiplicados por dois a cada tentativa) e prazo de 100 s por tentativa. Respostas 401 e 403 e outros erros não são repetidos. Esse padrão de erros com espera exponencial e número máximo de tentativas corresponde ao descrito para fluxos de trabalho gerenciados, como o Step Functions (AMAZON WEB SERVICES, [s. d.]b), mas aqui é implementado no próprio gateway. Falhas injetadas em testes não se confundem com indisponibilidade natural de um serviço.

@figure|docs/assets/diagrams/sequencia.png|Sequência da integração e do fluxo de atendimento|Elaboração própria, a partir da implementação.

## 4.4 Ferramenta de consulta de estado

Para perguntas que relatam falha, o orquestrador consulta o estado do ativo antes da geração. O modelo ONNX usado não tem chamada de função nativa, e por isso a decisão de consultar é uma regra fixa sobre o texto da pergunta. A ferramenta `get_asset_status` é somente leitura, presa ao ativo do atendimento, com um único parâmetro cujo valor é validado no servidor, e no máximo uma chamada por atendimento. Qualquer desvio é tratado como violação de política e força a revisão. O estado entra no prompt como dado delimitado. A métrica de ferramenta da avaliação mede essa regra e não demonstra chamada de função de um provedor comercial.

## 4.5 Modelo de dados

O gateway mantém as tabelas `requests`, `request_events` e `tickets`. O serviço de IA mantém `batches`, `procedure_versions`, `current_procedures`, `ingest_attempts` e a tabela virtual `procedures_fts`. São dois arquivos SQLite separados, sem chave estrangeira entre eles, e a ligação entre atendimento e procedimento é lógica, por identificador e versão. O banco do gateway usa o modo WAL e sincronização completa.

@figure|docs/assets/diagrams/der.png|Modelo de dados do gateway e do catálogo|Elaboração própria, a partir do código de criação das tabelas.

# 5 DEMONSTRAÇÃO NO NAVEGADOR

O teste da Figura 5 mostra a consulta sobre o reinício do leitor do caixa CX-003, com a pergunta “Qual é a política para reiniciar o leitor do caixa?”, feita pela interface com o modelo ONNX real. O painel registrou HTTP 201, estado Respondido, uma fonte (PROC-001 v1.0) e nenhum registro de manutenção. A resposta, sustentada pela fonte, informa o limite de dois reinícios por turno. O provedor visível é o Qwen2.5 0,5B ONNX local. A diferença entre o recebimento e a resposta da IA foi de cerca de 11 s na trilha, o que é uma observação isolada, sem valor de mediana nem de nível de serviço.

@figure|docs/assets/screenshots/01-politica-onnx.png|Consulta real ao modelo local, com resposta, fonte e eventos|Captura do teste do autor, 9 dez. 2026. Identificadores operacionais cobertos por tarjas.

A interface organiza entrada, fila e detalhes em painéis, e os rótulos distinguem estado, provedor e fonte sem depender apenas de cor. O contraste de texto adota o critério mínimo de 4,5:1 das diretrizes de acessibilidade (CAMPBELL et al., 2024). O teste em tela móvel foi feito em viewport de navegador. A verificação por teclado confirmou o atalho para saltar ao conteúdo e a navegação por foco visível. Isso não substitui teste com leitor de tela nem certifica acessibilidade.

# 6 VALIDAÇÃO E ANÁLISE CRÍTICA

## 6.1 Estratégia de testes

A verificação separou três coisas: contratos e regras de cada serviço, funcionamento ponta a ponta no navegador e qualidade do texto gerado. Essa separação evita que um teste verde sobre uma camada seja lido como prova sobre outra. Os testes de navegador usam o Playwright (MICROSOFT, [s. d.]) contra os três serviços reais em execução.

@table|quadro|Resultados das suítes automatizadas|Elaboração própria, a partir das execuções locais em Windows 11.|Camada;Resultado;Escopo e limite|FastAPI;65 aprovados e 2 ignorados;Regras, contratos e ingestão. Os 2 ignorados exigem os pesos e a variável REPARO_RUN_MODEL_TESTS|Gateway ASP.NET Core;81 aprovados;Persistência, idempotência, retentativas e autenticação, com servidor HTTP de teste no lugar da IA|Angular;36 aprovados e build de produção;Interface e serviços cliente. Pacote inicial de 308,78 kB brutos e 84,03 kB estimados de transferência|Navegador (Edge e Playwright);18 aprovados em 47,6 s;Três serviços reais, desktop e viewport móvel, com gerador determinístico no lugar do modelo|Fluxo de falhas e idempotência;13 aprovados;Rodada focal do gateway, salva em docs/evidencias

Os resultados de integração valem para o gerador de teste, que se identifica no campo de provedor e no texto da resposta. Eles comprovam o encadeamento entre as camadas, a autenticação, a idempotência e os estados, e não dizem nada sobre a qualidade do modelo. Além disso, as suítes foram executadas em momentos diferentes da revisão, e o alinhamento de limites da seção 2.4 foi posterior à rodada de navegador.

## 6.2 Execução de falhas

Os cenários de falha são cobertos por testes automatizados: o gateway foi exercitado com servidor de teste que devolve 503, expiração e recusa, e o FastAPI com falhas injetadas pela configuração do gerador de teste. Foram observados o limite de tentativas, os eventos `ai_attempt_failed`, a recuperação após falhas transitórias e o estado `failed` sem registro de manutenção quando as tentativas se esgotam. Esses cenários não foram exercitados pelo navegador. A demonstração manual com falha injetada está descrita no guia de operação, sem registro publicado.

@link|Rodada de 13 testes de falhas controladas e idempotência|docs/evidencias/gateway-falhas-idempotencia.txt
@link|Saída sanitizada do Playwright (18 casos)|docs/evidencias/playwright.txt

## 6.3 Avaliação da qualidade das respostas

A avaliação usou 23 perguntas sintéticas predefinidas, 11 de desenvolvimento e 12 reservadas, executadas em CPU com o modelo real e os dois lotes de catálogo, em 7 dez. 2026. Cada caso define se deve haver resposta ou abstenção, a fonte esperada, se a revisão é necessária, os fatos mínimos esperados (com alternativas de redação) e termos proibidos. A avaliação é lexical: um fato conta quando um dos termos aceitos aparece na resposta. Isso torna o procedimento reproduzível, mas pode penalizar paráfrases corretas e aceitar frases que contenham o termo e estejam erradas. O conjunto de 12 perguntas reservadas é pequeno e foi escrito pelo mesmo autor do sistema, de modo que não permite estimar generalização.

@table|tabela|Resultados do Qwen2.5 0,5B em 23 perguntas|ai/eval/results/onnx-qwen2.5-0.5b.json.|Indicador;Resultado;Interpretação|Resposta HTTP 200;23/23;O contrato funcionou, sem garantia de qualidade|Decisão correta entre responder e abster-se;23/23;Amostra pequena, usada também na calibração do limiar|Fonte esperada recuperada;16/16;Recuperar a fonte não garante fidelidade da resposta|Citação dentro das fontes recuperadas;16/16;Verificação determinística do texto|Fatos esperados presentes;22/30;Comparação lexical|Respostas com todos os fatos;9/16;4 de 9 no subconjunto reservado|Respostas com número não sustentado;1;Caso H05|Sinal de revisão igual ao esperado;21/23;Divergências em H05 e H11|Latência dos casos respondidos;Mediana de 43,13 s e máximo de 87,72 s;CPU local, sem concorrência controlada

@figure|docs/assets/charts/ensaio-onnx-qwen2.5-0.5b.png|Estados observados e fidelidade das respostas na avaliação local|Elaboração própria, a partir de ai/eval/results/onnx-qwen2.5-0.5b.json.

O resultado por caso está no Apêndice A. Os casos sem procedimento aplicável terminaram em abstenção sem chamar o modelo, e por isso têm latência inferior a 1 s. Como o limiar foi ajustado com perguntas de desenvolvimento, o acerto de abstenção não deve ser lido como taxa de generalização.

## 6.4 Análise dos erros

No caso H05, a fonte PROC-001 v1.1 estava correta, mas a resposta escreveu “1 a 2 reinícios”, introduzindo um limite inferior que o documento não estabelece. A verificação de números sinalizou o caso e o enviou à revisão, e o caso consta como divergência porque a expectativa registrada era de que não fosse necessária revisão. No caso H11, sobre atolamento recorrente, a resposta não atingiu todos os fatos esperados e a falha recorrente não foi sinalizada, e a checagem lexical também não reconheceu a equipe esperada. Nesses dois casos, o enunciado da pergunta e a saída completa estão disponíveis para reavaliação humana.

Os dados mostram um padrão: a recuperação da fonte foi perfeita nos casos aplicáveis, mas o modelo de 0,5 bilhão de parâmetros omitiu detalhes (22 de 30 fatos) e, uma vez, introduziu um número sem base. A leitura plausível é que a recuperação e as verificações determinísticas cumprem seu papel e que o gargalo está na formulação da resposta pelo modelo pequeno, embora a amostra não permita isolar a causa. O modelo de 1,5 bilhão de parâmetros foi baixado para comparação, mas a avaliação não foi concluída e nenhum resultado é apresentado.

# 7 MONITORAMENTO, SEGURANÇA E MELHORIAS

## 7.1 Logs e rastreabilidade

O diagnóstico separa o evento operacional, o log técnico e o conteúdo persistido. A pergunta e a resposta são gravadas no banco do gateway, porque são o histórico do atendimento. Os logs, por outro lado, guardam apenas dados de correlação. No gateway: identificador do atendimento, ativo, resultado da reserva, número de tentativas, motivo de cada falha, estado final, provedor e identificador do registro. No serviço de IA, uma linha JSON por resposta com identificador da requisição, número de caracteres da pergunta, latência, desfecho, indicação de revisão, motivos, provedor, uso de ferramenta, fontes (identificador e versão) e estatísticas de geração. Nenhum dos dois registra pergunta, resposta, passe, JWT, chave ou token interno, e há testes que verificam isso. Os cabeçalhos de autorização são redigidos nos logs do cliente HTTP. O identificador da requisição é propagado entre os serviços, o que permite seguir uma falha da interface até o modelo. Esses mecanismos correspondem, em escala local, à observabilidade por logs, métricas e rastros descrita para ambientes de nuvem (AMAZON WEB SERVICES, [s. d.]d).

## 7.2 Indicadores recomendados

Os indicadores recomendados são a taxa de sucesso HTTP, a proporção de atendimentos escalados, as retentativas por causa, a idade dos atendimentos pendentes, as latências p50 e p95, a taxa de fonte correta e a fidelidade avaliada por amostra. Métricas de disponibilidade exigem janela de observação e denominador. As execuções deste relatório são ensaios e não monitoramento contínuo, de modo que nenhuma disponibilidade é afirmada.

## 7.3 Segurança

O JWT fica apenas em memória na interface, e o token interno separa a autenticação do usuário da comunicação entre serviços. Os segredos são gerados a cada execução e configurados por variáveis de ambiente, enquanto bancos, logs, pesos e arquivos `.env` ficam fora do Git. Os serviços escutam em `127.0.0.1`, e o gateway recusa uma URL de IA fora do loopback. O conteúdo de pergunta, procedimento e estado entra no prompt delimitado como dado, e a interface o exibe como texto. As consultas SQL são parametrizadas. A revisão considerou riscos como autorização quebrada e consumo irrestrito de recursos, da lista de riscos de APIs da OWASP (OWASP API SECURITY PROJECT, 2023). Houve revisão estática do código e testes de autenticação, mas não auditoria de segurança, teste de invasão nem teste com dados reais. A documentação de rotas do FastAPI (`/docs`) e a do gateway (`/swagger`) ficam acessíveis sem autenticação, o que é aceitável em loopback para demonstração e deve ser desativado fora dela.

## 7.4 Limitações e melhorias propostas

Com base nas falhas observadas, propõem-se as melhorias abaixo, em ordem de prioridade.

a) Latência. A mediana de 43,13 s e o máximo de 87,72 s ultrapassam o tempo de espera aceitável de uma interface. Aumentar o prazo não resolve. O caminho é responder 202 com um identificador, processar de forma assíncrona e consultar o estado em separado, mantendo a deduplicação por chave de idempotência. Alternativas são um modelo maior com aceleração ou um serviço gerenciado.

b) Fidelidade em números e regras. Para dados críticos, como limites e prazos, devolver trechos estruturados validados em vez de texto gerado e encaminhar divergências à revisão.

c) Avaliação. Substituir a checagem lexical por revisão humana em amostra e ampliar o conjunto de perguntas inéditas, escritas por outras pessoas.

d) Recuperação. Testar sinônimos controlados, filtros por tipo de ativo e vetores de embeddings, comparando com a cobertura atual em amostra independente.

e) Eventos e notificações. Usar uma fila e um gatilho por evento para enviar avisos reais, o que exige destinatários, consentimento e política de retenção.

f) Migração para a nuvem. O gateway, o orquestrador de estados e o catálogo têm papéis análogos aos de uma função serverless, de um orquestrador de fluxos e de um catálogo de dados (AMAZON WEB SERVICES, [s. d.]f; AMAZON WEB SERVICES, [s. d.]b; AMAZON WEB SERVICES, [s. d.]e), mas nenhum desses serviços foi usado. Numa migração, comparar modelos com o mesmo prompt, limites e casos, registrar latência e falhas e estimar custo por tokens e chamadas, sem confundir estimativa com cobrança.

# 8 REPRODUÇÃO E RASTREABILIDADE

## 8.1 Escopo da validação em nuvem

Não houve chamada a Amazon Bedrock, Gemini ou qualquer serviço de nuvem, porque não havia credencial autorizada no ambiente. O adaptador Gemini é coberto por testes de contrato com transporte simulado e não deve ser tratado como validado. Também não houve hospedagem pública: a demonstração roda em `127.0.0.1`. O repositório público hospeda código e evidências, e o PDF é a entrega.

## 8.2 Execução local sem direitos de administrador

São necessários Windows 10 ou superior, Git, Python 3.13, Node.js 24.15 ou superior com npm e .NET SDK 10. A validação usou Python 3.13.14, .NET 10.0.401 e Node 24.21.0. Não foram necessários Docker nem administrador, e há cerca de 0,8 GB de pesos para baixar. O procedimento resumido é: criar o ambiente virtual do serviço de IA e instalar as dependências, baixar e verificar os pesos (revisão e SHA-256 fixados em `ai/models.lock.json`), gerar segredos temporários na sessão, ingerir os dois lotes, iniciar o FastAPI, o gateway e o Angular e abrir `http://127.0.0.1:4200`. Os comandos exatos estão no Apêndice B e no guia de operação.

## 8.3 Links e revisão fixa

Os links abaixo apontam para a revisão exata do código usada neste relatório, de modo que continuam válidos mesmo se o repositório evoluir.

@link|Repositório público|.
@link|Código e evidências na revisão desta entrega|@
@link|Guia de operação e comandos|docs/OPERACAO.md
@link|Registro de validação e escopo de cada evidência|docs/evidencias/VALIDACAO.md
@link|Plano e requisitos de aceitação|PLANO.md
@link|Design system e desenho da interface|docs/DESIGN_SYSTEM.md
@link|Perguntas e critérios da avaliação|ai/eval/questions.json
@link|Resultado completo da avaliação|ai/eval/results/onnx-qwen2.5-0.5b.json

# 9 CONSIDERAÇÕES FINAIS

O trabalho demonstrou que uma pergunta pode atravessar a interface, o gateway e uma API local de IA, retornar orientação com fonte versionada e ser registrada com trilha de eventos. O fluxo foi exercitado em caminhos distintos: resposta, encaminhamento para manutenção, revisão, falha e reenvio. O catálogo incremental passou da abstenção à recuperação correta de um procedimento novo. A revisão final também encontrou e corrigiu uma divergência de limites entre as camadas, que levava entradas válidas para o gateway a terminar em falha.

Os resultados sustentam a viabilidade técnica do protótipo acadêmico, não uma promessa de ganho de produtividade nem de confiabilidade operacional. A recuperação da fonte foi bem-sucedida, mas só 9 de 16 respostas trouxeram todos os fatos esperados, e a latência em CPU impede uso interativo. Para um piloto, as prioridades são resposta fiel para números e regras críticas, processamento assíncrono, avaliação por pessoas com perguntas inéditas e validação do ambiente de destino, inclusive em nuvem. Houve assistência de IA na implementação, na documentação e na revisão, e o autor é responsável por revisar e reproduzir os resultados.

# REFERÊNCIAS

@ref|AMAZON WEB SERVICES. **Converse**: Amazon Bedrock API reference. [S. l.]: AWS, [s. d.]a.|https://docs.aws.amazon.com/bedrock/latest/APIReference/API_runtime_Converse.html
@ref|AMAZON WEB SERVICES. **Handling errors in Step Functions workflows**: AWS Step Functions developer guide. [S. l.]: AWS, [s. d.]b.|https://docs.aws.amazon.com/step-functions/latest/dg/concepts-error-handling.html
@ref|AMAZON WEB SERVICES. **Influence response generation with inference parameters**: Amazon Bedrock user guide. [S. l.]: AWS, [s. d.]c.|https://docs.aws.amazon.com/bedrock/latest/userguide/inference-parameters.html
@ref|AMAZON WEB SERVICES. **What is Amazon CloudWatch?** Amazon CloudWatch user guide. [S. l.]: AWS, [s. d.]d.|https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/WhatIsCloudWatch.html
@ref|AMAZON WEB SERVICES. **What is AWS Glue?** AWS Glue user guide. [S. l.]: AWS, [s. d.]e.|https://docs.aws.amazon.com/glue/latest/dg/what-is-glue.html
@ref|AMAZON WEB SERVICES. **What is AWS Lambda?** AWS Lambda developer guide. [S. l.]: AWS, [s. d.]f.|https://docs.aws.amazon.com/lambda/latest/dg/welcome.html
@ref|CAMPBELL, Alastair et al. (ed.). **Web Content Accessibility Guidelines (WCAG) 2.2**. [S. l.]: W3C, 12 dez. 2024. Recomendação do W3C. Critério 1.4.3.|https://www.w3.org/TR/2024/REC-WCAG22-20241212/
@ref|DESAFIO 07: integração de sistemas e automação com IA. [S. l.: s. n.], [2026]. 4 p. Enunciado didático disponibilizado ao estudante.|
@ref|FIELDING, Roy; NOTTINGHAM, Mark; RESCHKE, Julian (ed.). **HTTP semantics**. [S. l.]: IETF, jun. 2022. RFC 9110.|https://www.rfc-editor.org/rfc/rfc9110
@ref|JENA, J.; DALAL, S.; TISHKIN, D. **The Idempotency-Key HTTP header field**. [S. l.]: IETF, 21 nov. 2026. Internet-Draft draft-ietf-httpapi-idempotency-key-header-09. Trabalho em andamento, não publicado como RFC.|https://datatracker.ietf.org/doc/draft-ietf-httpapi-idempotency-key-header/
@ref|JONES, Michael; BRADLEY, John; SAKIMURA, Nat. **JSON Web Token (JWT)**. [S. l.]: IETF, maio 2015. RFC 7519.|https://www.rfc-editor.org/rfc/rfc7519
@ref|MICROSOFT. **Configure JWT bearer authentication in ASP.NET Core**. [S. l.]: Microsoft Learn, 2026.|https://learn.microsoft.com/en-us/aspnet/core/security/authentication/configure-jwt-bearer-authentication
@ref|MICROSOFT. **Writing tests**: Playwright documentation. [S. l.]: Microsoft, [s. d.].|https://playwright.dev/docs/writing-tests
@ref|NOTTINGHAM, Mark; WILDE, Erik; DALAL, Sanjay. **Problem details for HTTP APIs**. [S. l.]: IETF, jul. 2023. RFC 9457.|https://www.rfc-editor.org/rfc/rfc9457
@ref|ONNX RUNTIME. **Quantize ONNX models**. [S. l.]: Microsoft, [s. d.].|https://onnxruntime.ai/docs/performance/model-optimizations/quantization.html
@ref|OWASP API SECURITY PROJECT. **OWASP API security top 10**: 2023 edition. [S. l.]: OWASP Foundation, 2023.|https://api-security.owasp.org/editions/2023/en/0x00-header/
@ref|RAMÍREZ, Sebastián. **FastAPI**. [S. l.]: [s. n.], [s. d.].|https://fastapi.tiangolo.com/
@ref|SQLITE. **SQLite FTS5 extension**. [S. l.]: SQLite, 2026. Página atualizada em 28 nov. 2026.|https://sqlite.org/fts5.html
@ref|YANG, An et al. **Qwen2.5 technical report**. [S. l.]: arXiv, 2024. Preprint arXiv:2412.15115.|https://arxiv.org/abs/2412.15115

@appendix|A|Resultado por caso da avaliação

@cases

Legenda: “Estado correto” indica que a decisão entre responder e abster-se e o sinal de revisão coincidiram com o esperado. “Fatos” mostra os fatos esperados encontrados sobre o total. “Fonte” indica se a fonte esperada foi retornada.

@appendix|B|Comandos de reprodução (PowerShell, a partir da raiz)

Os comandos abaixo reproduzem a instalação e a execução. Os valores de segredo são gerados na sessão e nunca devem ser gravados em arquivos versionados.

`py -3.13 -m venv ai\.venv`

`ai\.venv\Scripts\python -m pip install -r ai\requirements-dev.txt`

`cd ai; .venv\Scripts\python -m reparo_ai.weights fetch; .venv\Scripts\python -m reparo_ai.weights verify`

`dotnet build api\Reparo.slnx` e `npm --prefix web ci`

`cd ai; .venv\Scripts\python -m reparo_ai.cli ingest ..\knowledge\batches\catalogo-2026.12.0.json`

`cd ai; .venv\Scripts\python -m reparo_ai.cli ingest ..\knowledge\batches\catalogo-2026.12.1.json`

`cd ai; .venv\Scripts\python -m uvicorn reparo_ai.main:app_factory --factory --host 127.0.0.1 --port 8057`

`cd api; dotnet run --project src\Reparo.Api` (gateway em `http://127.0.0.1:5087`)

`cd web; npm start` (interface em `http://127.0.0.1:4200`)

Testes: `ai\.venv\Scripts\python -m pytest tests\ai -q`, `dotnet test api\Reparo.slnx --nologo`, `npm --prefix web test`, `npm --prefix web run build`. O guia completo, com a geração de segredos, o modo de teste e o diagnóstico de falhas, está em `docs/OPERACAO.md`.

@appendix|C|Declaração de uso de inteligência artificial

Foi utilizada assistência de inteligência artificial na implementação do protótipo, na redação e na revisão deste relatório. As decisões de escopo, as medições e as conclusões foram verificadas contra as saídas dos testes e os arquivos de evidência citados. Cabe ao autor revisar o conteúdo, reproduzir os resultados e confirmar com a instituição as regras de uso de ferramentas de IA antes do envio.
