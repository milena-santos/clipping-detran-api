# Coleta

## Regras

1. O job roda todo dia.
2. O clipping usa `search_result_date`, o dia indicado no resultado da busca. `first_discovered_at` registra a primeira vez que o Farol encontrou a URL. Ver [system.md](system.md).
3. Entra qualquer página pública que a busca devolva sobre o Detran-MG, em qualquer domínio, inclusive `detran.mg.gov.br` quando a busca a devolver. Matéria, nota, blog e página institucional seguem a mesma gravação. Não há consulta separada por site nem pela aba Notícias.
4. A busca com janela padrão olha 7 dias para trás porque o filtro de data do Google é a data que ele associa à página, não o momento em que ela ficou visível. Uma página publicada na segunda e só indexada na quarta está visível para quem pesquisa na quarta, e some de um filtro de 24 horas.
5. A URL canônica só cria notícia na primeira vez. Execução seguinte grava o vínculo e não move `first_discovered_at`. Ver [articles.md](articles.md).
6. Todos os resultados válidos são gravados. O filtro de menção ao Detran-MG atua na listagem, depois da coleta.

## Consultas

Cada consulta é uma linha da API, não um termo escrito no código. Ligar e desligar é `PATCH` em `active`. Não há login.

| Campo           | Uso                                                  |
| --------------- | ---------------------------------------------------- |
| `term`          | Texto enviado ao provedor.                           |
| `provider`      | Nesta versão, `serpapi`, na busca web.               |
| `lookback_days` | Dias civis anteriores incluídos na busca. Padrão: 7. |
| `active`        | Consulta inativa não roda.                           |

Consultas iniciais, todas ativas, na busca web:

| Termo                    | Para que serve                   |
| ------------------------ | -------------------------------- |
| `Detran-MG`              | Qualquer site.                   |
| `Detran MG`              | Qualquer site, grafia solta.     |
| `Detran de Minas Gerais` | Qualquer site, nome por extenso. |

## Janela

A janela usa o calendário de `America/Sao_Paulo`.

- Com `requested_date`, a rodada envia somente o dia solicitado ao provedor. A API rejeita datas futuras.
- Sem `requested_date`, a busca vai do início de `hoje - lookback_days` até o momento da execução. O padrão é 7 dias de retrospectiva. Essa janela também vale para a coleta agendada.

O backend interpreta o campo `date` da SerpApi. Uma data relativa como “há 2 horas” usa o início da busca como referência. Uma data ausente, inválida, futura ou vaga como “há 2 meses” deixa `search_result_date` vazio. O JSON bruto fica no vínculo com o resultado.

## Provedor

Os parâmetros efetivamente enviados ficam gravados na execução. Este documento não fixa o nome do parâmetro da SerpApi. O pacote `providers` tem um módulo por provedor. Nesta versão, `serpapi`. Ele recebe o termo e os dias civis já calculados, envia `gl=br` e `hl=pt-br`, e devolve cada item com título, veículo, link e o JSON cru. A janela em `America/Sao_Paulo` e a escolha pelo campo `provider` ficam em `collection`. O pacote não tem tabela. O registro da execução é a fonte do que foi pedido.

Nada do que a SerpApi devolve é descartado por parecer de outro estado, institucional ou duplicado na lista. Duplicata de URL vira um vínculo com a notícia já existente, não um descarte silencioso.

## Execução

`SearchRun` registra uma execução de uma consulta:

- consulta, `started_at`, `finished_at`
- `window_start`, `window_end`
- `status`: `running`, `succeeded`, `failed`
- parâmetros enviados e o JSON completo da resposta
- quantidade de resultados e o erro, quando houver

`SearchResult` liga uma execução a uma notícia:

- o par `search_run` + `article` é único
- posição na resposta
- o item cru daquela posição, inclusive o trecho exibido pelo buscador

O trecho do buscador permanece dentro desse JSON. Ele não é entrada do resumo. A regra de entrada está em [summarization.md](summarization.md).
