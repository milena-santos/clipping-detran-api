# Roadmap

Uma parte por vez. A seguinte começa quando o critério da anterior passou. A prova do modelo anda em paralelo depois da parte 3 e só trava a parte 5.

Cada app guarda as próprias migrations, ao lado dos models. `search_results` não entra antes de `articles`, porque o vínculo aponta para a notícia.

Regra automática de relevância e boletim não são partes deste roadmap. A parte 6 cobre disparo manual e horário agendado. A parte 7 fecha o login. A parte 8 coloca Celery: coleta e resumo assíncronos **com progresso** das duas etapas. Frontend continua fora (consome a API). O desenho das tabelas está em [tables.md](tables.md).

## Parte 1 — Projeto e consultas

`manage.py`, `config` e o app `collection`. Só `search_queries` e `search_runs`. Regras em [collection.md](collection.md).

- [x] Criar o projeto, o PostgreSQL e o fuso: horários em UTC, dia civil em `America/Sao_Paulo`.
- [x] Modelar `SearchQuery` e `SearchRun`, com a migration em `collection/migrations/`.
- [x] Gravar as três consultas ativas: `Detran-MG`, `Detran MG` e `Detran de Minas Gerais`.
- [x] Servir `GET /api/v1/search-queries/` e `PATCH /api/v1/search-queries/{id}/` para ligar e desligar `active`. Sem login. O teste é no Postman.

Termina quando o Postman lista as três consultas e desliga uma delas. Ainda não existe app `articles`, tabela `search_results` nem chamada à SerpApi.

## Parte 2 — Notícias e a listagem

App `articles` e `GET /api/v1/articles/`. A tabela de resumo ainda não existe: a resposta traz `summary: null` e `summary_status: "pending"`. Specs em [articles.md](articles.md) e [api.md](api.md).

- [x] Modelar `Article`, com a migration em `articles/migrations/`.
- [x] Servir a listagem com `first_discovered_on`, `clipping_on`, `summary_status` e paginação.

Termina quando o filtro por descoberta usa o dia de São Paulo e a matéria sem `search_result_date` fica de fora só de `clipping_on`.

## Parte 3 — Vínculo e coleta

A busca passa a gravar de verdade. `search_results` nasce numa migration nova de `collection`, dependente de `articles`.

- [x] Criar `SearchResult`. O par execução + notícia é único.
- [x] Implementar o adaptador da SerpApi e o comando `collect_articles`.
- [x] Normalizar a URL canônica. A segunda execução não cria outra notícia e não move `first_discovered_at`.
- [x] Gravar parâmetros, JSON e o vínculo de cada resultado, inclusive o que não for sobre o Detran-MG.
- [x] Comparar, numa semana real, o que o comando gravou com uma lista feita na mão: o que entrou, o que faltou e quais veículos do interior apareceram.

Termina quando o comando rodado duas vezes preserva a primeira descoberta, e a comparação diz se os três termos bastam.

## Parte 4 — Ler a página

Ainda sem modelo. A leitura preenche o texto, a data de publicação e o canonical da página. Regras em [articles.md](articles.md) e [summarization.md](summarization.md).

- [x] Criar `article_texts`, no máximo um por notícia.
- [x] Guardar o corpo acessível, ou marcar a extração como `unavailable` quando a página vier vazia, bloqueada ou só com título.

O corpo é o texto da página, sem `script`, `style`, `nav`, `header`, `footer` e `form`. Não há escolha por `<article>` ou `<main>`, e `og:description` não completa página vazia.

- [x] Registrar a data indicada pelo provedor em `search_result_date` quando disponível.
- [x] Quando a página publicar `<link rel="canonical">` do mesmo registrável, fundir na notícia já existente e manter a descoberta original.

Termina quando uma notícia nova sai da leitura com texto ou `unavailable`, e a data indicada na busca é preservada no resultado.

## Prova do modelo

Pode começar assim que a parte 3 tiver URLs reais. Não cria módulo Django. Critério em [summarization.md](summarization.md).

- [x] Extrair o texto de 20 a 30 páginas reais, com portal oficial e veículo regional.
- [x] Chamar `openai/gpt-oss-120b` na Groq, uma página por vez.
- [x] Revisar fidelidade de nome, data, número e atribuição, além de português, tempo por página e memória.

Termina quando dá para decidir se esse modelo é o padrão da parte 5 ou se outro entra no lugar. A API não muda nos dois casos.

## Parte 5 — Resumir

