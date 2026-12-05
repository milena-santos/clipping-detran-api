# API

```http
POST /api/v1/auth/login/
```

```json
{
  "username": "op",
  "password": "secret"
}
```

Troca usuário e senha por um token. Sem `Authorization`. Login reutiliza o token existente do usuário (não invalida sessão aberta em outro cliente). Só o logout remove o token corrente.

Não existe `POST` de registro nem rota `/admin/`. O operador é criado só com `python manage.py createsuperuser` no servidor; o fluxo de uso no Postman está em [operations.md](operations.md).

```json
{
  "token": "0a1b2c3d4e5f678901234567890123456789abcd"
}
```

```http
POST /api/v1/auth/logout/
```

Invalida o token corrente. Exige `Authorization: Token …`. Resposta 204 sem corpo. Credenciais erradas no login respondem 401.

```http
GET /api/v1/auth/me/
PATCH /api/v1/auth/me/
```

Perfil do operador autenticado. `GET` devolve `username` (somente leitura) e `email` cadastrado. `PATCH` aceita `email` (string vazia limpa o campo); `username` no corpo é ignorado. Esse e-mail é da conta — não é a lista de destinatários da entrega do clipping.

```json
{
  "username": "op",
  "email": "op@detran.mg.gov.br"
}
```

```http
POST /api/v1/auth/me/password/
```

```json
{
  "current_password": "secret",
  "new_password": "another-secret-99"
}
```

Troca a senha do operador autenticado. Senha atual errada ou nova rejeitada pelos validadores do Django → 400. Sucesso → 204. O token corrente **continua válido**; logout continua explícito.

Todas as demais rotas de recurso exigem o mesmo header. Sem token a resposta é 401. Só `POST /api/v1/auth/login/` fica aberto.

```http
GET /api/v1/search-queries/
POST /api/v1/search-queries/
PATCH /api/v1/search-queries/{id}/
```

Lista as consultas com seus assuntos. `POST` recebe `subject`, `term` e, opcionalmente, `verify_mention`. A consulta é criada ativa, com SerpApi e janela de sete dias. Termos repetidos dentro do mesmo assunto retornam 400.

`PATCH` aceita `active` para controlar as próximas buscas e `verify_mention` para controlar se o termo confirma menção. É possível manter um termo amplo ativo para encontrar resultados e desmarcá-lo na verificação. A configuração preserva os vínculos do histórico.

| Rota | Contrato |
| --- | --- |
| `GET /api/v1/search-subjects/` | Lista assuntos, seus recortes e os termos associados em `queries`. |
| `POST /api/v1/search-subjects/suggestions/` | Recebe `name` e `context` opcional. Retorna `{"terms":[...]}`. Uma falha do provedor retorna 503. A sugestão não grava dados nem dispara busca. |
| `POST /api/v1/search-subjects/` | Recebe `name`, `context` opcional e `terms` confirmados. Cria o assunto e os termos ativos na mesma operação. É possível confirmar só um termo manual. |

```http
GET /api/v1/articles/?clipping_on=2026-12-03&page=1
```

A listagem lê o banco. Exige token. O resumo pode estar vazio. O corpo extraído da matéria não sai neste endpoint.

`source_icon` traz o PNG validado do cache do domínio como uma URL `data:image/png;base64,` ou `null` quando não há ícone disponível. A API lê o cache sem consultar o site externo durante a listagem.

Filtros, todos opcionais:

| Parâmetro             | Efeito                                                                            |
| --------------------- | --------------------------------------------------------------------------------- |
| `first_discovered_on` | Dia civil da primeira descoberta. Filtro do histórico de descoberta.                 |
| `summary_status`      | `pending`, `processing`, `completed`, `unavailable` ou `failed`.                  |
| `mention_status`      | `matched`, `not_matched` ou `unverified`. Omitir ou usar `all` para ver todos. |
| `subject_id`          | UUID do assunto. Restringe às matérias encontradas por seus termos e calcula a menção nesse assunto. |
| `page`                | Página, começando em 1.                                                           |

O filtro de descoberta interpreta o dia no fuso `America/Sao_Paulo`.

