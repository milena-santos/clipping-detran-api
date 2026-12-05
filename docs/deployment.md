# Deploy do backend

O backend mantém os dados e executa as buscas e os resumos. O navegador chega à API pelo domínio HTTPS do ambiente. Postgres e Redis ficam na rede privada do Compose.

| Serviço | Responsabilidade |
| --- | --- |
| `web` | Aplica as migrações na inicialização e serve a API via Gunicorn na porta interna 8000. |
| `worker` | Executa coletas, resumos e tarefas de atualização dos ícones. |
| `beat` | Verifica a agenda, recupera publicações pendentes e agenda a atualização dos ícones. Use uma instância por ambiente. |
| `postgres` | Guarda notícias, consultas, resumos, agenda e histórico de autenticação no volume `postgres_data`. |
| `redis` | Atende o broker e o backend de resultados do Celery. Usa o volume `redis_data`. |
| `backup` | `pg_dump` diário → Cloudflare R2 (`clipping-detran-backups`). Sem o par S3 só loga skip. |

O Compose só inicia a API quando Redis e Postgres estão prontos. Worker e Beat esperam a porta do Gunicorn abrir após as migrações. Preserve os volumes e faça backup do PostgreSQL antes de implantar migrações em produção.

O worker inicia com dois processos. Ajuste `CELERY_WORKER_CONCURRENCY` no Dokploy de acordo com a capacidade da VPS.

## Backup (Cloudflare R2)

Dumps automáticos ficam no bucket R2 `clipping-detran-backups`, prefixo `postgres/`, retenção de 30 dias (lifecycle na Cloudflare). Detalhe operacional e envs: [infra/README.md](../infra/README.md#backup-postgresql--cloudflare-r2).

No Dokploy, além de `SECRET_KEY` / Postgres / SerpAPI / Groq, cadastre `R2_ACCESS_KEY_ID` e `R2_SECRET_ACCESS_KEY` (token S3 do R2, não o API Token Bearer). `R2_ACCOUNT_ID`, `R2_BUCKET` e `R2_ENDPOINT` já têm valores de referência em `infra/env/dokploy.env.reference`.

Validação: log `uploaded s3://…` no serviço `backup` e objeto visível no dashboard R2.

## Ambientes

| Ambiente | Branch e tag | Porta local do front | Porta local da API |
| --- | --- | --- | --- |
| Staging | `staging` | 3001 | 8000 |
| Produção | `main` | 3002 | 8001 |

Fluxo Git: feature → **PR para `staging`** (CI em `pull_request.branches`) → merge dispara deploy stg → **PR `staging` → `main`** → prod. Não use shell ad hoc para criar branch de ambiente; `staging`/`main` já existem no remoto e o Actions só reage a essas bases.

As portas locais escutam em `127.0.0.1` da VPS por padrão. No Dokploy, aponte o domínio HTTPS da API para o serviço `web` na porta interna 8000. Use um projeto Compose e volumes distintos por ambiente. Os domínios nos arquivos de referência são exemplos. [Domínios no Dokploy](https://docs.dokploy.com/docs/core/docker-compose/domains)

## Onde configurar

| Local | Configuração |
| --- | --- |
| Dokploy | Use Docker Compose com `infra/compose.api.yml` na branch do ambiente. Cadastre as variáveis de [runtime](../infra/env/dokploy.env.reference). |
| GitHub Environment | Use `staging` ou `production`. Cadastre os secrets `DOKPLOY_URL`, `DOKPLOY_TOKEN` e `DOKPLOY_SERVICE_ID`. Use `DOKPLOY_SERVICE_KIND=compose` e o ID do Compose do ambiente. |
| GHCR | O CI publica a imagem de `ghcr.io/<owner>/<repo>` por branch e SHA. Configure o acesso de leitura no servidor se o pacote for privado. |

`SECRET_KEY`, `POSTGRES_PASSWORD`, `SERPAPI_API_KEY` e `GROQ_API_KEY` ficam no Dokploy. `ALLOWED_HOSTS` contém hosts da API, sem esquema ou porta. `CORS_ALLOWED_ORIGINS` contém as origens completas do front, com `https://` e porta quando aplicável. Separe múltiplos valores por vírgulas. O Compose fixa `DEBUG=false` e configura os endereços internos de Postgres e Redis.

## Publicação e verificação

O CI roda lint, auditoria de dependências e testes com cobertura mínima de 90%. Após um push aprovado, publica a imagem e o workflow Deploy solicita a atualização ao Dokploy. O workflow Release cria uma release no GitHub. A branch `main` precisa conter os workflows de deploy para receber o evento `workflow_run`.

Confira no Dokploy a conclusão do deploy, o estado dos seis serviços (`redis`, `postgres`, `web`, `worker`, `beat`, `backup`) e os logs de migração. A resposta da chamada de deploy confirma o disparo. Para validar a API pública, confira que `GET /api/v1/articles/` responde 401 sem token, que o front consegue entrar pela origem cadastrada e que uma busca de teste no staging sai da fila. Para checar o worker, execute `celery -A config inspect ping` no serviço `worker`. Os comandos de desenvolvimento local estão em [operations.md](operations.md).
