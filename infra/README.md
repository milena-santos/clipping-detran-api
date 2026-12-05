# Infra — API (`clipping-detran-api`)

Stack sobe **só via compose** no Dokploy (`api-stg` / `api-prod`): Postgres + Redis + web + worker + beat. Um deploy sobe tudo; stg e prod são composes separados (volumes/DBs isolados).

| Path | Papel |
|------|--------|
| `compose.api.yml` | Stack completa |
| `env/dokploy.env.reference` | Envs de runtime no painel Dokploy |
| `env/*.github-environment.yaml` | Secrets/vars do Actions (`DOKPLOY_*`) |

Front (`web-stg` / `web-prod`) continua como Application Docker no mesmo projeto Dokploy.
