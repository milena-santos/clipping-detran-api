# Infra — API (`clipping-detran-api`)

Compose de deploy e exemplos de env para **staging** e **production**. Valores reais ficam nos GitHub Environments; este diretório só versiona forma e nomes.

## Layout

| Path | Uso |
|------|-----|
| `compose.api.yml` | Postgres + Redis + web + worker + beat |
| `env/staging.example` | Modelo de `.env` de staging |
| `env/production.example` | Modelo de `.env` de production |

## Portas no mesmo VPS (sem domínio ainda)

| Ambiente | API | Front (outro repo) |
|----------|-----|--------------------|
| staging | `8000` | `3001` |
| production | `8001` | `3002` |

Dokploy UI fica em `:3000` — não usar essa porta para o Next.

## GitHub Environments

Criar `staging` e `production` no repo. Secrets / vars:

| Nome | Tipo | Notas |
|------|------|--------|
| `DEPLOY_HOST` | secret | `189.12.104.73` |
| `DEPLOY_USER` | secret | `root` |
| `DEPLOY_SSH_KEY` | secret | chave privada (deploy key / host key) |
| `DEPLOY_PATH` | var | ex. `/opt/clipping/api-stg` ou `…/api-prod` |
| `SECRET_KEY` | secret | |
| `POSTGRES_PASSWORD` | secret | |
| `SERPAPI_API_KEY` | secret | |
| `GROQ_API_KEY` | secret | |
| `ALLOWED_HOSTS` | var | |
| `CORS_ALLOWED_ORIGINS` | var | |
| `WEB_PORT` | var | `8000` / `8001` |
| `POSTGRES_DB` | var | |
| `POSTGRES_USER` | var | |
| `CLIPPING_IMAGE` | var | opcional; default `ghcr.io/<owner>/<repo>:<branch>` |

## Workflows

- `.github/workflows/ci.yml` — test + push da imagem GHCR em `staging` / `main`
- `.github/workflows/deploy.yml` — SSH + `docker compose -f infra/compose.api.yml up -d`
- `.github/workflows/release.yml` — GitHub Release em tags `v*`

## Deploy manual (smoke)

```text
export CLIPPING_IMAGE=ghcr.io/milena-santos/clipping-detran-api:staging
cp infra/env/staging.example .env   # editar valores
docker compose -f infra/compose.api.yml --env-file .env up -d
```
