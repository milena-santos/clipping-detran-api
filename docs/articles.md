# Notícias

`Article` é o catálogo.

| Campo                 | Regra                                                                     |
| --------------------- | ------------------------------------------------------------------------- |
| `title`               | Título visto na primeira descoberta. Vazio não grava notícia.             |
| `source_name`         | Nome do veículo ou do órgão, como veio na busca. Vazio não grava notícia. |
| `url`                 | URL original recebida.                                                    |
| `canonical_url`       | Única. É a chave de deduplicação.                                         |
| `published_at`        | Data de publicação em UTC, ou vazio.                                      |
| `first_discovered_at` | Preenchido uma vez, no insert, em UTC.                                    |

A primeira descoberta não é recalculada quando outro run encontra a mesma URL, nem quando o título da fonte muda. Atualizar título e veículo de uma notícia já gravada fica fora desta versão: o histórico estável vale mais do que acompanhar edição posterior.

A coleta grava o que a busca devolveu. A API calcula a marcação de menção ao Detran-MG na leitura.

O significado de publicação e descoberta está em [system.md](system.md).

## URL canônica

A chave única só é segura com a mesma normalização em toda gravação.

1. Usar a URL final quando o adaptador já tiver resolvido redirecionamento do buscador. O destino do veículo prevalece sobre a URL do Google Notícias.
2. Forçar o host a minúsculas e remover o fragmento. URL sem host, ou sem `http`/`https`, não vira notícia.
3. Remover a porta padrão (`:80`, `:443`).
4. Remover parâmetros de rastreio: `utm_*`, `gclid`, `fbclid`, `mc_eid`, `gclsrc`, `dclid`, `msclkid`.
5. Remover barra final, exceto quando o caminho é só `/`.
6. Depois da extração, se a página publicar `<link rel="canonical">` com o mesmo registrável, esse é o endereço canônico. Se ele já existir no catálogo, a notícia nova é fundida nessa linha e a descoberta original permanece.

O registrável vem da Public Suffix List, via pacote `tldextract`. A lista acompanha a versão do pacote; não há arquivo `.dat` no repositório. Assim `detran.mg.gov.br` e `agenciaminas.mg.gov.br` continuam sites diferentes.

Não se remove `www` por conta própria. Não se trata `/amp` como a mesma matéria antes de ler o canonical da página.

Quando duas matérias são fundidas, o registro que já tem a URL canônica mantém seu ID, título, fonte e URL de origem. A descoberta fica com o horário mais antigo dos dois registros. Os vínculos com as buscas são preservados. Quando ambos vieram da mesma busca, fica um vínculo com a melhor posição e o item bruto dessa posição. Em caso de empate, fica o vínculo canônico.

- **Texto.** Um corpo longo o suficiente para gerar resumo tem prioridade sobre um corpo extraído mais curto. Ambos têm prioridade sobre uma leitura pendente ou indisponível. Entre esses dois últimos estados, a leitura pendente pode ser tentada novamente e tem prioridade.
- **Data de publicação.** Vale a data confirmada do registro canônico. Se estiver vazia, usa-se a da duplicata, inclusive a que ela já tinha quando a leitura da fusão não informa uma data.
- **Resumo.** Um resumo válido tem prioridade, junto com seus metadados. Em seguida vêm a reserva ativa e os resumos ainda elegíveis para tentativa. Uma tentativa que foi preservada pode concluir no registro canônico. A resposta de uma tentativa descartada não altera o registro sobrevivente.

Em empate de prioridade para texto ou resumo, fica o conteúdo do registro canônico. A fusão grava essas decisões na mesma transação.

## Data de publicação

A data usada é o `datePublished` do JSON-LD no nó `@type` `Article`, `NewsArticle` ou `BlogPosting`. Vale o primeiro nó desses. A data precisa ter fuso. `article:published_time`, `<time>`, `dateModified` e a data da SerpApi não entram.

Se esse campo não existir ou não for uma data com fuso, `published_at` fica vazio. O sistema não copia `first_discovered_at` para a publicação.

A confirmação da data acontece na extração da página, junto com o texto usado no resumo. Ver [summarization.md](summarization.md).

## Menção por assunto

A API verifica o título e o corpo extraído com os termos do assunto selecionado que participam da verificação. Um termo amplo pode continuar ativo só para busca. Por padrão, um prefixo incompleto do nome do assunto não confirma menção. Se o nome tiver uma palavra e houver recorte, o nome sozinho também fica só na busca. A matéria entra no assunto pelo vínculo com uma busca do grupo. Uma matéria compartilhada pode ter menção em um assunto e ficar sem menção em outro. A classificação reflete o texto e a configuração dos termos no momento da consulta.

Quando há correspondência, `mention_evidence` traz o trecho literal e a localização (`title` ou `body`). O título tem prioridade. As palavras da variante precisam aparecer juntas e na mesma ordem, admitindo espaços, barras e hífens entre elas. Pontuação de fim de frase interrompe a correspondência.

O filtro atua só na listagem. A coleta, o histórico completo e o processamento dos resumos continuam incluindo todas as matérias. Os estados e o parâmetro de filtro estão em [api.md](api.md).
