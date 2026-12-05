# Arquitetura

Um projeto Django. A API e os comandos compartilham o código e o PostgreSQL. O processo web só lê e grava pelo banco. Quem chama a SerpApi e o modelo é o worker Celery (disparo manual ou horário do Beat).

| Componente                  | Papel nesta versão                                                   |
| --------------------------- | -------------------------------------------------------------------- |
| Django                      | Regras, modelos, migrações e comandos.                               |
| Django REST Framework       | API `/api/v1/…` com Token.                                           |
| PostgreSQL                  | Consultas, execuções, notícias, texto extraído, resumo e jobs.      |
| SerpApi                     | Busca web aberta, qualquer domínio. Um módulo do pacote `providers`. |
| Groq                        | Chamada HTTP, uma matéria por vez. `Groq` informa endereço, chave e modelo. |
| Redis                       | Broker (e result backend) do Celery.                                                                         |
| Celery worker               | Executa a rodada (coleta + resumo) e grava progresso.                                                         |
| Celery Beat                 | A cada minuto verifica se algum horário de `run_times` está devido; se sim, enfileira a mesma rodada do `POST /collections/`. |
| CORS                        | Origens do front em `CORS_ALLOWED_ORIGINS` (SPA em outra porta).                                              |

Celery + Redis + Beat fecham a parte 8 do [roadmap.md](roadmap.md): `POST /collections/` responde 202; o worker emite progresso da **coleta** e do **resumo**; o horário agendado não depende de cron do SO.

## Módulos

| Módulo          | Responsabilidade                                                                                             |
| --------------- | ------------------------------------------------------------------------------------------------------------ |
| `providers`     | Um módulo por provedor de busca. Recebe o termo e os dias civis e traduz o item. Não tem tabela.             |
| `llm`           | A classe `LLM` faz a chamada. `Groq` herda e informa endereço, chave e modelo. Nesta versão só existe esse provedor. Não tem tabela. Não conhece resumo. |
| `collection`    | Consultas, janela, escolha do provedor, execuções e JSON recebido. Ver [collection.md](collection.md).       |
| `articles`      | URL canônica, deduplicação, catálogo e a API de listagem. Ver [articles.md](articles.md) e [api.md](api.md). |
| `summarization` | Extração do texto, estado e o resumo corrente. Chama `llm`. Ver [summarization.md](summarization.md).        |

Trocar o provedor de busca no futuro não muda `articles`. Trocar o modelo não muda o endpoint.

## Fluxo diário

```mermaid
sequenceDiagram
    participant Agenda
    participant Coleta
    participant SerpApi
    participant Banco
    participant Resumo
    participant llm
    participant Groq

    Agenda->>Coleta: Beat check_schedule / run_scheduled_collection
    Coleta->>Banco: lê os horários e as rodadas agendadas no dia
    Note over Coleta: se não devido, sai sem enfileirar
    Coleta->>Banco: registra uma rodada para o dia e horário, até três no dia
    Note over Coleta: tenta publicar após confirmar o registro
    Note over Agenda: retenta a publicação de rodadas pendentes
    Coleta->>Banco: worker assume a rodada pendente uma vez
    Coleta->>SerpApi: cada consulta ativa, janela de 7 dias
    SerpApi-->>Coleta: resultados
    Coleta->>Banco: execução, JSON e vínculos
    Coleta->>Banco: notícia nova ou só vínculo, se a URL já existia
    Note over Banco: notícia nova nasce com resumo pending
    Coleta->>Resumo: summarize_pending
    Resumo->>Banco: pending e processing vencido
    Resumo->>Resumo: extrai o texto da página
    Resumo->>llm: mensagens e modelo
    llm->>Groq: chat completion
    Groq-->>llm: texto
    llm-->>Resumo: texto
    Resumo->>Banco: resumo, ou unavailable, ou failed
```

A listagem só lê o banco. Ela responde durante a coleta, durante a inferência do dia e durante uma falha da SerpApi. `POST /api/v1/articles/{id}/summary/` resume essa notícia e espera a Groq.

O relatório de um dia usa `first_discovered_at`. A definição está em [system.md](system.md).

## O que esta versão faz

- Consulta a busca web do Google, via SerpApi, com os termos configurados, em qualquer domínio.
- Guarda cada execução, o JSON recebido e o vínculo com cada resultado, inclusive o que não for sobre o Detran-MG.
- Normaliza a URL, deduplica e grava a notícia na primeira vez em que ela aparece.
- Expõe a listagem paginada assim que a notícia está no banco. O resumo pode ainda estar vazio.
- Extrai o texto acessível da página e pede à Groq um resumo que reúna os fatos necessários para entender a matéria, pelo pacote `llm`.
- Permite repetir a coleta e a sumarização sem duplicar matéria nem resumo.

A operação desta versão é a API com token (conta via `createsuperuser`, sem `/admin/`), os comandos e o horário agendado. O teste manual é no Postman. Detalhe em [operations.md](operations.md).

## O que fica para depois

Estas peças não mudam o contrato da API nem as tabelas quando entrarem:

- Regra automática de relevância. Até existir evidência da amostra manual, ninguém é descartado na gravação.
- Catálogo completo e boletim por e-mail.
- Celery, progresso da coleta/resumo e Beat: parte 8 do [roadmap.md](roadmap.md).

O texto integral da matéria não sai na API. Republicar o texto do veículo está fora do sistema. O texto extraído existe para resumir e para auditar o resumo.