Depende da parte 4 e da prova do modelo. O comando preenche o resumo que a API da parte 2 já expõe.

- [x] Criar `article_summaries`, um por notícia, nascendo em `pending`.
- [x] Implementar `summarize_pending`: reserva `pending` e `processing` com mais de 15 minutos, e não chama o modelo de novo para `completed` nem `unavailable`.
- [x] Enviar só o texto extraído. Resposta estruturada com `summary`; campo vazio ou objeto inválido falha a tentativa.
- [x] Expor `POST /api/v1/articles/{id}/summary/` para resumir só uma notícia.
- [x] Contar até 3 chamadas. Na terceira falha, o estado fica `failed`.

Termina quando uma notícia `pending` chega a `completed`, `unavailable` ou `failed`, e uma segunda execução do comando não chama o modelo outra vez para quem já concluiu.

## Parte 6 — Rodar todo dia

Depende das partes 3 e 5. Operação em [operations.md](operations.md).

- [x] Expor rota para realizar a coleta agora: dispara `collect_articles` e, em seguida, `summarize_pending`. A pessoa clica; não espera o horário do dia.
- [x] Guardar o horário do job no fuso de Minas Gerais e expor rota para ver e mudar esse horário (agendar coleta).
- [x] Fora do processo web, no horário gravado, rodar a mesma sequência: `collect_articles` e depois `summarize_pending`.

Termina quando a pessoa consegue disparar a coleta na hora pela API, definir o horário agendado, um dia sem intervenção grava a busca, as páginas novas e os resumos, e o relatório desse dia é `first_discovered_on` igual àquele dia civil.

## Parte 7 — Login

Depende da parte 6. Não há tela de login nesta parte: o contrato é HTTP, testado no Postman. Frontend continua fora.

**Nenhuma rota de recurso fica aberta** no fim da parte. A única exceção HTTP é `POST /api/v1/auth/login/`. **Não** existe `register` em fase nenhuma: conta não se cadastra pela API. **Não** entra `django.contrib.admin` nem `/admin/`. Conta nasce com `createsuperuser` no servidor; quem opera recebe usuário e senha por fora. Autenticou = operador; nesta versão não há papéis. Sessão de cookie fica para o frontend, depois.

Caminhos e corpos das rotas que já existem **não mudam**. Comandos (`collect_articles`, `summarize_pending`, `run_scheduled_collection`) continuam fora do HTTP.

| Rota | Login |
| ---- | ----- |
| `POST /api/v1/auth/login/` | Não. Emite o token. |
| `POST /api/v1/auth/logout/` | Sim. |
| Demais rotas `/api/v1/…` | Sim. `Authorization: Token …` |

Ordem das fases (uma depois da outra; as rotas só fecham na 7.3):

### 7.1 — Conta sem cadastro público

- [x] Tirar o app e qualquer rota de admin do projeto.
- [x] Conta só com `createsuperuser`. Sem comando extra, sem `POST` de registro, sem seed de senha no git.

Termina quando dá para criar um operador no shell e **não** há caminho HTTP para outra pessoa se cadastrar.

### 7.2 — Token e login

- [x] Token de API no banco (DRF Token ou equivalente).
- [x] `POST /api/v1/auth/login/` (usuário + senha → token) e `POST /api/v1/auth/logout/` (invalida o token corrente).
- [x] Nesta fase as rotas de recurso **ainda podem** responder sem token: o objetivo é validar login/logout no Postman antes de fechar tudo.

Termina quando o Postman faz login, recebe o token, faz logout e o token antigo deixa de valer.

### 7.3 — Fechar a API

- [x] Exigir autenticação em **todas** as rotas de recurso (incluindo `GET /api/v1/articles/`). Só `login/` fica sem token.
- [x] Testes: 401 sem token; 200 com token nas rotas que já existiam.

Termina quando sem token nada de recurso responde, e com token o contrato antigo continua igual.

### 7.4 — Operação

- [x] Variável de token no ambiente Postman; requests de recurso com o header. Atualizar [operations.md](operations.md) e [api.md](api.md): como criar operador, como logar, que não há registro.

Termina quando outra pessoa do time, só com Postman e uma conta criada no servidor, consegue logar e usar a API.

### 7.5 — Conta e troca de senha

Para a tela Conta do front (`/conta`). Sem registro público; só o operador autenticado altera a própria conta.

