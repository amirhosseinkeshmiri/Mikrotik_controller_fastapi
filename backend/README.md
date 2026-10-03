# Backend

See the [root README](../README.md) and [production deployment guide](../docs/production-deployment.md).

## Authentication and API policy

The service supports one administrator configured with `ADMIN_USERNAME` and an environment-provided Argon2 `ADMIN_PASSWORD_HASH`. There is no registration or RBAC. Login creates a signed, expiring HttpOnly, SameSite=Strict cookie; production cookies are Secure. Mutating cookie-authenticated requests require `X-CSRF-Token`. Login and sensitive mutations are database-backed rate limited.

Public endpoints are liveness (`GET /api/health`), readiness (`GET /api/readiness`), login, and session discovery. Dashboard and all user routes require authentication. Logout requires authentication and CSRF. Authentication failures are generic.

Production mode rejects placeholder/weak secrets and insecure RouterOS transport. The MikroTik password, administrator password, session cookie, CSRF token, and Authorization values must never be returned or logged.

## Usage semantics

- User responses report RouterOS counters for the current quota cycle. A successful reset immediately reports zero usage and the full quota remaining.
- Dashboard lifetime traffic and usage history include durable offsets from prior reset cycles.
- `POST /api/users/{username}/reset-usage` requires a non-empty `Idempotency-Key` header (maximum 255 characters). Retrying with the same key resumes or returns the original completed reset without resetting counters twice.
- Dashboard responses include `traffic_today_complete`. It is true only when each user's UTC-day amount is exact. When false, `traffic_today_bytes` is best-available degraded data and the UI labels it incomplete.
- User `uptime` is nullable. `sync_status` and `sync_error` expose router/database divergence without exposing credentials.
