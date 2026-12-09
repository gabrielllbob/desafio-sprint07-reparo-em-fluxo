# Reparo em Fluxo: integração de sistemas e automação de atendimentos com IA

## 1 INTRODUÇÃO

A Vértice é uma rede varejista fictícia. Em suas lojas, dúvidas operacionais surgem enquanto o atendimento ao público continua: um leitor deixa de registrar códigos, uma impressora atola ou um portal antifurto dispara sem causa aparente. Quando a orientação depende de mensagens dispersas e de confirmação informal com a manutenção, o mesmo problema é descrito mais de uma vez e a equipe responsável pode receber um chamado sem o histórico das tentativas já realizadas. Não se assume que uma empresa real tenha esses problemas ou que a solução economize determinado tempo: o cenário é construído para testar a integração e tornar as decisões inspecionáveis.

A questão do trabalho é: como integrar uma aplicação a um modelo de linguagem por API para produzir orientação apoiada em procedimentos vigentes e, quando necessário, registrar um atendimento rastreável sem delegar ao modelo a autoridade de executar ações? A justificativa para automatizar não é eliminar a revisão humana, mas separar a rotina repetitiva de registro e encaminhamento da decisão que exige julgamento técnico. Um erro na resposta deve ser rastreável ao procedimento recuperado, à geração ou à transição do fluxo, em vez de desaparecer em uma conversa sem histórico.

O objetivo geral é implementar e validar um protótipo de atendimento interno. Os objetivos específicos são: integrar interface, gateway e serviço de IA com autenticação e contratos de erro; ingerir e disponibilizar procedimentos versionados; persistir perguntas, respostas e eventos; encaminhar casos segundo regras explícitas; e medir separadamente a integração, a fidelidade da resposta e o comportamento em falhas. A escolha de um modelo compacto viabiliza CPU local e evita depender de credencial externa para a prática; o contraponto é latência variável e menor capacidade de formular instruções completas. O modelo é acessado pela aplicação via API HTTP do FastAPI.

O método combina estudo aplicado de caso sintético, implementação em três serviços, ensaio de ingestão antes/depois, testes automatizados de camadas e navegador e avaliação com perguntas predefinidas. A prática cobre ativos e procedimentos representativos de loja, não dados pessoais, ordem de serviço real, mensageria externa ou ambiente produtivo. Os resultados foram confrontados com os passos e os cinco critérios do enunciado (Desafio 07, [2026]).

## 2 ARQUITETURA E INTEGRAÇÃO POR API

A interface web Angular coleta ativo e pergunta e exibe fila, estado, provedor, fonte e trilha. O ASP.NET Core recebe a chamada HTTP, valida sessão, payload e chave de idempotência, registra a interação no SQLite e chama o serviço interno FastAPI. A UI usa a mesma origem com o prefixo /api. O FastAPI valida o token de serviço, recupera procedimentos em seu SQLite FTS5 e, quando há base aplicável, chama Qwen2.5-0.5B-Instruct quantizado em ONNX. A API devolve conteúdo, referências, indicação de revisão e metadados. O gateway é responsável pela persistência e pelas transições; a resposta do modelo não é código e não autoriza escrita. Os bancos da aplicação e do índice têm responsabilidades diferentes e não são compartilhados por arquivo.

@figure|docs/assets/diagrams/arquitetura.png|Arquitetura da aplicação e limites entre serviços|Elaboração própria, a partir da implementação.

@table|Dicionário resumido de endpoints|Rota;Autorização;Finalidade|POST /api/session;Passe da demonstração;Emite JWT temporário|GET /api/health;Sem JWT;Indica saúde do gateway|POST /api/requests;JWT e Idempotency-Key;Registra e processa o atendimento|GET /api/requests e /api/requests/{id};JWT;Lista ou detalha interação e eventos|GET /api/catalog;JWT;Consulta procedimentos disponíveis|POST /answer e GET /catalog no FastAPI;X-Internal-Token;Responde com fonte ou devolve catálogo|GET /health no FastAPI;Sem token, em loopback;Informa estado do provedor e do índice

Na prática, criar um atendimento retornou 201; repetir a mesma chave com o mesmo corpo devolve o registro anterior (200), enquanto mudar o corpo com a mesma chave gera 409. O status HTTP descreve a requisição; não se confunde com o estado de negócio. Swagger (/swagger) e o documento /openapi/v1.json tornam o contrato do gateway inspecionável durante a execução local. O JSON usado entre serviços delimita os campos aceitos e impede que conteúdo textual seja interpretado como transição por si só.

