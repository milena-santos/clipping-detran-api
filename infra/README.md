# Infraestrutura do backend

O Dokploy executa um **Docker Compose Raw** separado para staging e produção. Veja o [guia de deploy](../docs/deployment.md) para configurar GHCR, domínios e variáveis.

| Arquivo | Papel |
| --- | --- |
| `compose.api.yml` | API, PostgreSQL, Redis, worker, Beat e backup. |
| `env/dokploy.env.reference` | Variáveis por ambiente no painel do Dokploy. |
| `env/*.github-environment.yaml` | Referências dos secrets e variáveis do GitHub Actions. |

## Backup PostgreSQL no R2

O serviço `backup` usa o cliente PostgreSQL 16 e o AWS CLI. Ele gera um arquivo `.dump` em formato customizado, verifica seu índice com `pg_restore --list` e só então envia ao R2. O primeiro backup roda ao iniciar e os demais seguem `BACKUP_INTERVAL_SECONDS` (24 h por padrão).

Configure `R2_BUCKET`, `R2_ENDPOINT` HTTPS (ou `R2_ACCOUNT_ID`) e o par `R2_ACCESS_KEY_ID` / `R2_SECRET_ACCESS_KEY` com permissão S3 de gravação no bucket. Use `R2_PREFIX=postgres/staging` em staging e `R2_PREFIX=postgres/production` em produção. Os objetos ficam privados. A Cloudflare aplica a retenção que estiver configurada no bucket. [Credenciais e CLI do R2](https://developers.cloudflare.com/r2/get-started/cli/)

Confira a linha `uploaded s3://…` no log, baixe o objeto de teste e restaure em um banco vazio separado com `pg_restore --exit-on-error --no-owner --no-acl --dbname=<isolated-db> <file.dump>`. O log de upload confirma a transferência. O teste de restauração confirma que o arquivo é recuperável.
