# Tabelas

Desenho completo do banco desta versão. As regras de cada campo continuam no documento do assunto. Horários em UTC.

```mermaid
erDiagram
    search_subjects ||--o{ search_queries : subject
    search_queries ||--o{ search_runs : query
    search_runs ||--o{ search_results : run
    articles ||--o{ search_results : article
    articles ||--o| article_texts : text
    articles ||--o| article_summaries : summary
    collection_schedules {
        json run_times
    }
    collection_jobs ||--o{ collection_job_events : job
```

A criação acompanha o [roadmap.md](roadmap.md). A primeira parte cria só `search_queries` e `search_runs`. `search_results` só existe depois de `articles`. `article_texts` e `article_summaries` entram com a leitura da página e o resumo. `collection_schedules` guarda até três horários diários. `collection_jobs` e `collection_job_events` guardam a rodada assíncrona e o progresso da coleta e do resumo.

## `authentication_events`

Histórico de logins e logouts bem-sucedidos. A troca ou a revogação do token mantém os eventos anteriores.

| Campo | Regra |
| --- | --- |
| `user_id` | Conta que fez a ação. Fica vazio se a conta for excluída. |
| `username` | Nome de usuário no momento do evento. |
| `action` | `login` ou `logout`. |
| `occurred_at` | Data e hora do evento em UTC. |

A tabela guarda os eventos a partir da migração. Senhas, tokens e tentativas rejeitadas ficam fora do histórico.

## `search_subjects`

Assunto selecionável no clipping. Tem UUID, nome único sem distinção de caixa e recorte opcional. Cada consulta tem um assunto. O histórico mantém a matéria deduplicada e o vínculo com as buscas de cada grupo.

## `search_queries`

Consulta configurada. Uma linha por termo. Ver [collection.md](collection.md).

| Campo           | Regra                      |
| --------------- | -------------------------- |
| `id`            | UUID. Chave primária.      |
| `term`          | Texto enviado ao provedor. |
| `provider`      | Nesta versão, `serpapi`.   |
| `lookback_days` | Dias da janela. Padrão: 7. |
| `active`        | Consulta inativa não roda. |

## `search_runs`

Uma execução de uma consulta.

| Campo                | Regra                                     |
| -------------------- | ----------------------------------------- |
| `id`                 | Chave primária.                           |
| `query_id`           | Consulta executada.                       |
| `started_at`         | Início da execução.                       |
| `finished_at`        | Fim. Vazio enquanto `status` é `running`. |
| `window_start`       | Início da janela pedida.                  |
| `window_end`         | Fim da janela pedida.                     |
| `status`             | `running`, `succeeded` ou `failed`.       |
| `request_parameters` | Parâmetros enviados ao provedor.          |
| `raw_response`       | JSON completo da resposta.                |
| `result_count`       | Quantidade de resultados.                 |
| `error`              | Erro da execução, quando houver.          |

## `articles`

Catálogo. Uma linha por URL canônica. Ver [articles.md](articles.md).

| Campo                 | Regra                                            |
| --------------------- | ------------------------------------------------ |
| `id`                  | UUID. Chave primária.                            |
| `title`               | Título visto na primeira descoberta. Não vazio.  |
| `source_name`         | Veículo ou órgão, como veio na busca. Não vazio. |
| `url`                 | URL original recebida.                           |
| `canonical_url`       | Única. Chave de deduplicação.                    |
| `first_discovered_at` | Preenchido uma vez, no insert. Índice.           |

## `search_results`

Vínculo entre uma execução e uma notícia. O par `search_run_id` + `article_id` é único.

| Campo           | Regra                                                                      |
| --------------- | -------------------------------------------------------------------------- |
| `id`            | Chave primária.                                                            |
| `search_run_id` | Execução.                                                                  |
| `article_id`    | Notícia.                                                                   |
| `position`      | Posição na resposta do provedor.                                           |
| `search_result_date` | Dia indicado na busca, ou vazio. Índice. |
| `raw_item`      | Item cru, inclusive o trecho do buscador. Esse trecho não entra no resumo. |

## `article_texts`