A geração ONNX usa quantização de quatro bits e, no ensaio, seis threads e limite de 160 novos tokens. Quantização reduz o volume de pesos; limitar tokens controla custo de CPU, mas uma resposta pode omitir fatos mesmo sem alcançar o limite. Qwen2.5 é uma família de modelos, não um serviço de nuvem (Yang et al., 2024). A ferramenta exposta à camada de geração é uma consulta somente leitura de estado do equipamento da requisição: os argumentos são validados e o fluxo de gravação permanece no .NET. A métrica de uso de ferramenta é específica dessa implementação, não evidência de chamadas de função nativas em um provedor comercial.

## 3 PIPELINE DE DADOS E RECUPERAÇÃO

O lote JSON é descoberto por caminho informado na CLI e validado antes de atualizar o catálogo. Identificador, versão e procedência ligam o documento à sua revisão; conteúdo divergente na mesma versão ou regressão de versão não deve substituir o vigente. A importação transacional mantém a consistência entre registro e índice; a reimportação idêntica é idempotente. A trilha de ingestão registra lote, resultado e SHA-256, permitindo verificar de onde veio uma versão. As descrições são dados sintéticos e não foram extraídas da Vértice real.

FTS5 é um mecanismo de busca textual do SQLite, não um índice de embeddings. A solução normaliza termos, consulta o índice e combina ranking BM25, compatibilidade com o ativo e cobertura da pergunta para decidir se há evidência aplicável; limiar 0,50 no ensaio. Com contexto, o modelo formula a resposta e cita o procedimento. Sem evidência suficiente, o serviço se abstém e pede revisão. Na avaliação de integração, um sufixo artificial no texto da pergunta reduziu a cobertura do procedimento correto de 1,0 para 0,3194. Retirou-se o sufixo do roteiro de teste, pois a chave UUID já isola o atendimento; a busca não foi alterada. O episódio também evidencia sensibilidade a termos irrelevantes.

@table|Evidência de ingestão incremental|Etapa;Observação|Lote catalogo-2026.12.0;Dez procedimentos incluídos; consulta de portal antifurto abstém|Lote catalogo-2026.12.1;PROC-011 é inserido e PROC-001 é atualizado|Consulta posterior pelo mesmo texto e ativo AFT-001;PROC-011 v1.0 é recuperado com cobertura 1,0|Lote regressivo;A importação é rejeitada e a versão vigente é preservada

A captura do atendimento do caixa usa o lote inicial e por isso mostra PROC-001 v1.0. O ensaio de qualidade carregou os dois lotes e, para o mesmo procedimento, usou v1.1. É uma diferença de contexto documentada, não uma contradição entre figura e resultados.

@link|Transcrição da atualização e da rejeição|ai/eval/results/ingest-demo.txt

## 4 AUTOMAÇÃO E MODELO DE DADOS

O POST autenticado é o gatilho do fluxo. O gateway reserva o atendimento e grava o estado inicial; depois chama a API de IA e registra a resposta e a trilha. Se a orientação for aplicável e não exigir intervenção, o estado é Respondido. Uma falha persistente ou a ausência de evidência suficiente encaminha o caso para manutenção ou revisão conforme a regra operacional. O fluxo cria registro interno demonstrativo, não envia avisos externos. Uma referência existente pode ser reutilizada quando aplicável. O identificador preservado no replay distingue reenvio de solicitação nova; o fingerprint do corpo evita que uma mesma chave represente duas intenções.

@figure|docs/assets/diagrams/sequencia.png|Sequência da integração e do workflow|Elaboração própria, a partir da implementação.

@figure|docs/assets/diagrams/der.png|Modelo de dados do atendimento e do catálogo|Elaboração própria, a partir da implementação.

Falhas transitórias do provedor recebem retentativa limitada. A configuração padrão permite até três tentativas, intervalo inicial de 300 ms com crescimento exponencial e timeout de 100 s por chamada ao upstream. Os testes de gateway exercitam retentativas, falhas persistentes e recuperação em condições controladas. Não se confunde falha injetada com indisponibilidade natural da nuvem. A trilha informa o desenrolar do fluxo e a fila indica se o operador precisa agir; uma resposta incompleta com status 201 não se torna correta por ter sido gravada.

## 5 DEMONSTRAÇÃO NO NAVEGADOR

O teste apresentado na Figura mostra a consulta sobre reinício do leitor CX-003, recebida pelo gateway em condição normal. O painel registrou HTTP 201, estado Respondido, uma referência a PROC-001 v1.0 e nenhum registro de manutenção para essa pergunta. A resposta sustentada pela fonte informa o limite de dois reinícios por turno. O provedor visível é Qwen2.5 0,5B ONNX local (`22942cb`). A diferença entre recebimento e resposta da IA foi de cerca de 11 s na trilha. Não se deve tratar a duração desse atendimento isolado como mediana ou SLA.

