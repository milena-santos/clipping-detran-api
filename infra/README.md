# Infra — API (`clipping-detran-api`)

Stack sobe **só via compose** no Dokploy (`api-stg` / `api-prod`): Postgres + Redis + web + worker + beat + backup R2. Um deploy sobe tudo; stg e prod são composes separados (volumes/DBs isolados).

| Path | Papel |
|------|--------|
| `compose.api.yml` | Stack completa (serviço `backup` com script inline) |
| `env/dokploy.env.reference` | Envs de runtime no painel Dokploy |
| `env/*.github-environment.yaml` | Secrets/vars do Actions (`DOKPLOY_*`) |

## Branches e PR

- Feature → **PR para `staging`** (CI em `.github/workflows/ci.yml`, `pull_request.branches: [staging, main]`)
- Merge em `staging` → deploy stg
- **PR `staging` → `main`** → deploy prod

Push direto em `feat/*` não publica imagem nem chama Dokploy. Default do repo: `main`.

Front (`web-stg` / `web-prod`) continua como Application Docker no mesmo projeto Dokploy.

## Backup PostgreSQL → Cloudflare R2

O serviço `backup` no compose faz `pg_dump` → gzip → upload S3-compatível no R2, a cada `BACKUP_INTERVAL_SECONDS` (default 24h). A lógica fica **inline** no `compose.api.yml` porque o Dokploy usa compose **raw** (não há checkout do repo para montar `./scripts`).

### Cloudflare (já provisionado)

| Item | Valor |
|------|--------|
| Account ID | `42f288fb0f56d6be95ba37993c80559e` |
| Bucket | `clipping-detran-backups` (região ENAM) |
| Prefixo dos dumps | `postgres/` |
| Lifecycle | apaga objetos em `postgres/` após **30 dias** |
| Endpoint S3 | `https://42f288fb0f56d6be95ba37993c80559e.r2.cloudflarestorage.com` |

Token S3: Dashboard → R2 → Manage R2 API Tokens → Object Read & Write no bucket acima. O painel mostra **Access Key ID** + **Secret Access Key** (não confundir com API Token genérico `cfat_` / Bearer da Cloudflare).

### Dokploy (`api-stg` e `api-prod`)

Variáveis (ver `env/dokploy.env.reference`):

- `R2_ACCOUNT_ID`, `R2_BUCKET`, `R2_PREFIX`, `R2_ENDPOINT`
- `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY` (secrets)
- `BACKUP_INTERVAL_SECONDS` (opcional; `86400`)

Sem Access Key / Secret o container sobe e só loga `R2 credentials missing; skipping backup`.

### Verificação

1. Logs do serviço `backup`: linha `uploaded s3://clipping-detran-backups/postgres/<db>-<timestamp>.sql.gz`
2. Dashboard R2 → bucket → objetos em `postgres/`
