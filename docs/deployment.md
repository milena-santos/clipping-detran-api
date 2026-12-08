# Deploy do backend

O backend mantém os dados e executa as buscas e os resumos. O navegador chega à API pelo domínio HTTPS do ambiente. Postgres e Redis ficam na rede privada do Compose.

| Serviço | Responsabilidade |
| --- | --- |
| `web` | Aplica as migrações na inicialização e serve a API via Gunicorn na porta interna 8000. |
| `worker` | Executa coletas, resumos e tarefas de atualização dos ícones. |
| `beat` | Verifica a agenda, recupera publicações pendentes e agenda a atualização dos ícones. Use uma instância por ambiente. |
| `postgres` | Guarda notícias, consultas, resumos, agenda e histórico de autenticação no volume `postgres_data`. |
| `redis` | Atende o broker e o backend de resultados do Celery. Usa o volume `redis_data`. |
| `backup` | Cria dumps do PostgreSQL e envia ao R2 quando o endpoint e as credenciais S3 estão configurados. |

O Compose só inicia a API quando Redis e Postgres estão prontos. Worker e Beat esperam a porta do Gunicorn abrir após as migrações. Preserve os volumes e faça backup do PostgreSQL antes de implantar migrações em produção.

O worker inicia com dois processos. Ajuste `CELERY_WORKER_CONCURRENCY` no Dokploy de acordo com a capacidade da VPS.

## Backup no Cloudflare R2