@figure|docs/assets/screenshots/01-politica-onnx.png|Consulta real ao modelo local: resposta, fonte e eventos|Captura do teste do autor, 9 dez. 2026; identificadores operacionais ocultados.

A interface organiza entrada, fila e detalhes em painéis; os rótulos distinguem estado, provedor e fonte sem depender apenas de cor. O teste móvel foi em viewport de navegador. A checagem por teclado confirmou o atalho para saltar ao conteúdo na carga inicial, não substitui teste com leitor de tela nem certificação de acessibilidade.

## 6 VALIDAÇÃO E ANÁLISE CRÍTICA

A verificação de engenharia separou contratos de serviço, funcionamento do navegador e capacidade do gerador. O navegador com os três serviços ativos executou nove cenários em desktop e móvel, incluindo sessão, entrada inválida, resposta com fonte, manutenção, revisão, idempotência, catálogo e teclado. A geração foi substituída por um gerador determinístico nessa suíte para controlar o resultado. A Figura da consulta do aluno e o ensaio separado, em contraste, usaram ONNX real.

@table|Resultados das suítes locais|Camada;Resultado;Escopo|Python/FastAPI;65 aprovações e 2 testes de inferência não executados nessa rodada;Regras, contratos e ingestão|ASP.NET Core;80 aprovações;Gateway, persistência e falhas controladas|Angular;36 aprovações e build de produção;Interface e serviços cliente|Edge/Playwright;18 aprovações em 47,6 s;Integração ponta a ponta com gerador de teste

No ensaio de qualidade, o conjunto sintético tinha 23 perguntas predefinidas: 11 de desenvolvimento e 12 reservadas para comparação. Em 16 respostas com conteúdo aplicável, avaliou-se se os fatos mínimos apareciam e se a citação era a esperada; a avaliação identifica abstenção, revisão, ferramenta e números não sustentados separadamente. Critérios lexicais são reproduzíveis, mas podem penalizar paráfrases e não equivalem a julgamento humano sobre a resposta inteira. As medições ocorreram em Windows 11, Python 3.13.14 e ONNX Runtime 1.32.0 em CPU; não estimam desempenho produtivo.

@table|Resultados do Qwen2.5 0,5B local em 23 casos|Indicador;Resultado;Interpretação|HTTP 200;23/23;Contrato respondeu, sem garantia de qualidade|Abstenção conforme expectativa;23/23;Resultado limitado à amostra|Fonte esperada em casos aplicáveis;16/16;Recuperação não garante fidelidade|Todas as informações esperadas;9/16;Critério mínimo por resposta|Todas as informações no recorte reservado;4/9;Subset de respostas aplicáveis|Fatos mínimos individuais;22/30;Uma resposta trouxe número não sustentado|Decisão de revisão;21/23;Dois casos divergiram da expectativa|Latência de casos respondidos;Mediana 43,13 s e máximo 87,72 s;Gerador local e amostra delimitada

No caso H05, a fonte PROC-001 v1.1 estava correta, mas o texto “1 a 2 reinícios” introduziu um limite inferior que o documento não estabelece. O resultado não deve ser interpretado como regra operacional. No H11, sobre atolamento recorrente, a resposta não passou integralmente pelos critérios; além da divergência na decisão de revisão, a checagem lexical não reconheceu a equipe esperada. O enunciado da pergunta e as saídas estão disponíveis para reavaliação humana. Não se inclui comparação do modelo 1,5B por falta de uma execução completa e não se extrapola o resultado para equipamentos que não estavam na base.

@link|Perguntas, casos e critérios esperados|ai/eval/questions.json
@link|Resultados item a item da avaliação real|ai/eval/results/onnx-qwen2.5-0.5b.json
@link|Registro sanitizado de execução no navegador|docs/evidencias/playwright.txt
@link|Rodada focal: 13 testes de falhas controladas e idempotência|docs/evidencias/gateway-falhas-idempotencia.txt

@figure|docs/assets/charts/ensaio-onnx-qwen2.5-0.5b.png|Comparação entre estados observados e fidelidade das respostas|Elaboração própria a partir das saídas da avaliação local.

## 7 MONITORAMENTO, SEGURANÇA E EVOLUÇÃO

O diagnóstico separa evento operacional, log técnico e conteúdo persistido: perguntas e respostas são necessários para o histórico da prática; logs têm dados de correlação, provedor, razões e latência sem replicar o texto bruto de cada interação. Os indicadores recomendados são taxa de sucesso HTTP, proporção de encaminhamentos, retentativas por causa, idade de atendimentos pendentes, p50/p95, fonte correta e fidelidade. Métricas de disponibilidade exigem uma janela de observação e denominador; as execuções deste relatório não são monitoramento contínuo.

