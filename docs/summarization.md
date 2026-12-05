# Sumarização

Uma notícia tem no máximo um `ArticleSummary` e no máximo um texto extraído.

O texto extraído guarda o corpo acessível, `extracted_at`, o status da extração (`pending`, `extracted`, `unavailable`) e o erro. O corpo é o texto da página, sem `script`, `style`, `nav`, `header`, `footer` e `form`. Página vazia, bloqueada ou só com o título vira `unavailable`.

Na mesma leitura da página se confirma `published_at`, pela regra em [articles.md](articles.md), e o `<link rel="canonical">`, quando existir.

## Resumo corrente

| Campo                         | Regra                                                          |
| ----------------------------- | -------------------------------------------------------------- |
| `summary`                     | Último resumo válido, ou vazio antes do primeiro sucesso. |
| `status`                      | `pending`, `processing`, `completed`, `unavailable`, `failed`. |
| `model_name`, `model_version` | Identificam o modelo do resumo válido, quando houver. |
| `attempt_count`               | Reservas abertas para inferência no ciclo atual, incluindo as que expiraram. |
| `last_error`                  | Última falha, se houver.                                       |
| `started_at`                  | Horário real de início da última reserva. |
| `reservation_id`              | Identifica a tentativa ativa. Só ela pode gravar o resultado enquanto estiver no prazo. |

Estados:

- `pending`: há trabalho a fazer. É o estado inicial de toda notícia nova.
- `processing`: API ou worker reservou a linha no banco. A reserva expira após 15 minutos. Outra execução pode assumir a matéria se houver orçamento de tentativas.
- `completed`: há resumo aceito.
- `unavailable`: não há texto acessível. Não chama o modelo. Não entra em retry automático.
- `failed`: o modelo foi chamado e a tentativa não produziu um resumo aceitável, e as tentativas acabaram.

Cada ciclo tem até três reservas de inferência. Sem um resumo válido, falha de rede, timeout ou resposta rejeitada volta a `pending` enquanto houver tentativas. Na terceira falha, ou após a expiração da última reserva, o estado fica `failed`.

O POST manual abre um novo ciclo a partir de um estado final quando há texto elegível. Se a matéria já tinha um resumo válido, ele continua disponível durante a tentativa e, se ela falhar, volta a `completed` com `last_error`. Uma nova revisão desse resumo depende de outro POST manual.

Os dois limites são configuração. O padrão é 15 minutos e 3 chamadas.

## Entrada do modelo

A instrução e o schema ficam em `summarization/prompt.py`. A leitura do campo `summary` fica em `summarization/reply.py`. O comando só decide quando chamar e em que estado gravar.

O modelo só recebe o texto extraído da página. Trecho da SerpApi, título sozinho e URL não são entrada. O trecho permanece no JSON da coleta, descrito em [collection.md](collection.md). Corpo com menos de 200 caracteres não chama o modelo: o resumo fica `unavailable`.

A Groq devolve JSON no modo estrito, com um campo `summary`. O resumo deve permitir entender a matéria sem abrir a fonte. A referência é de 100 a 180 palavras em dois ou três parágrafos curtos. Uma nota breve pode ter menos palavras. Quando constarem no texto, preserve envolvidos, datas, locais, cifras, impactos e próximos passos. Em notas de serviço, inclua também público afetado, prazos, requisitos e orientações. Campo vazio ou resposta inválida falha a tentativa com `The model did not return a summary.` Quando a Groq pede uma espera por limite de taxa, o comando pode repetir a chamada dentro da mesma reserva enquanto houver prazo. A frase "try again in Ns" é lida em `llm/groq.py`.

O resumo tem de preservar nome, data, número e atribuição que estejam no texto. Exemplo do que se espera: se a matéria diz que o Detran informou que uma medida entra em vigor em janeiro, o resumo mantém o órgão e o mês. Isso é critério da prova do modelo, não uma checagem automática desta versão.

## Modelo candidato

A chamada HTTP fica na classe `LLM`: ela lê a chave, envia as mensagens, o modelo e, quando a sumarização pede, o `response_format`. `Groq` herda e informa o endereço, `GROQ_API_KEY` e `openai/gpt-oss-120b`. `complete(messages, provider, response_format)` usa essa classe quando o provedor é `groq` e devolve o texto cru. Falha de rede, timeout, chave ausente ou resposta vazia sobe como erro de transporte. O pacote não decide se o texto serve de resumo. `summarization` monta a mensagem, passa `groq` e lê o campo `summary`. Uma análise futura chama o mesmo pacote. O Django não carrega modelo.

Candidato da prova de qualidade: `openai/gpt-oss-120b`. É o modelo de texto de produção que a chave atual lista, com janela de 131.072 tokens. A prova usa de 20 a 30 matérias reais, com portal oficial e veículo regional, e olha fidelidade dos fatos, português e tempo por matéria.

Enquanto essa prova não passar, o nome do modelo não é premissa do catálogo nem da API. Passou, os campos `model_name` e `model_version` registram o que gerou cada resumo. Trocar o modelo não muda o endpoint. Ver [api.md](api.md).
