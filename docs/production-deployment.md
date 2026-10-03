# Production deployment and recovery

## Security model

The application has one administrator account and no public registration or RBAC. Set `ADMIN_PASSWORD_HASH` to an Argon2id hash; never put the administrator password in an environment file. Generate the hash offline, for example with `argon2.PasswordHasher().hash(...)`, then discard shell history and the plaintext input. Sessions are signed, expire, and use an HttpOnly, SameSite=Strict cookie; production mode also sets Secure. Browser mutations require the in-memory CSRF token returned by the session API.

Production startup rejects placeholder RouterOS credentials, non-TLS RouterOS, disabled RouterOS certificate verification, short/placeholder session secrets, and missing, malformed, or weak Argon2 hashes. API docs are disabled in production by default. Keep the backend bound to loopback behind the TLS reverse proxy.

## RouterOS least privilege

Create a dedicated RouterOS API user/group containing only permissions needed to read HotSpot users/sessions and perform the supported user/profile/session mutations. Do not use `admin`, full policy, or the same credential used for interactive administration. Restrict the account with RouterOS source-address/IP controls and firewall the REST service so only the backend host can reach it. Use HTTPS with a certificate trusted by the backend; do not disable verification. Store the credential only in the root-owned backend environment file (`0600`).

Exact policy names and REST behavior must be verified against the deployed RouterOS release before enabling mutations. The repository tests use a fake router and are not proof of real-router behavior.

## Host installation

1. Create a locked-down `mikrotik-hotspot` system user and `/var/lib/mikrotik-hotspot` owned by it.
2. Install backend dependencies in `/opt/mikrotik-hotspot/backend/.venv` and run `npm ci && npm run build` in `frontend`.
3. Copy `.env.production.example` to `/etc/mikrotik-hotspot/backend.env`, replace every placeholder, set mode `0600`, and set `NEXT_PUBLIC_API_URL=https://<PUBLIC_HOSTNAME>` at frontend build time.
4. Install the example units from `deploy/systemd/`, then the Nginx config from `deploy/nginx/`. Replace `<PUBLIC_HOSTNAME>`, provision TLS certificates, validate Nginx, and enable both services.
5. Confirm `/api/health` returns liveness independently. Confirm `/api/readiness` reports both database and router state without secrets. A disconnected router should make readiness degraded while liveness remains healthy.

Forwarded headers are trusted only from loopback in the backend unit. Keep the API and Next.js ports blocked from external networks. Configure firewall, OS updates, log retention, disk monitoring, and TLS renewal alerts.

## Backup

Stop write-heavy maintenance before a restore. Online backups use SQLite's backup API and run integrity checks:

```bash
python scripts/backup_sqlite.py /var/lib/mikrotik-hotspot/database.db /secure-backups/database-$(date +%F-%H%M%S).db
```

The destination must not exist. Store backups encrypted off-host, restrict permissions, and regularly test restores:

```bash
python scripts/restore_sqlite.py /secure-backups/database-YYYY-MM-DD-HHMMSS.db /var/lib/mikrotik-hotspot/restore-test.db
sqlite3 /var/lib/mikrotik-hotspot/restore-test.db 'PRAGMA integrity_check;'
```

Both scripts verify source and destination integrity and refuse overwrite.

## Rollback

1. Put the service in maintenance mode at the reverse proxy and stop backend workers.
2. Preserve the current database with `backup_sqlite.py`; never overwrite it.
3. Deploy the previous application release and dependency lockfiles.
4. If schema/data rollback is required, restore the selected verified backup to a new path, update `DATABASE_URL`, and start one backend worker so serialized migrations complete.
5. Verify liveness, readiness, login/session/logout, read-only Dashboard/Users, then one approved low-risk mutation before restoring normal traffic.

Application rollback cannot automatically undo RouterOS mutations. Compare the durable sync state with the router and use the router backup/rollback runbook under `docs/router/` when needed.

## Incident recovery

- **Suspected administrator/session compromise:** rotate `SESSION_SECRET` to invalidate all cookies, replace `ADMIN_PASSWORD_HASH`, restart all workers, review proxy/application logs, and investigate the source IPs. Do not log or copy passwords, cookies, CSRF values, or Authorization headers.
- **RouterOS credential compromise:** disable the API account, restrict the firewall, issue a new least-privilege credential, update the protected environment file, and review RouterOS logs/configuration.
- **Database corruption:** stop the backend, retain the corrupt file for forensics, restore a verified backup to a new path, run integrity verification, and reconcile post-backup RouterOS changes.
- **Failed router mutation or sync degradation:** do not claim success. Preserve the idempotency key and database audit records, inspect `sync_status`/`sync_error`, verify the exact router target, and retry only through the documented recovery flow.
