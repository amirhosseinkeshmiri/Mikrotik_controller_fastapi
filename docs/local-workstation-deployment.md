# Local Workstation Deployment

This procedure creates a persistent, single-worker SQLite deployment without
placing runtime data or secrets in the Git working tree. Do not use real
RouterOS credentials until connectivity and write operations are explicitly
approved.

## Install dependencies

Python 3.11+ and Node.js 20.9+ are required.

```bash
cd /home/keshmiri/Developer/Mikrotik_fastapi/Mikrotik_controller_fastapi/backend
python3 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt

cd /home/keshmiri/Developer/Mikrotik_fastapi/Mikrotik_controller_fastapi/frontend
npm ci
```

## Prepare external storage and configuration

Creating these directories does not create the application database:

```bash
install -d -m 700 /home/keshmiri/.local/share/mikrotik-hotspot-dev
install -d -m 700 /home/keshmiri/.local/share/mikrotik-hotspot-dev/backups
install -d -m 700 /home/keshmiri/.config/mikrotik-hotspot-dev
install -m 600 /dev/null /home/keshmiri/.config/mikrotik-hotspot-dev/backend.env
```

Edit `backend.env` and copy the setting names from `backend/.env.example`. Use:

```dotenv
ENVIRONMENT=development
DATABASE_URL=sqlite:////home/keshmiri/.local/share/mikrotik-hotspot-dev/database.db
USAGE_SNAPSHOT_ENABLED=false
TRUSTED_HOSTS=["localhost","127.0.0.1"]
CORS_ORIGINS=["http://localhost:3000"]
FRONTEND_URL=http://localhost:3000
```

Generate a unique session secret and an Argon2 administrator password hash;
store only the hash, never the plaintext password. Keep placeholder RouterOS
credentials and snapshots disabled for the initial local startup.

Before first startup, prove that the target is new:

```bash
test ! -e /home/keshmiri/.local/share/mikrotik-hotspot-dev/database.db
```

## Create the database and start one worker

Application startup creates and upgrades the configured database. Review the
environment file and target path before running this command:

```bash
cd /home/keshmiri/Developer/Mikrotik_fastapi/Mikrotik_controller_fastapi/backend
. .venv/bin/activate
set -a
. /home/keshmiri/.config/mikrotik-hotspot-dev/backend.env
set +a
uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

Do not use `--reload` when scheduled snapshots are enabled. In another shell:

```bash
curl -fsS http://127.0.0.1:8000/api/health

cd /home/keshmiri/Developer/Mikrotik_fastapi/Mikrotik_controller_fastapi/frontend
NEXT_PUBLIC_API_URL=http://localhost:8000 npm run dev
```

The readiness endpoint also contacts RouterOS; do not call it until that
read-only network check is authorized.

## Backup and restore-test

The scripts use SQLite's online backup API, verify integrity, and refuse to
overwrite an existing destination. Do not copy a live database with plain
`cp`.

```bash
cd /home/keshmiri/Developer/Mikrotik_fastapi/Mikrotik_controller_fastapi
backend/.venv/bin/python scripts/backup_sqlite.py \
  /home/keshmiri/.local/share/mikrotik-hotspot-dev/database.db \
  /home/keshmiri/.local/share/mikrotik-hotspot-dev/backups/database-YYYYMMDD-HHMMSS.db

backend/.venv/bin/python scripts/restore_sqlite.py \
  /home/keshmiri/.local/share/mikrotik-hotspot-dev/backups/database-YYYYMMDD-HHMMSS.db \
  /home/keshmiri/.local/share/mikrotik-hotspot-dev/restore-test.db
```

Keep an encrypted backup on a different device and periodically test a restore
to a new path. Never restore over the active database.
