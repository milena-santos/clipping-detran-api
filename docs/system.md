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

Há três momentos, e só dois são gravados:

| Momento       | Significado                                    | Onde fica                                                            |
| ------------- | ---------------------------------------------- | -------------------------------------------------------------------- |
| Acontecimento | O fato no mundo                                | Não é um campo. O sistema não tenta descobrir quando o fato ocorreu. |
| Publicação    | Quando o veículo publicou a matéria            | `published_at`. Vazio quando a fonte não informa uma data confiável. |
| Descoberta    | Quando esta coleta viu a URL pela primeira vez | `first_discovered_at`. Sempre preenchido, no instante da gravação.   |

O relatório de um dia civil é o conjunto de matérias cuja descoberta cai naquele dia, no fuso `America/Sao_Paulo`. Uma matéria publicada na segunda e encontrada na quarta entra no relatório de quarta. `published_at` continua na resposta para mostrar a data do texto.

Uma reexecução não move `first_discovered_at`. Uma recuperação feita hoje de uma janela antiga carimba a descoberta com o horário de hoje, porque foi hoje que o sistema viu a URL.

## Ordem para chegar neste sistema

As partes, as tarefas e o que trava a seguinte estão em [roadmap.md](roadmap.md). Celery continua fora desta versão. Login, quando entrar, é token na API: nenhuma rota de recurso aberta, sem `/admin/`.

## Decisões fechadas

- O relatório diário usa a data da descoberta, não a data do acontecimento e não a data de publicação.
- A busca cobre 7 dias e a deduplicação segura a repetição.
- A coleta grava os resultados válidos. Cada assunto tem seu filtro de menção e acesso a todos os resultados encontrados pelos termos do grupo.
- A coleta é a busca web, em qualquer domínio. Não há consulta separada por site nem pela aba Notícias.
- O resumo é assíncrono em relação à API e só nasce do texto da página.
- Django, Django REST Framework e PostgreSQL são a base. Celery não faz parte desta versão.
- O candidato de modelo é `openai/gpt-oss-120b`, chamado pela Groq através do pacote `llm`. A API não depende dele.