- [x] `GET` / `PATCH /api/v1/auth/me/`: username leitura; e-mail cadastrado editável. Documentado em [api.md](api.md).
- [x] `POST /api/v1/auth/me/password/`: senha atual + senha nova. Recusa atual errada; não invalida o token corrente.
- [x] Testes de senha e operations/api atualizados.

Termina quando o Postman lê o perfil, altera o e-mail se existir, e troca a senha com atual + nova.

## Parte 8 — Coleta e resumo assíncronos (Celery)

Depende da parte 7. O `POST /api/v1/collections/` síncrono trava a UI e não mostra andamento. A pessoa precisa ver **progresso da coleta e do resumo**, para não achar que travou.

Celery + Redis (broker). Worker e Beat rodam fora do processo web. Beat assume o horário agendado (tick a cada minuto); `run_scheduled_collection` permanece como disparo manual do mesmo critério. O contrato de progresso é o mesmo do disparo manual.

### Contrato

- `POST /api/v1/collections/` responde **na hora** (202) com um id de execução da rodada. Corpo curto: a operação leva tempo; acompanhar o progresso.
- Rota de progresso (poll) devolve a fase corrente e eventos já ocorridos. Sem token → 401, como o resto.
- Progresso cobre **as duas etapas**, não só a busca:
  - **Coleta** — por consulta ativa (ex.: “Detran-MG: buscando…”, “Detran-MG: N resultados”, falha da SerpApi).
  - **Resumo** — por notícia tratada nesta rodada (ex.: “lendo …”, “resumindo …”, `completed` / `unavailable` / `failed`).
- Estado final da rodada: `running` → `succeeded` ou `failed`. Eventos ficam legíveis o bastante para a UI listar “o que está acontecendo agora”.
- A sequência de negócio não muda: coleta e depois resumo das pendentes. Idempotência da coleta e do `summarize_pending` permanece.

### Tarefas

- [x] Subir Redis, Celery worker (e config Django). Documentar como rodar web + worker em [operations.md](operations.md).
- [x] Modelar a rodada e os eventos de progresso (coleta **e** resumo) no banco; a task grava conforme avança.
- [x] `POST /api/v1/collections/` só enfileira e devolve 202 + id. Tirar a espera SerpApi/Groq da request.
- [x] Expor rota de progresso da rodada (fase, eventos de coleta, eventos de resumo, status final).
- [x] Instrumentar a task: emitir progresso em cada consulta e em cada notícia resumida nesta rodada.
- [x] Postman: login → POST collections → poll até `succeeded`/`failed`, com eventos das duas fases. Atualizar [api.md](api.md).
- [x] Celery Beat no lugar do cron: tick a cada minuto enfileira a rodada se algum horário de `run_times` estiver devido (mesmo job/progresso).
- [x] CORS para o front em outra origem (`CORS_ALLOWED_ORIGINS`). Auth permanece Token no header.

Termina quando o Postman dispara a coleta, recebe 202 na hora, e no poll aparece progresso da busca **e** do resumo até o fim — sem a request HTTP ficar aberta o tempo todo. Beat cobre o horário agendado sem cron do SO.

## Parte 9 — Confiabilidade da coleta e relevância do clipping

Depende da parte 8. Cada etapa pode ser entregue e validada antes da seguinte. Os termos cadastrados continuam direcionando a busca. A regra de relevância atua sobre o título e o corpo extraído, com todos os resultados preservados no histórico.

### 9.1 — Informar o resultado real da rodada

- [x] Consolidar o resultado das consultas. Todas executadas com sucesso, inclusive com zero resultados, dão `succeeded`. Falha em todas dá `failed`. Uma combinação de sucesso e falha dá `partial`. Quando não houver consulta ativa, retornar `no_active_queries`.
- [x] Definir e documentar os estados no contrato de acompanhamento e atualizar o fluxo do Postman. Manter os resultados da busca distinguíveis do andamento dos resumos, inclusive quando o worker tratar pendências anteriores.
- [x] Mostrar por rodada quantos itens o provedor devolveu, quantas matérias distintas foram vinculadas e quantas foram descobertas pela primeira vez nessa rodada. Testar URL repetida entre consultas, item descartado e rodada sem novidade.
- [x] Validar o acompanhamento com falha total, falha parcial, busca válida sem resultados e rodada sem consultas ativas.

### 9.2 — Proteger a leitura de páginas antes de publicar