Use `clipping_on=AAAA-MM-DD` para filtrar pelo dia indicado pelo Google nos resultados de busca. O campo `search_result_date` informa essa data. Fora do filtro por dia, ele traz a data mais recente entre os resultados no escopo da consulta. Use `collection_job_id` para listar todas as matérias vinculadas a uma rodada, inclusive as sem data indicada. A API aceita `requested_date` no POST de coleta manual para consultar um dia específico em São Paulo. Datas futuras são rejeitadas. [Regra do clipping](system.md)

Ordenação padrão: `first_discovered_at` decrescente. Tamanho de página: 20. Teto: 100.

`mention_status` compara o título e o corpo extraído com as variantes do assunto habilitadas em `verify_mention`, inclusive se a busca pelo termo estiver desativada. As palavras da variante precisam estar juntas e na mesma ordem. A comparação ignora caixa e aceita espaços, barras e hífens entre palavras. `matched` indica menção explícita. `not_matched` indica que havia corpo e termos de verificação, sem correspondência. `unverified` indica ausência de corpo utilizável ou de termos elegíveis. Sem `subject_id`, a API considera os assuntos que encontraram a matéria.

`mention_evidence` contém o trecho literal encontrado e a localização (`title` ou `body`). A API prioriza o título e retorna `null` quando não há evidência.

```json
{
  "id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
  "title": "Detran-MG divulga novas orientações para motoristas",
  "source_name": "Veículo de exemplo",
  "url": "https://example.com/noticia",
  "search_result_date": "2026-12-02",
  "first_discovered_at": "2026-12-03T14:00:00Z",
  "summary": null,
  "summary_status": "pending",
  "mention_status": "matched",
  "mention_evidence": {"text": "Detran-MG", "location": "title"}
}
```

A descoberta sai em UTC, com o sufixo `Z`. `search_result_date` sai como dia civil ou `null` quando a busca não indica um dia.

```http
POST /api/v1/articles/7c9e6679-7425-40de-944b-e07fc1f90ae7/summary/
```

Esse POST resume só a notícia desse `id` e devolve o mesmo objeto da listagem. Quando assume uma tentativa, a rota aguarda a Groq. Se já houver uma reserva válida para a notícia, devolve HTTP 200 com `summary_status: "processing"` e o resumo anterior, quando houver.

O `GET /api/v1/articles/{id}/summary/` retorna o estado atual no mesmo formato e permite acompanhar um resumo em processamento. A consulta não inicia uma tentativa.

Um POST para um resumo `completed` ou `failed` abre um novo ciclo quando há texto elegível. O último resumo válido segue na resposta durante o reprocessamento e, em caso de falha, continua como `completed`. O campo `summary_error` informa a falha mais recente ou retorna `null`. Texto indisponível ou com menos de 200 caracteres não chama o modelo. Se ainda não houver resumo válido, a resposta traz `summary: null`. Id inexistente responde 404.

## Rodada assíncrona (Postman)

Com Redis, `runserver` e `celery -A config worker -l info -P solo` no ar, e o ambiente `[MARTE] Clipping Detran` com `username` / `password`:

1. `POST auth/login/` — grava `{{token}}`.
2. `POST collections/` — responde **202** na hora; o script grava `{{collectionJobId}}`.
3. `GET collections/{{collectionJobId}}/` — repetir (Send) até `phase` ser `done`. Em `events`, entram `stage: collect` (por consulta) e `stage: summarize` (leitura/resumo por URL).

Sem o worker ou com o Redis indisponível, o job fica em `pending`/`queued`. O Beat retenta a publicação de rodadas pendentes quando o broker volta.

```http
POST /api/v1/collections/
```

O corpo abaixo pede uma rodada para um assunto no dia 29 de novembro.

```json
{
  "subject_ids": ["609ee155-d6e5-48a0-a447-67883c9ee5d7"],
  "requested_date": "2026-11-29"
}
```

Sem `subject_ids`, usa todos os termos ativos. Sem `requested_date`, usa a janela configurada em cada consulta. A API responde **202** e devolve o dia solicitado. Uma rodada manual pendente ou em andamento é reaproveitada se os assuntos e o dia solicitado coincidirem. Datas futuras retornam **400** no campo `requested_date`.

```json
{
  "id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
  "status": "pending",
  "phase": "queued",
  "subject_ids": ["609ee155-d6e5-48a0-a447-67883c9ee5d7"],
  "requested_date": "2026-11-29",
  "message": "The operation takes a few minutes. Follow progress at GET /api/v1/collections/7c9e6679-7425-40de-944b-e07fc1f90ae7/."
}
```

