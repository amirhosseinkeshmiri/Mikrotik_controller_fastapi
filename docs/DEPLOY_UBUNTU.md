# Deploy on Ubuntu with Docker Compose

This deployment uses the existing PostgreSQL 17 container and external Docker
network. It does **not** create PostgreSQL, publish PostgreSQL, or use host port
8000. The application entry point defaults to `127.0.0.1:8088` so it cannot
conflict with Paperless-ngx.

## Assumptions to verify

- Docker Compose v2 is installed and the operator can use Docker.
- `mikrotik-postgres` is running and attached to `mikrotik-internal`.
- `~/mikrotik-db/.env` contains a `POSTGRES_PASSWORD` entry for database/user
  `mikrotik`. The commands below never print its value.
- PostgreSQL accepts connections from another container on
  `mikrotik-internal`.
- The server can reach the RouterOS management address and trusts its HTTPS
  certificate. Do not enable RouterOS writes until this is verified separately.
- A public hostname and TLS certificate are available. Host ports 80 and 443
  must be checked before installing the optional host Nginx configuration; this
  repository does not assume they are free.

## 1. Validate the existing services

```bash
cd /srv/mikrotik-controller

docker version
docker compose version
docker ps --filter name='^/mikrotik-postgres$'
docker network inspect mikrotik-internal >/dev/null
docker inspect -f '{{json .NetworkSettings.Networks}}' mikrotik-postgres
grep -q '^POSTGRES_PASSWORD=' "$HOME/mikrotik-db/.env"
ss -ltn | grep -E ':(80|443|8000|8088)\b' || true
```

The final command is diagnostic. Port 8000 may show Paperless and must not be
changed. If 8088 is occupied, set `APP_HTTP_PORT` to another unused loopback
port in every Compose command and update the host Nginx upstream.

## 2. Create the protected application environment

```bash
install -m 600 deploy/compose/.env.example deploy/compose/.env.production
${EDITOR:-nano} deploy/compose/.env.production
```

Replace every angle-bracket placeholder. Keep the PostgreSQL URL passwordless:

```dotenv
DATABASE_URL=postgresql+psycopg://mikrotik@mikrotik-postgres:5432/mikrotik
```

Compose passes the existing `POSTGRES_PASSWORD` as `PGPASSWORD`; this avoids
URL-encoding problems. If an Argon2 hash contains `$`, enclose the whole value
in single quotes in the environment file. Generate secrets without placing
plaintext administrator or RouterOS passwords in shell history.

For a TLS hostname such as `hotspot.example.com`, use:

```dotenv
TRUSTED_HOSTS=["hotspot.example.com","127.0.0.1"]
CORS_ORIGINS=["https://hotspot.example.com"]
FRONTEND_URL=https://hotspot.example.com
```

## 3. Validate, build, back up, and migrate

Set a reusable command for the current shell:

```bash
compose() {
  docker compose \
    --env-file "$HOME/mikrotik-db/.env" \
    -f compose.production.yml "$@"
}
```

Validate without exposing rendered secrets:

```bash
compose config --quiet
compose build --pull
```

Create a PostgreSQL backup before the first migration. The redirect is created
by the host shell; restrict it immediately:

```bash
install -d -m 700 /srv/data/mikrotik/backups
backup="/srv/data/mikrotik/backups/mikrotik-predeploy-$(date +%F-%H%M%S).dump"
umask 077
docker exec mikrotik-postgres \
  pg_dump -U mikrotik -d mikrotik --format=custom >"$backup"
test -s "$backup"
```

If the container's local PostgreSQL authentication requires a password, use its
existing protected in-container credentials; do not add the password to the
command line or export it into shell history.

Confirm whether the database is empty before the initial Alembic migration:

```bash
docker exec mikrotik-postgres psql -U mikrotik -d mikrotik -Atc \
  "SELECT tablename FROM pg_catalog.pg_tables WHERE schemaname='public' ORDER BY 1"
```