- [x] Restringir o leitor a URLs HTTP(S) com destinos públicos. Aplicar a política à URL inicial e a cada redirecionamento e conectar ao IP validado.
- [x] Validar com testes isolados que páginas públicas seguem funcionando e destinos fora da política viram uma falha de leitura para a matéria.
- [ ] Antes de publicar, configurar e validar a restrição de saída para redes internas no ambiente de hospedagem. Ver [operations.md](operations.md).

### 9.3 — Evitar rodadas duplicadas e recuperar falhas de fila

- [x] Garantir no banco uma rodada agendada por dia civil de São Paulo, mesmo quando Beat e comando disputarem o disparo.
- [x] Recuperar falhas de publicação no Redis pelo tick do Beat e fazer o worker executar um mesmo job uma vez, inclusive em caso de reentrega.
- [x] Reaproveitar a rodada manual pendente ou em andamento. Validar disparos simultâneos, indisponibilidade do Redis e reentrega com Postgres, Redis e Celery.

### 9.4 — Reservar cada tentativa de resumo

- [x] Fazer a API e o worker usarem a mesma reserva atômica por matéria. Gravar o início real de cada tentativa, permitir retomada após expiração e aceitar o resultado apenas da tentativa que detém a reserva.
- [x] Abrir um novo ciclo no reprocessamento manual de um resumo em estado final, quando houver texto elegível. Preservar o último resumo válido até que outro seja concluído.
- [x] Testar a concorrência entre API e worker, uma tentativa iniciada no fim de um lote longo, a retomada após expiração e a falha de reprocessamento de um resumo publicado.

### 9.5 — Preservar dados ao fundir matérias

- [x] Definir a precedência do texto e do resumo na fusão por URL canônica. Preservar a descoberta mais antiga, os vínculos da busca e o texto útil quando a outra versão estiver indisponível. Regras em [articles.md](articles.md).
- [x] Tratar os resumos relacionados antes de excluir a duplicata. Validar fusão com dados dos dois lados, gravações simultâneas, rollback e respostas de tentativas ainda em andamento.

### 9.6 — Filtrar pelo conteúdo da matéria e definir a marcação

- [x] Verificar título e corpo extraído com expressões que ligam Detran a Minas Gerais. Aceitar diferenças de caixa, espaços, hífen e barra. A presença isolada de `MG` em outro trecho não confirma a menção.
- [x] Conferir a regra em casos de referência reais. Foram usados trechos de uma matéria da SEF/MG com menção no corpo, uma matéria sobre São Paulo que cita Minas Gerais e um resultado da prova de extração que ficou sem corpo.
- [x] Expor a marcação automática em `mention_status` e filtrar antes da paginação. Sem filtro ou com `all`, a API retorna a lista completa.
- [x] Integrar **Com menção** como visão inicial e **Todos os resultados** como alternativa na Parte 4 do roadmap do front.

Termina quando a API informa se a busca funcionou e quantas matérias novas trouxe, disparos repetidos e falhas de fila têm comportamento verificável, resumos e fusões preservam os dados escolhidos e o operador consegue filtrar matérias do Detran-MG com acesso ao histórico completo.

### 9.7 — Agrupar consultas por assunto

O operador cria um **assunto**, como Detran-MG ou IPVA. Cada assunto reúne consultas com termos aprovados pelo operador. A IA sugere variações, e o operador pode editar ou remover sugestões antes de confirmar. Se o nome for ambíguo, a pessoa confirma o recorte, como Minas Gerais para Detran. Nesta primeira versão, a mesma lista aprovada alimenta a busca e a verificação de menção.

A consulta que encontrou a matéria determina o vínculo com o assunto. A classificação é por **matéria e assunto** e considera qualquer termo aprovado daquele grupo. Por exemplo, a busca por `Detran MG` pode encontrar uma matéria que diz `Detran mineiro`. Se a segunda forma também estiver aprovada no assunto, a matéria fica com menção. Uma mesma matéria pode entrar em dois grupos com classificações diferentes e manter um único registro no catálogo.