O JWT é mantido em memória na interface; o token interno separa a autenticação de usuário da comunicação com a IA. Os segredos são configurados por ambiente, e os bancos locais, tokens e pesos ficam fora do Git. A demonstração usa dados sintéticos e loopback. Sem auditoria, teste em produção ou política de retenção aprovada, não se deve introduzir dados pessoais nem depender do protótipo para decisões de manutenção reais.

O limite de espera da UI é de 45 s e o serviço de IA pode demorar além disso; a mediana de 43,13 s e o maior valor de 87,72 s no ensaio deixam claro que não basta ampliar o timeout. Uma evolução seria devolver 202 com identificador, enfileirar o trabalho e consultar o status separadamente, mantendo a garantia de deduplicação. Para dados críticos, vale retornar números e regras por trechos estruturados validados, encaminhar divergências e criar perguntas inéditas revisadas por pessoas. Para busca, testar sinônimos controlados, filtros por ativo e ajuste de priorização com uma amostra independente.

O fluxo local desempenha funções análogas às de API Gateway/Lambda para adaptação HTTP, Step Functions para orquestração e serviços de catálogo para governança de dados, mas não executa esses serviços. Em uma migração, comparar modelos controlando prompt, limites, casos e permissões; registrar latência e falhas e estimar custo a partir de tokens e chamadas, sem confundir estimativa com cobrança. Amazon Bedrock e Gemini não foram comprovados na prática; o adaptador Gemini não muda o provedor da evidência ONNX. Não houve hospedagem pública da aplicação.

## 8 REPRODUÇÃO E RASTREABILIDADE

No Windows, são necessários Git, Python 3.13, Node 24 com npm e .NET SDK 10. Não foi necessário Docker nem administrador. Instale dependências locais, obtenha pesos verificados, ingira os dois lotes e inicie FastAPI, gateway e Angular. O hash e a revisão dos pesos constam em ai/models.lock.json; o operador define segredos temporários por ambiente, nunca no repositório. Abra http://127.0.0.1:4200 no mesmo computador e consulte a política do caixa, registre falha persistente ou envie pergunta fora do catálogo. A operação oferece instruções de reprodução de testes, build e demonstração. GitHub hospeda código e evidências; a presente entrega é o PDF para o AVA.

@link|Repositório público — código, plano e README|.
@link|Revisão fixa do código e evidências|@
@link|Guia de instalação e comandos sem administrador|docs/OPERACAO.md
@link|Registro de validação e escopo de cada evidência|docs/evidencias/VALIDACAO.md
@link|Plano e requisitos de aceitação|PLANO.md
@link|Design system e desenho da interface|docs/DESIGN_SYSTEM.md

@table|Correspondência com os critérios do enunciado|Critério;Onde verificar|Integração aplicação/modelo;Seções 2, 5 e 6: HTTP, provedor ONNX e consulta real|Automação do fluxo;Seções 4 e 6: estados, trilha, manutenção, revisão e idempotência|Pipeline estruturado e utilizado;Seção 3: ingestão, índice e consulta antes/depois|Organização, documentação e monitoramento;Seções 7 e 8: logs, medidas, plano e operação|Apresentação clara e resultados;Seções 5 e 6: tela, suítes, avaliação e análise de erros

## 9 CONSIDERAÇÕES FINAIS

O trabalho demonstrou que uma consulta pode atravessar a interface, o gateway e uma API local de IA, retornar uma orientação com fonte versionada e ser registrada com eventos. O workflow também foi exercitado em caminhos distintos, inclusive revisão, falha e repetição. O catálogo incremental passou da abstenção à recuperação correta para a consulta de portal antifurto com a inclusão de um procedimento específico. A evidência sustenta a viabilidade técnica do protótipo acadêmico, não uma promessa de ganho de produtividade ou confiabilidade em operação real.

Para qualquer piloto, as prioridades são resposta fiel para números e regras críticas, limites de espera coerentes com o processamento, dados inéditos revisados por humanos e validação explícita do ambiente-alvo. A integração em nuvem é uma etapa diferente da configuração de um adaptador. Foi utilizada assistência de IA na implementação, na documentação e na revisão; os resultados são atribuídos às evidências identificadas, não a afirmações não verificadas do gerador.

## REFERÊNCIAS

DESAFIO 07: integração de sistemas e automação com IA. [S. l.: s. n.], [2026]. 4 p. Enunciado disponibilizado ao estudante.

YANG, An et al. Qwen2.5 technical report. [S. l.]: arXiv, 2024. Disponível em: https://arxiv.org/abs/2412.15115. Acesso em: 9 dez. 2026.