An empty result is expected for a fresh deployment. If application tables
already exist but `alembic_version` does not, stop: do not run the initial
migration and do not use `alembic stamp` without comparing the live schema to
`0001_initial_schema.py` and taking a verified backup.

Inspect migration state, then apply the migration exactly once before startup:

```bash
compose run --rm --no-deps backend alembic current
compose run --rm --no-deps backend alembic upgrade head
compose run --rm --no-deps backend alembic current
```

The backend startup command also runs `alembic upgrade head`, which is
idempotent and protects restarts after future releases. Application startup
does not run PostgreSQL `create_all`.

## 4. Start and verify

```bash
compose up -d
compose ps
compose logs --tail=100 backend frontend nginx
curl --fail --silent --show-error http://127.0.0.1:8088/api/health
```

The readiness endpoint performs a real, read-only RouterOS check. Call it only
after RouterOS connectivity is authorized:

```bash
curl --include http://127.0.0.1:8088/api/readiness
```

Verify that no application container publishes port 8000:

```bash
docker compose --env-file "$HOME/mikrotik-db/.env" \
  -f compose.production.yml ps
ss -ltn | grep -E ':(8000|8088)\b' || true
```

## 5. TLS reverse proxy

The Compose Nginx container performs application routing on loopback port 8088:
`/api/` goes to FastAPI and all other paths go to Next.js. The browser therefore
uses same-origin `/api` URLs.

For production cookies, terminate TLS in a host reverse proxy. First prove that
ports 80/443 are available or identify the existing owner:

```bash
sudo ss -ltnp | grep -E ':(80|443)\b' || true
```

Only after reviewing existing virtual hosts, copy and edit
`deploy/nginx/mikrotik-hotspot.conf`. It forwards both routes to
`127.0.0.1:8088`, so it does not touch Paperless on 8000:

```bash
sudo install -m 644 deploy/nginx/mikrotik-hotspot.conf \
  /etc/nginx/sites-available/mikrotik-hotspot.conf
sudo ${EDITOR:-nano} /etc/nginx/sites-available/mikrotik-hotspot.conf
sudo ln -s /etc/nginx/sites-available/mikrotik-hotspot.conf \
  /etc/nginx/sites-enabled/mikrotik-hotspot.conf
sudo nginx -t
sudo systemctl reload nginx
```

Do not run these host-Nginx commands if another container owns 80/443. In that
case, add an equivalent hostname route to the existing proxy and retain the
loopback `127.0.0.1:8088` upstream.

## Backups and restore testing

Schedule encrypted, off-host PostgreSQL backups and periodically test them in a
separate database/container. A backup is not verified merely because
`pg_dump` exited successfully.

List a custom-format archive without restoring it:

```bash
pg_restore --list /srv/data/mikrotik/backups/mikrotik-YYYY-MM-DD-HHMMSS.dump \
  >/dev/null
```

Never restore over the live database while the backend is running. A controlled
restore requires maintenance mode, `compose stop backend`, a fresh target
database, `pg_restore --clean --if-exists` only after explicit review, migration
verification, and application-level count/quota checks.

## Upgrade and rollback

Before every upgrade:

```bash
compose pull --ignore-buildable
compose build --pull
# Create and verify a fresh pg_dump backup here.
compose run --rm --no-deps backend alembic upgrade head
compose up -d
compose ps
curl --fail http://127.0.0.1:8088/api/health
```

Application rollback:

1. Stop external traffic or put the hostname in maintenance mode.
2. Record `compose logs` and the current Alembic revision.
3. Check out the previously reviewed application release.
4. Rebuild images and start that release only if its code supports the current
   schema.
5. Do not automatically run Alembic downgrade. Restore the pre-upgrade backup
   into a fresh database when schema rollback is required, then repoint the
   protected environment after verification.
6. RouterOS mutations are external side effects and are not undone by database
   or container rollback.

To stop only this application while preserving PostgreSQL and Paperless:

```bash
compose down
```

The external `mikrotik-internal` network and `mikrotik-postgres` container are
not removed by this Compose project.
