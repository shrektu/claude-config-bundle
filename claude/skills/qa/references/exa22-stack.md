# QA stack for exa22-cloud

**Unverified since the monorepo move (2026-10):** re-check each command against `runs/SW-1530` (`qa`,
`compose.qa.yml`, `login.mjs`) before relying on it. Compose v5.5.1, `postgres:17`, `@playwright/test`
1.56.1 in `~/.cache/claude-qa`, `chromium-1243` via `executablePath` (SKILL §7).

Names: `<id>` = the ID lowercased without the dash (`sw1530`); `<WT>` = `~/projects/.worktrees/qa-exa22-cloud-<ID>`
(SKILL §2); `<RUN>` = `~/.cache/claude-qa/runs/<ID>`. Every `qa …` below is `<RUN>/qa …`.

## 1. Wrapper and override

`<RUN>/qa`, absolute paths, `chmod +x`:

```sh
#!/bin/sh
exec docker compose -p exa22-qa-<id> -f <WT>/dev/docker-compose.yml -f <RUN>/compose.qa.yml --profile core "$@"
```

`--profile full` only when a scenario needs a full-profile service. `<RUN>/compose.qa.yml`: no host port
except the UI on `:8480`, the DB on the QA volume, no restart policy (a stack left behind must not come
back piecemeal at boot: `notifications-worker` alone crash-loops on the missing `db`):

```bash
{ echo 'services:'
  docker compose -f <WT>/dev/docker-compose.yml --profile full config --services | grep -vx ui | sed 's/.*/  &: {ports: !reset [], restart: "no"}/'
  echo '  ui: {ports: !override ["8480:80"], depends_on: !reset {}, restart: "no"}'
  printf 'volumes:\n  postgres-data:\n    name: exa22-qa-<id>_pgdata\n    external: true\n'
} > <RUN>/compose.qa.yml
```

Services build from `<WT>` as `exa22-qa-<id>-<svc>`; Sebastian's `exa22-cloud-*` images are never retagged.

## 2. Data: a clone of Sebastian's DB (default)

```bash
docker volume create exa22-qa-<id>_pgdata
```

His DB stopped (`docker ps -q --filter name=exa22-cloud-db-1` empty): file copy.

```bash
docker run --rm -v exa22-cloud_postgres-data:/from:ro -v exa22-qa-<id>_pgdata:/to postgres:17 sh -c 'cp -a /from/. /to/'
qa up -d --wait db
```

His DB running: dump into the empty QA DB.

```bash
qa up -d --wait db
docker exec exa22-cloud-db-1 pg_dumpall -U postgres --roles-only | qa exec -T db psql -U postgres -q
docker exec exa22-cloud-db-1 pg_dump -U postgres -Fc exa_db | qa exec -T db pg_restore -U postgres -d exa_db
```

Role "already exists" errors are expected. Check:
`qa exec -T db psql -U exa_db -d exa_db -Atc "select email from users where id = 1"` → `admin@email.com`.

## 3. Migrations, build, start

```bash
qa up -d --build --wait --wait-timeout 600
curl -s -o /dev/null -w '%{http_code}\n' http://localhost:8480/
```

The `liquibase` service applies the branch's changelog on `up` (`qa logs liquibase`). A changeset failing
on the QA data is a FAIL of the migration scenario, not an obstacle. The first UI build (bun) takes
minutes: run it in the background. `--wait` fails when a service restarts: `qa ps`, `qa logs <service>`.
A service outside the task failing the same way in Sebastian's stack blocks only scenarios that touch it;
note it in the report header.

## 4. Users and sessions

One QA user per role, seeded after §3 (`<RUN>/seed.sql`, as in `runs/SW-1530`); generated passwords in
`<RUN>/panel-login.txt` (`<email> <password>` per line, `chmod 600`, never printed). Sessions: a copy of
`runs/SW-1530/login.mjs` (run path and email prefix adjusted) saves `~/.cache/claude-qa/auth/exa22-qa-<id>-<role>.json`.
Auth files hold the session cookie: never print them.

Sebastian's account (`admin@email.com`) only when a scenario needs it: at the start, run this in the
background and ask him to log in and close the window (saved on close):

```bash
cd ~/.cache/claude-qa && npx playwright open --save-storage=auth/exa22-qa-<id>-admin.json http://localhost:8480/
```

Session minutes left (never prints the token); under 30, an error or no file: log in again:

```bash
python3 -c 'import json,base64,sys,time; s=json.load(open(sys.argv[1])); t=next(c["value"] for c in s["cookies"] if c["name"]=="access_token_cookie"); p=t.split(".")[1]; print(int((json.loads(base64.urlsafe_b64decode(p+"="*(-len(p)%4)))["exp"]-time.time())//60))' ~/.cache/claude-qa/auth/exa22-qa-<id>-<role>.json
```

## 5. Data, logs, cleanup

Data: `qa exec -T db psql -U exa_db -d exa_db`. Logs: `qa logs <service>`. Cleanup:
`qa down && docker volume rm exa22-qa-<id>_pgdata`.
