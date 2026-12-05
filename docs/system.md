# Sistema de clipping do Detran-MG

Especificação do primeiro sistema: coleta diária de notícias, histórico e resumos em português. Nomes técnicos ficam em inglês. Os resumos saem em português.

A implementação ainda não começou.

## Documentos

| Assunto                                       | Onde está                            |
| --------------------------------------------- | ------------------------------------ |
| Módulos, fluxo e o que fica fora desta versão | [architecture.md](architecture.md)   |
| Consultas e o que cada execução grava         | [collection.md](collection.md)       |
| Notícia, URL canônica e data de publicação    | [articles.md](articles.md)           |
| Extração, estados do resumo e modelo          | [summarization.md](summarization.md) |
| Listagem HTTP                                 | [api.md](api.md)                     |
| Comandos, API, fuso e agenda                  | [operations.md](operations.md)       |
| Partes e tarefas para chegar no sistema       | [roadmap.md](roadmap.md)             |
| Todas as tabelas e os vínculos                | [tables.md](tables.md)               |

## Objetivo

Um job diário entrega o que **apareceu** sobre o Detran-MG naquele dia. O acontecimento citado na matéria pode ser antigo. A publicação também pode ser de outro dia.

| Campo | Onde fica | Significado |
| --- | --- | --- |
| `requested_date` | Rodada manual | Dia que a pessoa escolheu pesquisar. |
| `started_at` | Rodada | Instante em que a coleta de fato começou. |
| `search_result_date` | Resultado | Dia que o provedor indica para a publicação ou atualização. É a data usada no clipping. |
| `first_discovered_at` | Matéria | Instante em que o Farol encontrou a matéria pela primeira vez. |

Por exemplo, uma busca feita em 5 de dezembro para 29 de novembro registra `requested_date` como 29 de novembro. Se o provedor indicar 29 de novembro e a matéria for inédita no Farol, `search_result_date` fica em 29 de novembro e `first_discovered_at` registra o horário de 5 de dezembro.

O clipping de um dia civil reúne matérias com a data indicada pelo Google nos resultados da busca. Essa data pode se referir à publicação ou à atualização. Matérias sem data indicada continuam nos resultados da rodada. `first_discovered_at` registra a primeira descoberta.

Uma reexecução não move `first_discovered_at`. Uma recuperação feita hoje de uma janela antiga carimba a descoberta com o horário de hoje, porque foi hoje que o sistema viu a URL.

### O que entra em cada dia

Considere uma busca iniciada em **5 de dezembro às 10h em São Paulo** para o dia **29 de novembro**. O pedido fica em `requested_date = 2026-11-29` e o início real em `started_at = 2026-12-05T13:00:00Z`.

| Resultado devolvido | Onde aparece |
| --- | --- |
| Data indicada de 29 de novembro | Clipping de 29 de novembro e resultados da rodada. |
| Outra data válida indicada | Clipping do dia indicado e resultados da rodada. |
| Sem data utilizável | Resultados da rodada, com `search_result_date = null`. |

Se a matéria for inédita, `first_discovered_at` registra o horário da coleta de 5 de dezembro. Se a URL já era conhecida, esse campo conserva o primeiro horário. Uma mesma matéria pode aparecer no clipping de mais de um dia quando resultados de buscas diferentes indicam datas diferentes.

## Ordem para chegar neste sistema

As partes, as tarefas e o que trava a seguinte estão em [roadmap.md](roadmap.md). Celery continua fora desta versão. Login, quando entrar, é token na API: nenhuma rota de recurso aberta, sem `/admin/`.

## Decisões fechadas

- O clipping usa a data indicada pelo Google. A descoberta fica disponível no histórico.
- A busca cobre 7 dias e a deduplicação segura a repetição.
- A coleta grava os resultados válidos. Cada assunto tem seu filtro de menção e acesso a todos os resultados encontrados pelos termos do grupo.
- A coleta é a busca web, em qualquer domínio. Não há consulta separada por site nem pela aba Notícias.
- O resumo é assíncrono em relação à API e só nasce do texto da página.
- Django, Django REST Framework e PostgreSQL são a base. Celery não faz parte desta versão.
- O candidato de modelo é `openai/gpt-oss-120b`, chamado pela Groq através do pacote `llm`. A API não depende dele.