```http
GET /api/v1/collections/7c9e6679-7425-40de-944b-e07fc1f90ae7/
```

Progresso da rodada. Exige token. `phase` é `queued`, `collecting`, `summarizing` ou `done`. `events` mistura coleta (`stage: collect`) e resumo (`stage: summarize`), em ordem.

Use `after_event=<id>` para buscar apenas eventos mais novos que o último já exibido. O front mostra preparação, janela consultada, validação e vínculo de URLs, leitura, inferência e encerramento conforme o worker registra cada passo.

Os eventos de leitura e resumo podem trazer `detail.title`, `index` e `total` do lote daquela etapa. Se o provedor solicitar uma pausa, `inference_wait` informa `detail.wait_seconds`. `summary_validate` indica que a resposta chegou e está sendo validada. O horário do último evento indica quando houve progresso registrado, pois o provedor não informa o andamento interno enquanto gera o resumo.

| Status final | Significado |
| --- | --- |
| `succeeded` | Todas as consultas tiveram sucesso. Uma busca válida sem resultados também conta como sucesso. |
| `partial` | Pelo menos uma consulta teve sucesso e pelo menos uma falhou. |
| `failed` | Todas as consultas falharam ou houve uma exceção que interrompeu a rodada. |
| `no_active_queries` | A rodada não tinha consultas ativas. |

`collection_result` fica disponível assim que a etapa de busca termina. É `null` enquanto essa etapa não terminou, se ela for interrompida por uma exceção ou em rodadas antigas. Seu `status` descreve só a busca. O worker também processa a fila de resumos pendentes de rodadas anteriores, e uma exceção nessa etapa pode deixar a rodada como `failed` com a busca já registrada.

| Campo em `collection_result` | Significado |
| --- | --- |
| `queries_succeeded`, `queries_failed` | Quantidade de consultas em cada estado. |
| `results_received` | Itens orgânicos recebidos, incluindo repetidos, inválidos e itens de páginas já recebidas de consultas que falharam. |
| `articles_linked` | Matérias distintas vinculadas aos resultados das consultas da rodada, antes da etapa de resumos. |
| `articles_new` | Matérias criadas e vinculadas durante a busca desta rodada. |

```json
{
  "id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
  "status": "running",
  "collection_result": null,
  "phase": "summarizing",
  "started_at": "2026-12-04T16:00:00Z",
  "finished_at": null,
  "error": "",
  "events": [
    {
      "id": 1,
      "created_at": "2026-12-04T16:00:01Z",
      "stage": "collect",
      "message": "Detran-MG: buscando…",
      "detail": {"query_id": "…", "term": "Detran-MG"}
    },
    {
      "id": 2,
      "created_at": "2026-12-04T16:00:10Z",
      "stage": "collect",
      "message": "Detran-MG: 10 resultados",
      "detail": {"result_count": 10, "status": "succeeded"}
    },
    {
      "id": 3,
      "created_at": "2026-12-04T16:00:12Z",
      "stage": "summarize",
      "message": "lendo https://example.com/noticia",
      "detail": {"article_id": "…", "url": "https://example.com/noticia"}
    },
    {
      "id": 4,
      "created_at": "2026-12-04T16:00:20Z",
      "stage": "summarize",
      "message": "https://example.com/noticia: completed",
      "detail": {"status": "completed"}
    }
  ]
}
```

```http
GET /api/v1/collection-schedule/
```

Lê até três horários diários no fuso `America/Sao_Paulo`. Exige token. Uma lista vazia indica que o agendamento está desativado.

```json
{
  "run_times": ["07:30", "12:00", "17:30"],
  "timezone": "America/Sao_Paulo"
}
```

```http
PATCH /api/v1/collection-schedule/
```

```json
{
  "run_times": ["07:30", "12:00", "17:30"]
}
```

Substitui a lista de horários. Envie `run_times` com até três valores distintos em formato `HH:MM` ou `[]` para desativar. A resposta retorna os horários em ordem crescente. O Celery Beat registra uma rodada por horário e até três por dia civil, mesmo se os horários forem editados durante o dia. Um horário já passado pode ficar devido na próxima verificação do mesmo dia.