Configure as credenciais S3, o endpoint, o bucket e o prefixo por ambiente no Dokploy. O backup roda ao iniciar e depois a cada 24 h por padrão. Configure a expiração após 30 dias na Cloudflare para o prefixo `postgres/` e valide a restauração em um banco separado. Veja os [detalhes do backup](../infra/README.md#backup-postgresql-no-r2).

## Ambientes

| Ambiente | Branch e tag | Porta local do front | Porta local da API |
| --- | --- | --- | --- |
| Staging | `staging` | 3001 | 8000 |
| Produção | `main` | 3002 | 8001 |

Fluxo Git: push em feature dispara **PR automático para `staging`** (`auto-pr-staging.yml` + body em `pr-staging.template.yml`; CI em `pull_request.branches`) → merge dispara deploy stg e apaga a branch da feature (`cleanup-merged-branch.yml`, exceto `main`/`staging`) → **PR `staging` → `main`** → prod. Não use shell ad hoc para criar branch de ambiente; `staging`/`main` já existem no remoto.

As portas locais escutam em `127.0.0.1` da VPS por padrão. No Dokploy, aponte o domínio HTTPS da API para o serviço `web` na porta interna 8000. Use um projeto Compose e volumes distintos por ambiente. Os domínios nos arquivos de referência são exemplos. [Domínios no Dokploy](https://docs.dokploy.com/docs/core/docker-compose/domains)

## Onde configurar

| Local | Configuração |
| --- | --- |
| Dokploy | Use Docker Compose com `infra/compose.api.yml` na branch do ambiente. Cadastre as variáveis de [runtime](../infra/env/dokploy.env.reference). |
| GitHub Environment | Use `staging` ou `production`. Cadastre os secrets `DOKPLOY_URL`, `DOKPLOY_TOKEN` e `DOKPLOY_SERVICE_ID`. Use `DOKPLOY_SERVICE_KIND=compose` e o ID do Compose do ambiente. |
| GHCR | O CI publica a imagem de `ghcr.io/<owner>/<repo>` por branch e SHA. Configure o acesso de leitura no servidor se o pacote for privado. |

`SECRET_KEY`, `POSTGRES_PASSWORD`, `SERPAPI_API_KEY` e `GROQ_API_KEY` ficam no Dokploy. `ALLOWED_HOSTS` contém hosts da API, sem esquema ou porta. `CORS_ALLOWED_ORIGINS` contém as origens completas do front, com `https://` e porta quando aplicável. Separe múltiplos valores por vírgulas. O Compose fixa `DEBUG=false` e configura os endereços internos de Postgres e Redis.

## Publicação e verificação

Após o CI publicar a imagem de `staging`, ele abre ou reaproveita o PR de `staging` para `main`. O merge inicia o CI de produção. Quando ele publica a imagem de `main`, os workflows de Release e Deploy são disparados.

Para habilitar a abertura automática do PR, configure o secret `PROMOTION_PR_TOKEN` com um token restrito ao repositório, leitura de conteúdo e escrita de pull requests. O workflow também aceita `GITHUB_TOKEN` quando o repositório permite que o GitHub Actions crie PRs.

### Release versionada do Farol

O workflow **Product Release**, no repositório da API, publica uma única versão semântica para o back e o front. Ele espera um CI bem-sucedido para o commit atual da `main` de cada repositório. O CI de qualquer um dos dois pode disparar a conferência, e o workflow também roda a cada hora e pode ser reexecutado pelo GitHub Actions. Os deploys de staging e produção continuam acompanhando o CI de cada serviço.

A última release publicada nos dois repositórios é a base. O analisador do `semantic-release` lê os commits posteriores e usa a mudança de maior impacto.

| Mudança no histórico | Exemplo a partir de `v1.0.0` |
| --- | --- |
| `fix:` ou `perf:` | `v1.0.1` |
| `feat:` | `v1.1.0` |
| `BREAKING CHANGE:` | `v2.0.0` |

Em merges por squash, use um título de commit que reflita o tipo da mudança. Se o analisador não encontrar mudanças que geram release, o workflow termina sem criar tag. Uma alteração só no back pode publicar a mesma nova versão nos dois repositórios, usando o SHA já validado do front.

Antes de publicar, a API registra os dois SHAs em um rascunho da release. Se a publicação for interrompida, o workflow retoma o rascunho com a mesma versão e só conclui o que falta. A tag de um commit publicado permanece fixa.

Crie um GitHub App privado, desative o webhook e instale o app apenas em `clipping-detran-api` e `clipping-detran-next`. Nas permissões de repositório, conceda **Contents: Read and write** para tags e releases e **Actions: Read** para consultar o CI.

Na API, salve o Client ID como variável `RELEASE_APP_CLIENT_ID` e o arquivo PEM da chave privada como secret `RELEASE_APP_PRIVATE_KEY`. O workflow gera um token temporário a cada execução. Para a notificação imediata após o CI do front, cadastre a mesma variável e o mesmo secret no front. A tarefa horária cobre o caso em que só a API tem a configuração. Para testar sem esperar o agendamento, use **Run workflow** em **Product Release** no repositório da API após os dois CIs passarem.


O CI roda lint, auditoria de dependências e testes com cobertura mínima de 90%. Após um push aprovado, publica a imagem e o workflow Deploy solicita a atualização ao Dokploy. A branch `main` precisa conter os workflows de deploy para receber o evento `workflow_run`.

Confira no Dokploy a conclusão do deploy, o estado dos seis serviços (`redis`, `postgres`, `web`, `worker`, `beat`, `backup`) e os logs de migração. A resposta da chamada de deploy confirma o disparo. Para validar a API pública, confira que `GET /api/v1/articles/` responde 401 sem token, que o front consegue entrar pela origem cadastrada e que uma busca de teste no staging sai da fila. Para checar o worker, execute `celery -A config inspect ping` no serviço `worker`. Os comandos de desenvolvimento local estão em [operations.md](operations.md).


### Migração das datas do clipping

Publique a API e o worker na mesma versão antes da interface que consome os novos campos. Confira no log do serviço `web` a aplicação de `articles.0003` e de `collection.0011` a `collection.0013`.

A migração `articles.0003` remove a data extraída da página. A `collection.0011` aproveita as datas utilizáveis nos resultados históricos. As duas migrações seguintes renomeiam os campos até o contrato final `requested_date` e `search_result_date`, preservando os valores existentes.

Em staging, valide uma busca retroativa, o filtro do dia e o acesso aos resultados completos da rodada.

### Primeira publicação

Promova primeiro a branch de trabalho para `staging`. A imagem privada da API só fica disponível quando o job `build` da CI publica a tag no GHCR. Cadastre no servidor do Dokploy credenciais GHCR com acesso de leitura ao pacote privado. No Compose **Raw**, cole a versão de `infra/compose.api.yml` da branch alvo. Quando esse arquivo mudar, atualize também o conteúdo Raw no painel. O workflow Deploy solicita o redeploy do conteúdo configurado.

Configure o domínio HTTPS no serviço `web`, porta interna **8000**, e ajuste `ALLOWED_HOSTS` e `CORS_ALLOWED_ORIGINS` com os domínios reais do ambiente. Crie a primeira conta no terminal do serviço `web` com `python manage.py createsuperuser` se o banco estiver vazio. Confirme o login pelo front antes de promover para `main`.

Publique a API antes da interface que exibe a evidência de menção. Confira a aplicação da migração `collection.0010_searchquery_verify_mention` no log de `web` e valide uma matéria com menção e outra sem menção em staging.
