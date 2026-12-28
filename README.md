# MikroTik HotSpot Manager

This branch develops the native HotSpot user management and usage accounting application. Start with [Phase 04 scope, setup and roadmap](native/ARCHITECTURE.fa.md). The entry point is `native/desktop.py`. Physical discovery and router validation are deferred to Phase 06.

Confirmed Phase 03 actions change the connected router. See the [write safeguards and recovery limits](native/PHASE03.fa.md) before use.

## Historical legacy documentation

[راهنمای فارسی](README.fa.md) · [Connection diagnostics](docs/TROUBLESHOOTING_FA.md)

## Desktop 0.3.0-alpha.1

The Windows x64 candidate bundles Electron, static Next.js assets, local fonts and a loopback-only FastAPI executable. Use the private Desktop Windows candidate workflow on `codex/windows-installer`. Verify the SHA-256 sidecar before running the unsigned NSIS setup. Keep the same Windows account when upgrading. RouterOS 7 REST is read-only. Demo edits use separate simulated data. History collection for real routers is pending. Validate physical MNDP, firewall consent and upgrades on a test PC.

## Web development

FastAPI/SQLite backend and Next.js frontend for managing a MikroTik HotSpot. The main application destinations are Dashboard (`/`) and Users (`/users`); administrator authentication is an in-place gate rather than a separate navigation route.

## Requirements

- Python 3.11+
- Node.js 20.9+
- A dedicated RouterOS REST account restricted to the backend host

## Backend development

```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
uvicorn app.main:app --reload
```

Set `ADMIN_PASSWORD_HASH` to an Argon2 hash, not a plaintext password. `MIKROTIK_VERIFY_SSL` defaults to `true`. Development may start without production credentials, but login will reject all credentials until an administrator hash is configured. Keep `.env` private.

## Frontend development

```bash
cd frontend
npm ci
cp .env.example .env.local
npm run dev
```

The API client uses credentialed HttpOnly-cookie sessions and keeps the CSRF value only in memory. Passwords and tokens are not stored in browser storage.

## Local endpoints

- Frontend: `http://localhost:3000`
- Backend: `http://localhost:8000`
- Liveness: `GET /api/health`
- Readiness: `GET /api/readiness`
- Development API docs: `http://localhost:8000/docs`

Liveness does not contact the router. Readiness reports database and router condition without credentials or other secrets. API documentation is disabled in production.

## Production and recovery

For a persistent, one-worker Ubuntu workstation setup, see
[docs/local-workstation-deployment.md](docs/local-workstation-deployment.md).

For Docker Compose deployment with the existing PostgreSQL container, see
[docs/DEPLOY_UBUNTU.md](docs/DEPLOY_UBUNTU.md).

See [docs/production-deployment.md](docs/production-deployment.md) for systemd/Nginx/TLS examples, security controls, least-privilege RouterOS setup, backups, rollback, and incident recovery. Production environment placeholders are in [`.env.production.example`](.env.production.example).

SQLite backup and restore tools:

```bash
python scripts/backup_sqlite.py SOURCE.db NEW_BACKUP.db
python scripts/restore_sqlite.py BACKUP.db NEW_DATABASE.db
```

Both commands verify database integrity and refuse to overwrite an existing destination.

## RouterOS setup

The backup-first RouterOS setup and verification procedure is documented in [docs/mikrotik-hotspot-setup.md](docs/mikrotik-hotspot-setup.md). Do not apply it until topology, TLS trust, least privilege, source-IP restrictions, and recovery have been verified on the actual router.
