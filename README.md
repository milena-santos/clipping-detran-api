# clipping-detran-api

Backend do clipping diário de notícias sobre o Detran-MG: coleta, histórico e resumo em português. Front em repo separado: `clipping-detran-next`.

A especificação começa em [docs/system.md](docs/system.md). A ordem de construção está em [docs/roadmap.md](docs/roadmap.md). Operação local, Docker e CI: [docs/operations.md](docs/operations.md).

O projeto Django está em `config/`. O banco é PostgreSQL. Os horários ficam em UTC e o dia civil é `America/Sao_Paulo`.

Branches: `staging` e `main` (prod). Abra PR da feature **para `staging`**; depois `staging` → `main` pra prod. CI (`.github/workflows`) roda em PR/push dessas bases e publica GHCR no push. Deploy: [docs/deployment.md](docs/deployment.md).