Texto acessível da página. No máximo um por notícia. Ver [summarization.md](summarization.md).

| Campo          | Regra                                    |
| -------------- | ---------------------------------------- |
| `id`           | Chave primária.                          |
| `article_id`   | Único.                                   |
| `body`         | Corpo extraído, ou vazio.                |
| `extracted_at` | Quando a leitura terminou.               |
| `status`       | `pending`, `extracted` ou `unavailable`. |
| `error`        | Falha da leitura, quando houver.         |

## `article_summaries`

Resumo corrente. No máximo um por notícia.

| Campo           | Regra                                                                             |
| --------------- | --------------------------------------------------------------------------------- |
| `id`            | Chave primária.                                                                   |
| `article_id`    | Único.                                                                            |
| `summary`       | Resumo informativo em português, ou vazio antes do primeiro sucesso.             |
| `status`        | `pending`, `processing`, `completed`, `unavailable` ou `failed`. Nasce `pending`. |
| `model_name`    | Modelo que gerou o resumo aceito, ou vazio.                                       |
| `model_version` | Versão desse modelo, ou vazio.                                                    |
| `attempt_count` | Reservas de inferência abertas no ciclo atual. |
| `last_error`    | Última falha, quando houver.                                                      |
| `started_at`    | Início real da última reserva. |
| `reservation_id` | UUID da reserva de inferência ativa, quando houver. |

## `collection_schedules`

Horário agendado da coleta diária. Uma linha efetiva; a API carrega ou cria essa linha. Ver [operations.md](operations.md).

| Campo         | Regra                                                                                                      |
| ------------- | ---------------------------------------------------------------------------------------------------------- |
| `id`          | Chave primária.                                                                                            |
| `run_times` | Lista ordenada de até três horários distintos em `HH:MM` no fuso `America/Sao_Paulo`. Vazia quando desativado. |

## `collection_jobs`

Uma rodada completa (coleta e depois resumo). Criada no disparo manual ou no horário agendado. Ver parte 8 do [roadmap.md](roadmap.md).

| Campo            | Regra                                                                                          |
| ---------------- | ---------------------------------------------------------------------------------------------- |
| `id`             | UUID. Chave primária. Exposto na API de progresso.                                             |
| `status`         | `pending`, `running`, `succeeded`, `partial`, `failed` ou `no_active_queries`. |
| `phase`          | `queued`, `collecting`, `summarizing` ou `done`.                                               |
| `requested_date` | Dia civil solicitado para a rodada manual. Vazio com a janela padrão. |
| `started_at`     | Início efetivo no worker. Vazio enquanto só enfileirada.                                       |
| `finished_at`    | Fim da rodada. Vazio enquanto corre.                                                           |
| `error`          | Falha que encerrou a rodada, quando `failed`.                                                  |
| `celery_task_id` | ID da publicação mais recente no Celery, quando houver. |
| `scheduled_for` | Dia civil da rodada agendada. Vazio em rodadas manuais. |
| `scheduled_time` | Horário agendado em `HH:MM`. O par dia e horário é único. Vazio em rodadas manuais e em rodadas feitas antes da agenda de múltiplos horários. |
| `next_dispatch_at` | Próximo instante em que o job pendente pode ser publicado. |
| `subject_ids` | IDs ordenados da seleção da rodada manual. Lista vazia indica todos os assuntos. |
| `collection_result` | Resultado e contagens da busca, registrados antes da fase de resumo. |

## `collection_job_events`

Eventos de progresso da rodada. A UI lista em ordem de `created_at`.

| Campo        | Regra                                                                                          |
| ------------ | ---------------------------------------------------------------------------------------------- |
| `id`         | Chave primária.                                                                                |
| `job_id`     | Rodada.                                                                                        |
| `created_at` | Quando o worker registrou o evento (UTC).                                                      |
| `stage`      | `collect` ou `summarize`.                                                                      |
| `message`    | Texto legível (ex.: “Detran-MG: buscando…”, “resumindo https://…”).                            |
| `detail`     | JSON opcional (`query_id`, `article_id`, `result_count`, status do resumo, etc.).              |
