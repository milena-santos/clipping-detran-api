# Operação

O PostgreSQL guarda horários em UTC. `USE_TZ` ligado. O dia civil da aplicação é `America/Sao_Paulo`.

## Desenvolvimento local (híbrido)

Postgres no host (ou onde já estiver). Redis no Docker. API, worker e Beat no venv — quatro processos:

1. **Redis**:

```text
docker compose up -d redis
```

URL padrão: `redis://127.0.0.1:6379/0` (`CELERY_BROKER_URL` e `CELERY_RESULT_BACKEND` no `.env`).

2. **API**:

```text
python manage.py runserver
```

3. **Worker**:

```text
celery -A config worker -l info -P solo
```

No Linux/macOS o `-P solo` não é obrigatório.

4. **Beat**:

```text
celery -A config beat -l info
```

O Beat dispara `collection.check_schedule` a cada minuto. Se algum horário de `run_times` estiver devido, enfileira a mesma rodada assíncrona do `POST /collections/` (job + progresso). Sem o worker, a API sobe, mas tasks enfileiradas não rodam. Sem o Beat, o horário agendado não dispara sozinho (ainda dá para usar `run_scheduled_collection` à mão). Com Redis e worker no ar, `celery -A config inspect ping` verifica se o worker responde.

Copiar `.env.example` → `.env` e preencher chaves. `ALLOWED_HOSTS` e `CORS_ALLOWED_ORIGINS` vêm só do ambiente (sem lista default no código). Auth continua por `Authorization: Token …`.

Para testes sem Redis: `CELERY_TASK_ALWAYS_EAGER=true` no ambiente (a task roda na mesma thread).

## Stack Docker (staging / prod / smoke local)

A mesma imagem serve web, worker e Beat (só muda o comando). Profile `stack` sobe Postgres + Redis + os três processos:

```text
docker compose --profile stack up -d --build
```

A API escuta em `WEB_PORT` (default `8000`). O `web` roda `migrate` no start (`RUN_MIGRATIONS=true`). Worker e Beat usam `POSTGRES_HOST=postgres` e Redis interno — não dependem do Postgres do host.

Imagem local: `clipping-api:local`. Em deploy, apontar `CLIPPING_IMAGE` para a tag do registry (ex.: `ghcr.io/<org>/<repo>:staging`).

Para implantar staging ou produção, consulte [deployment.md](deployment.md).

## CI

GitHub Actions (`.github/workflows/ci.yml`):

- **Push** em feature (≠ `main`/`staging`): abre PR automático para `staging`.
- **PR mergeada** (head ≠ `main`/`staging`): apaga a branch remota.
- **PR e push** em `main` / `staging`: roda `python manage.py test` com Postgres de serviço.
- **Push** em `main` / `staging`: depois dos testes, builda e publica a imagem em `ghcr.io/<owner>/<repo>` (tags da branch, do SHA; `latest` só em `main`).

Depois do CI verde no push: `deploy.yml` pede redeploy ao Dokploy. Push em `main` (ou `workflow_dispatch` com tag) gera GitHub Release via `release.yml` (`vYYYY.MM.DD.<sha7>` se a tag não for informada).

### Saída de rede para leitura de matérias

O leitor aceita HTTP(S) com destino público e verifica o IP a cada conexão, inclusive em redirecionamentos. Conecta diretamente ao IP validado, preservando o nome original para TLS. Bloqueios ficam como `unavailable` com o motivo no registro da extração. Falhas temporárias de DNS ou de conexão continuam elegíveis para nova tentativa.

### Cache de ícones de fontes

A coleta registra os domínios encontrados. O Beat agenda a atualização em lotes no worker. A tarefa consulta a página inicial do próprio domínio, usa o `rel="icon"` declarado ou tenta `/favicon.ico`, aplica a validação de destino público e aceita redirecionamentos dentro do domínio. O PNG validado tem até 64 px por lado e fica no PostgreSQL. O comando `python manage.py register_source_icons` registra os domínios das matérias já coletadas. A tarefa revisita ícones após 30 dias e retenta ausências após um dia.

Antes de publicar, aplicar no host ou na plataforma a política de saída do **web** (resumo manual) e do **worker** (resumo da rodada). Permitir DNS pelo resolvedor autorizado e acesso interno somente às dependências necessárias, como Postgres e Redis nas portas do serviço. Bloquear a saída para os demais endereços internos e de metadados, em IPv4 e IPv6. Validar no ambiente hospedado o acesso às dependências, aos provedores e a uma página pública, além do bloqueio de destinos internos fora das exceções.

## Comandos

`collect_articles` roda as consultas ativas. Pode receber uma data de referência para fechar a janela no fim daquele dia civil. A descoberta de URL nova continua sendo o horário real da execução. A janela e o que a execução grava estão em [collection.md](collection.md).

`summarize_pending` extrai o texto quando necessário e disputa a mesma reserva de inferência que a API. Cada reserva dura 15 minutos e cada ciclo permite até três reservas, incluindo as que expiraram. Ver [summarization.md](summarization.md).