1. [x] **Modelo e migração.** Vincular os termos ao assunto, agrupar as consultas atuais de Detran-MG e colocar termos de outros assuntos em grupos próprios. Preservar IDs, execuções e vínculos existentes. Evitar termos duplicados dentro do grupo.
2. [x] **Sugestão e confirmação.** Sugerir variações pelo nome e pelo recorte. Validar a resposta estruturada e permitir confirmar só os termos desejados, inclusive um único termo manual. A sugestão não dispara buscas. Os erros da API são em inglês.
3. [x] **Coleta e classificação.** Executar termos ativos. Verificar título e corpo com os termos aprovados do assunto vinculado. Usar `matched`, `not_matched` ou `unverified` conforme a correspondência e o texto disponível.
4. [x] **Contrato da listagem.** Filtrar por assunto, data e menção antes da paginação. Com `all`, retornar todos os resultados do assunto selecionado. Ver [api.md](api.md).
5. [x] **Validação.** Testar dois assuntos distintos, a mesma matéria com classificações diferentes, variações aprovadas, corpo indisponível, falha da IA e desativação de termo com histórico preservado.
6. [x] **Busca imediata por assunto.** Iniciar rodadas com um ou mais assuntos e reaproveitar jobs ativos com a mesma seleção. Manter o agendamento geral. Gravar eventos reais do worker e expor a leitura incremental para o terminal.

### 9.8 — Ícones das fontes

- [x] Buscar o ícone declarado em `rel="icon"` no domínio da matéria. Se estiver ausente ou inválido, tentar `/favicon.ico`. Usar a proteção de destinos públicos da etapa 9.2, validar a imagem e guardar um PNG pequeno em cache no PostgreSQL, um por domínio.
- [x] Expor o ícone validado para a interface. Quando não estiver disponível, mostrar só o nome da fonte. A falha de ícone não interrompe coleta, resumo ou listagem.

## Parte 10 — Exportação em Excel e entrega agendada

Depende da Parte 9. A entrega oficial usa o PostgreSQL existente para configurações de agendamento, vínculos com os resultados e registro de envios. O Excel é gerado para o download ou para anexar ao e-mail. Histórico de arquivos para download posterior e armazenamento de objetos ficam para uma etapa futura.

### 10.1 — Baixar os resultados em Excel

- [ ] Gerar um `.xlsx` autenticado com todos os resultados dos filtros aplicados, independentemente da paginação. Reusar as regras da listagem para assunto, período e estado de menção.
- [ ] Incluir assunto, título, fonte, datas, estado da menção, estado do resumo, resumo completo e link original. Gravar conteúdo vindo da coleta como texto no Excel, inclusive quando começar com um caractere interpretado como fórmula.
- [ ] Validar que o Excel corresponde à listagem filtrada, inclua registros de páginas diferentes e abra com o resumo completo e as quebras de linha.

### 10.2 — Entregar o clipping agendado

- [ ] Associar o agendamento ao operador e persistir horário em `America/Sao_Paulo`, assuntos selecionados e **lista de destinatários** (vários e-mails). Flag global de entrega ativa/pausada. Destinatários ≠ e-mail cadastrado do User Django.
- [ ] Vincular à rodada agendada as matérias que ela descobriu, com os respectivos assuntos. Após a etapa de resumo, gerar o Excel da rodada e enviar um e-mail por destinatário com contagens por assunto e indicação de falhas parciais. Quando a busca tiver sucesso e não encontrar novidades, enviar um aviso claro. Se a entrega estiver pausada ou a lista vazia, não enviar.
- [ ] Guardar no PostgreSQL a entrega por rodada e destinatário, com status, tentativas e ID retornado pelo provedor. Separar a coleta do envio para que uma falha no e-mail não refaça a rodada. Manter o conteúdo estável entre tentativas e testar que a reentrega de uma tarefa não causa envio duplicado.

### 10.3 — Configurar o Resend

- [ ] Verificar o domínio de envio no Resend, publicar os registros DNS solicitados e definir o remetente do Farol.
- [ ] Configurar `RESEND_API_KEY` e `RESEND_FROM_EMAIL` no ambiente do backend e do worker. Documentar os nomes em `.env.example` e manter os valores reais fora do Git e do front.
- [ ] Enviar o `.xlsx` como anexo, validar os limites aplicáveis e usar uma chave de idempotência por entrega. Após um timeout de resultado incerto, respeitar a janela de idempotência do provedor e reconciliar o status antes de autorizar outro envio.
- [ ] Validar com uma caixa de teste autorizada o remetente, o anexo, o caso sem novidades e a falha de envio. Na interface, distinguir aceitação pelo provedor de entrega confirmada, caso o status de entrega seja exibido.

Referências do provedor: [Domínios](https://resend.com/docs/dashboard/domains/introduction), [Anexos](https://resend.com/docs/dashboard/emails/attachments) e [Idempotência](https://resend.com/docs/dashboard/emails/idempotency-keys).