`run_scheduled_collection` e o tick do Beat leem `collection_schedules`. No fuso `America/Sao_Paulo`, cada verificação registra o primeiro horário devido ainda sem rodada. O limite é de uma rodada por horário e três por dia civil. O comando imprime `registered <id>` quando cria a rodada ou `skipped` quando nenhuma rodada nova é devida.

O job é gravado antes da tentativa de publicação no Redis. Em caso de falha, ele continua `pending` e fica elegível para nova publicação após um minuto. Se uma publicação foi aceita e o job segue em `pending` por cinco minutos, o tick pode publicar novamente. Mantenha Beat e worker ativos para a retomada. O worker só executa a coleta se conseguir mudar o job de `pending` para `running` no banco. Se o processo morrer depois dessa mudança, a rodada pode ficar em `running` e precisa de investigação operacional.

A coleta e `summarize_pending` podem rodar de novo com segurança. A coleta preserva a primeira descoberta. `summarize_pending` não chama o modelo outra vez para `completed` nem para `unavailable`.

## Conta e login

Não há registro pela API e não há `/admin/`. Conta de operador só nasce no servidor:

```text
python manage.py createsuperuser
```

Informar username e senha (e-mail opcional). Quem opera recebe essas credenciais por fora do sistema.

No Postman (collection e ambiente `[MARTE] Clipping Detran`):

1. Preencher `username` e `password` no ambiente.
2. Rodar `POST auth/login/`. A resposta traz `token`; o script da request grava em `{{token}}`.
3. As demais requests já enviam `Authorization: Token {{token}}`.
4. `GET auth/me/` lê username e e-mail cadastrado; `PATCH auth/me/` com `{"email":"…"}` atualiza só o e-mail da conta.
5. `POST auth/me/password/` com `current_password` e `new_password` troca a senha sem invalidar o token.
6. Rodada assíncrona: `POST collections/` (202 + `collectionJobId`) → repetir `GET collections/{{collectionJobId}}/` até `phase: done`. O campo `collection_result` mostra o resultado e as contagens da busca. Detalhe em [api.md](api.md).
7. `POST auth/logout/` invalida o token; é preciso logar de novo.

Sem token, qualquer rota de recurso responde 401. Contrato HTTP em [api.md](api.md).

## API

Consultas: `GET /api/v1/search-queries/` lista; `POST /api/v1/search-queries/` cria (`term`; provider `serpapi`, lookback 7, `active` true); `PATCH /api/v1/search-queries/{id}/` liga/desliga `active`. `POST /api/v1/articles/{id}/summary/` resume só essa notícia e espera a resposta da Groq. A listagem de notícias não espera. `POST /api/v1/collections/` enfileira a rodada no Celery e responde 202 com o `id` do job; o worker faz coleta e resumo e grava eventos. `GET /api/v1/collections/{id}/` devolve fase, status e eventos. `GET` e `PATCH /api/v1/collection-schedule/` leem e gravam o horário agendado. O teste é no Postman.

Erro de request é registrado uma vez, no handler da API, em stderr: método, caminho, status e a exceção. A coleta diária e a fila de leitura passam pelos comandos; a rota de “realizar coleta” só dispara essa sequência. O POST de uma notícia lê só a página dela quando o texto ainda não existe. Cada comando registra a própria falha, também em stderr, sem repetir o log dentro da função que leu a página ou chamou a busca. A chave da SerpApi não entra nessa linha. A mensagem continua gravada na linha do banco.

## Agenda

Duas formas de rodar o dia:

- Realizar coleta: o operador pode selecionar um ou mais assuntos, mesmo sem horário diário configurado. A API responde 202 e reaproveita a rodada manual pendente ou em andamento de mesma seleção. O terminal acompanha as etapas registradas pelo worker.
- Agendar coleta: a pessoa grava o horário no fuso de Minas Gerais (`America/Sao_Paulo`) em `PATCH /api/v1/collection-schedule/`. O Celery Beat pergunta a cada minuto; se devido, enfileira a mesma rodada com progresso. `run_scheduled_collection` continua como disparo manual do mesmo critério.

Os horários ficam em `collection_schedules.run_times` (hora e minuto). A unicidade em `collection_jobs` usa o par `scheduled_for` e `scheduled_time`. A API permite configurar até três horários e disparar uma rodada manual pelo Postman. Ver [architecture.md](architecture.md) e [roadmap.md](roadmap.md).

## Backup (staging / produção)

No Dokploy, o serviço `backup` do compose envia dump diário do Postgres para Cloudflare R2. Conferência rápida: logs do `backup` com `uploaded s3://…` e objetos em `postgres/` no bucket `clipping-detran-backups`. Setup e envs em [infra/README.md](../infra/README.md#backup-postgresql--cloudflare-r2) e [deployment.md](deployment.md#backup-cloudflare-r2).
