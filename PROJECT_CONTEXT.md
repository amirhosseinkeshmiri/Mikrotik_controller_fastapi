# MikroTik HotSpot Manager — Project Context

This branch develops the native HotSpot user management and usage accounting application. Start with [Phase 06 scope, setup and roadmap](native/ARCHITECTURE.fa.md). The entry point is `native/desktop.py`. The 2.0.0-rc.1 candidate is for controlled testing. Gate B requires the [physical checklist](native/ACCEPTANCE_TEST.fa.md). Keep the stable release blocked until evidence is recorded. See the [audit](native/PHASE06.fa.md) for private build verification and limitations.

## Native V2 reporting and recovery

Read [Phase 05](native/PHASE05.fa.md) before changing persistence. Reports use interval deltas under a read transaction. The new shared period keys preserve the schema 3 rows. Keep schedule.json local. Never bind imported profiles to existing vault entries. Before opening the database acquire the instance lock and resolve any rollback file. After a restore, rebaseline every device on its next valid observation. Manual HSM files can use AES-256-GCM. The automatic schedule defaults to off and creates plaintext files.

## Native V2 accounting

The scope is limited to HotSpot accounts and usage. SQLite schema 4 stores observations and integer deltas under device and account generations. Application resets commit the last observation with the operation intent. Never combine active-session traffic with account counters. Never allocate a spanning interval to its final day. Keep earlier generations immutable. Physical validation is outstanding. See [accounting](native/PHASE04.fa.md), [known limits](KNOWN_ISSUES.md) and [phase status](PHASE_STATUS.md).

## Historical legacy documentation

## Desktop baseline · 0.3.0-alpha.1

Windows desktop is the primary target. The analysis below is historical and describes the web/server application. Current entry points are desktop/main.cjs, backend/app/desktop_entry.py and frontend/components/router-connection.tsx. Electron keeps the legacy HotSpot Manager Demo userData directory and demo-data/desktop-demo.sqlite3. Real RouterOS 7 snapshots are read-only and memory-only. Demo CRUD uses a simulator. See README.fa.md and docs/TROUBLESHOOTING_FA.md. Physical discovery, firewall elevation and previous-version upgrade need field validation.


**Last repository analysis:** 2026-10-17  
**Analyzed branch:** `main` at `4771ba9` (`first commit after Hermes`)  
**Document purpose:** Persistent engineering knowledge base and onboarding guide  
**Confidence convention:** **Verified** means supported directly by inspected code, tests, configuration, or Git history. **Inferred** means a reasoned conclusion that still needs owner or environment confirmation.

## 1. Executive Summary

MikroTik HotSpot Manager is a small, security-conscious web control plane for a MikroTik RouterOS HotSpot. It gives one administrator two browser workspaces:

- a Dashboard showing managed accounts, current online sessions, current-cycle usage, daily traffic, and lifetime traffic;
- a Users workspace for creating, editing, enabling, disabling, deleting, disconnecting, and resetting usage for local HotSpot users.

The application consists of a FastAPI backend, a Next.js/React frontend, a local SQLite database, and an asynchronous RouterOS REST client. The browser never talks to the router. The backend is the trust boundary that authenticates the administrator, validates requests, maintains local metadata/history, and mutates RouterOS.

The implementation is much more substantial than the original scaffold. It includes signed cookie sessions, CSRF protection, database-backed rate limiting, security headers, production configuration validation, usage snapshots, multi-worker snapshot leases, idempotent counter resets, compensating actions for some cross-system failures, responsive UI, fake-router backend tests, frontend component/API tests, systemd/Nginx examples, SQLite backup/restore tools, and guarded RouterOS scripts.

It is **not production-ready against a real router yet**. The repository explicitly records that physical topology, RouterOS version, HotSpot state, TLS trust, exact REST permissions, and real client behavior remain undiscovered and untested. The router mutation scripts intentionally stop immediately. The automated test suite could not be executed in the analyzed environment because `pytest`, Node, and `npm` were unavailable; no dependencies were installed. All 31 Python source/test/script files passed an AST syntax parse, but that is not equivalent to tests.

The most important architectural distinction is between the current product and the proposed future monitoring platform:

- **Current verified product:** a single-router, single-administrator, local HotSpot user manager using RouterOS counters and SQLite snapshots.
- **Proposed future direction:** the untracked `docs/project-architecture-audit.md` describes RADIUS/PostgreSQL, IPFIX/ClickHouse, SNMP/Prometheus, centralized logs/Loki, Grafana, VLANs, and stronger network governance. None of those proposed services are implemented in this codebase.

## 2. Project Purpose and Vision

### 2.1 Verified current purpose

The project solves the operational problem of managing MikroTik HotSpot accounts without requiring routine RouterOS CLI/WinBox access. It provides a focused administration interface for:

- account creation and credentials;
- enable/disable state;
- total traffic quota via RouterOS `limit-bytes-total`;
- concurrent device limit via generated HotSpot user profiles and `shared-users`;
- active-session visibility and forced disconnect;
- current-cycle and historical usage reporting;
- safe, audited, idempotent counter reset behavior;
- basic service health/readiness and production recovery.

Evidence: `README.md`, `docs/execution-prompts.md`, `backend/app/api/users.py`, `backend/app/services/mikrotik.py`, and the frontend pages/components.

### 2.2 Intended users

**Verified:** The implemented product has one configured administrator account. There is no public registration, tenant model, subscriber self-service portal, or RBAC. The likely user is a network owner/operator who manages a small HotSpot deployment.

**Inferred:** End users are guest/subscriber devices authenticating through the MikroTik captive portal, but they never interact with this web application.

### 2.3 Current product vision

The original staged plan in `docs/execution-prompts.md` defines a deliberately narrow product with only Dashboard and Users. It explicitly excludes RADIUS, User Manager, billing, payments, vouchers, messaging, multi-router support, Kubernetes, and complex analytics. Phases 0–10 progress from scaffold and router discovery through CRUD, quotas, device limits, dashboard, usage history, reset safety, UI hardening, and production security.

The checked-in application largely implements phases 0 and 2–10 in code and tests. Phase 1—real router discovery and safe HotSpot preparation—remains pending.

### 2.4 Emerging target vision

**Proposed, not implemented:** `docs/project-architecture-audit.md` expands the vision into a comprehensive network monitoring and accounting platform using centralized AAA/accounting, flow telemetry, SNMP metrics, centralized logging, visualization, VLAN segmentation, retention rules, and operational governance.

This proposed target conflicts with some original non-goals, notably RADIUS, advanced analytics, and additional infrastructure. It should therefore be treated as a new architecture decision, not as an already approved continuation of the original scope.

## 3. Technology Stack

### 3.1 Backend

| Area | Technology | Evidence/notes |
| --- | --- | --- |
| Language | Python 3.11+ | Root README requirement; modern typing is used throughout |
| API framework | FastAPI | `backend/app/main.py`, route modules |
| Validation/settings | Pydantic 2, pydantic-settings | `backend/app/config.py`, request/response models |
| ORM/database | SQLAlchemy 2, SQLite | `backend/app/database/database.py`, model modules |
| Router client | HTTPX async client | `backend/app/services/mikrotik.py` |
| Scheduling | APScheduler 3 AsyncIO scheduler | usage snapshots and UTC midnight baselines |
| Password verification | Argon2 via `argon2-cffi` | admin password hash only; HotSpot passwords are forwarded to RouterOS |
| Server | Uvicorn | development command and production systemd unit |
| Tests | pytest, pytest-asyncio, HTTPX ASGI transport | `backend/tests/` |
| Linting | Ruff declared | `backend/requirements-dev.txt`; no repository Ruff config found |

Backend dependencies use bounded ranges rather than an exact lock file. Reproducibility therefore depends on the installation date unless a lock process is added.

### 3.2 Frontend

| Area | Technology | Evidence/notes |
| --- | --- | --- |
| Framework | Next.js 16.3.5 App Router | `frontend/package.json`, `frontend/app/` |
| UI | React 19.3.0, React DOM 19.3.0 | client components for all interactive pages |
| Language | TypeScript 6, strict mode | `frontend/tsconfig.json` |
| Styling | Tailwind CSS 4 import plus substantial custom CSS | `frontend/app/globals.css` |
| Charts | Recharts 3.10.1 | user usage history area chart |
| Tests | Vitest 5, Testing Library, jsdom | component, formatter, and API-client tests |
| Linting | ESLint 9 + Next core-web-vitals/TypeScript configs | `frontend/eslint.config.mjs` |
| Build | `next build --webpack` | `frontend/package.json` |

`frontend/package-lock.json` exists and pins the JavaScript dependency graph.

### 3.3 Runtime and operations

- Nginx terminates TLS and reverse-proxies `/api/` to Uvicorn and all other traffic to Next.js.
- systemd runs backend and frontend under a dedicated `mikrotik-hotspot` account.
- The backend example uses two Uvicorn workers.
- SQLite data is expected under `/var/lib/mikrotik-hotspot` in production.
- RouterOS is accessed over HTTPS REST with certificate verification enabled in production.
- Custom Python tools create and restore verified SQLite backups without overwriting existing destinations.

No Docker, Compose, CI workflow, Makefile, infrastructure-as-code stack, or release automation exists in the repository.

## 4. Repository Structure

```text
.
├── README.md                         Product overview and local run instructions
├── PROJECT_CONTEXT.md                This persistent knowledge base
├── .env.production.example           Production backend environment template
├── backend/
│   ├── app/
│   │   ├── api/                      Auth, health/readiness, dashboard, user endpoints
│   │   ├── database/                 Engine/session creation and SQLite migrations
│   │   ├── models/                   User, usage, collection, reset, baseline, rate-limit tables
│   │   ├── services/                 RouterOS REST integration and usage logic
│   │   ├── config.py                 Environment-backed settings and production validation
│   │   ├── logging_config.py         Sensitive-field log redaction
│   │   ├── main.py                   App, middleware, lifespan, scheduler, router wiring
│   │   └── security.py               HMAC sessions, CSRF guard, rate limiting
│   ├── tests/                        35+ backend behavioral tests
│   ├── .env.example                  Development/test configuration template
│   └── requirements*.txt             Runtime and development dependency ranges
├── frontend/
│   ├── app/                          Root layout, Dashboard route, Users route, global CSS
│   ├── components/                   Shell, auth gate, pages, tables, dialogs, state views
│   ├── hooks/                        Legacy/unused health hook
│   ├── lib/                          Formatting and dialog-focus helpers
│   ├── services/                     Typed browser API client and CSRF/idempotency state
│   ├── types/                        API/domain TypeScript types
│   ├── test/                         Vitest setup
│   └── *.config.*                    Next, TypeScript, Vitest, ESLint, PostCSS
├── deploy/
│   ├── nginx/                        Reverse proxy/TLS example
│   └── systemd/                      Backend/frontend service examples
├── docs/
│   ├── execution-prompts.md          Original phased implementation specification
│   ├── mikrotik-hotspot-setup.md     Backup-first Phase 1 router procedure
│   ├── production-deployment.md      Security, deployment, backup, rollback, incidents
│   ├── project-architecture-audit.md Proposed future monitoring architecture; untracked
│   └── router/                       Pending discovery and recovery records
└── scripts/
    ├── backup_sqlite.py              Online verified SQLite backup
    ├── restore_sqlite.py             Verified copy-to-new-path restore
    └── router/                       Read-only discovery/verification and guarded mutations
```

Generated dependencies and build outputs are excluded by `.gitignore`. The repository had one pre-existing untracked file during analysis: `docs/project-architecture-audit.md`. It was not altered during this discovery.

## 5. System Architecture

### 5.1 Component view

```mermaid
flowchart LR
    A[Administrator browser] -->|HTTPS, cookie, CSRF| N[Nginx]
    N -->|/| F[Next.js frontend]
    N -->|/api/*| B[FastAPI backend]
    B -->|SQLAlchemy| D[(SQLite)]
    B -->|HTTPS + Basic auth| R[MikroTik RouterOS REST]
    S[APScheduler in each backend worker] --> B
    S -->|periodic usage collection| D
    O[systemd / host operations] --> N
    O --> F
    O --> B
    BK[Backup/restore scripts] --> D
```

### 5.2 Trust boundaries

1. **Browser boundary:** The browser receives management data and an in-memory CSRF token, but never RouterOS credentials. It holds the signed administrator session only in an HttpOnly cookie.
2. **Reverse-proxy boundary:** Nginx is the public TLS endpoint. Backend and frontend examples bind to loopback.
3. **Backend boundary:** FastAPI authenticates users, enforces CSRF/rate limits/body size, validates data, and is the only component authorized to call RouterOS or the database.
4. **Router boundary:** RouterOS is a separate source of mutable truth for HotSpot credentials, enabled state, profiles, active sessions, and raw counters.
5. **Database boundary:** SQLite is the source of truth for display metadata, intended account policy, usage offsets/history, reset audit state, snapshot leases, rate-limit events, and sync-error annotations.

The system intentionally has two mutable state stores. `backend/app/api/users.py` implements transaction-like orchestration and some compensation, but there is no distributed transaction. Divergence remains possible and is surfaced through `sync_status`/`sync_error` in selected cases.

### 5.3 Backend request flow

```mermaid
sequenceDiagram
    participant UI as Next.js UI
    participant API as FastAPI route
    participant Sec as Security dependencies
    participant DB as SQLite/SQLAlchemy
    participant ROS as RouterOS REST

    UI->>API: Cookie + request (+ CSRF for mutation)
    API->>Sec: Validate session, CSRF, rate limit
    Sec->>DB: Read/write rate-limit event
    API->>DB: Read/stage local record
    API->>ROS: Read or mutate HotSpot resource
    ROS-->>API: Parsed record or mapped error
    API->>DB: Commit local result/audit
    API-->>UI: Sanitized Pydantic response
```

### 5.4 Frontend architecture

- `frontend/app/layout.tsx` wraps every route in `AuthGate`.
- `AuthGate` restores the cookie session using `/api/auth/session`, presents an inline login screen, and renders `AppShell` only after authentication.
- `AppShell` contains exactly two navigation destinations: `/` and `/users`.
- Pages are thin server components that render client page components.
- `frontend/services/api.ts` centralizes fetch behavior, same-cookie credentials, CSRF injection, error normalization, URL encoding, and reset idempotency keys.
- Component state is local React state. There is no Redux, context store, server-state library, or persistent browser storage.
- Dashboard polling is recursive `setTimeout` after request completion, preventing overlapping scheduled polls.
- User search aborts the previous request to prevent stale responses overwriting newer results.
- Dialog behavior includes Escape handling, focus trapping, and focus restoration.

## 6. Main Features

### 6.1 Implemented application features

- Single-administrator login, session restore, and logout.
- Dashboard summaries and 15-second default polling.
- HotSpot user creation, read/list/search, update, enable, disable, and delete.
- Device limits through managed `device-limit-N` RouterOS profiles.
- Traffic quotas through `limit-bytes-total`.
- Active session/device inspection and forced disconnect.
- Periodic cumulative usage samples.
- UTC daily baselines and best-available “traffic today” calculation.
- Current quota-cycle counters and lifetime totals across resets.
- Idempotent per-user usage reset with persistent audit state and read-back verification.
- Router/database divergence markers for missing RouterOS users and failed compensation.
- Responsive, accessible management UI with empty/loading/error/degraded states.
- Liveness and readiness separation.
- SQLite backup/restore and production deployment examples.

### 6.2 Deliberately absent features

- Public user registration or subscriber self-service.
- Multiple administrator roles, RBAC, MFA, SSO, or OAuth.
- Multi-router or multi-site management.
- RADIUS/User Manager integration.
- Billing, payment, vouchers, SMS, Telegram, or email workflows.
- NetFlow/IPFIX, SNMP polling, syslog collection, Prometheus, Grafana, Loki, ELK, Zabbix, or ClickHouse.
- Network topology/VLAN/firewall/queue configuration from the application.
- Automatic RouterOS configuration application.
- High availability and database replication.

## 7. Core Workflows

### 7.1 Administrator authentication

1. `AuthGate` calls `getSession()` on mount.
2. `GET /api/auth/session` verifies the HMAC-signed cookie and expiry.
3. Anonymous users submit username/password to `POST /api/auth/login`.
4. The backend records a rate-limit event, checks the configured username, and verifies the Argon2 hash.
5. On success, `create_session()` creates a signed payload containing subject, issued/expiry timestamps, and a random CSRF token.
6. The cookie is HttpOnly and SameSite=Strict; production also sets Secure.
7. The frontend stores only the returned CSRF token in module memory and attaches it to subsequent mutations.
8. A 401 response emits `auth:unauthorized`, returning the shell to the login state.

There is no server-side session table. Logout deletes the browser cookie; rotating `SESSION_SECRET` is the documented way to invalidate all sessions.

### 7.2 Create user

1. The UI validates required form fields and converts GiB input to bytes.
2. `POST /api/users` stages a local `User` and flushes uniqueness checks.
3. The backend ensures `device-limit-N` exists on RouterOS.
4. It creates `/ip hotspot user` with name, optional password, disabled state, total-byte limit, and profile.
5. It commits the local row.
6. If the database commit fails after router creation, it attempts to delete the router user. If compensation also fails, it attempts to persist an explicit sync-error row.

Passwords are sent to RouterOS but are neither stored locally nor returned.

### 7.3 Update/enable/disable user

The backend stages local changes, captures the original router record, patches RouterOS, and commits SQLite. If the local commit fails, it attempts to restore reversible router properties. A password update cannot be compensated because the old password is not readable; failed compensation is marked as a sync error.

The backend API supports username changes, but the current edit dialog disables the username field, so that capability is not exposed in the UI.

### 7.4 Delete user

The local row is marked for deletion and flushed, then the RouterOS user is deleted, then SQLite is committed. If the final commit fails, the router deletion cannot be automatically reversed; the backend retains/recovers the local record where possible and marks it as missing from the router.

### 7.5 Session inspection and disconnect

User detail combines the local record, the matching RouterOS HotSpot user, and all active HotSpot sessions whose `user` equals the username. Disconnect enumerates all matching active records and deletes each by encoded RouterOS `.id`.

### 7.6 Usage snapshots and history

1. APScheduler runs `_collect_usage_snapshot` at a configurable interval, default 300 seconds.
2. A collection key based on the UTC interval bucket provides cross-worker de-duplication.
3. A lease row allows one worker to collect while another returns without duplicating samples.
4. Router raw counters are combined with durable per-user offsets so history remains monotonically cumulative across detected router resets.
5. Samples are stored as cumulative input/output/total bytes.
6. `GET /api/users/{username}/usage-history?range=today|7d|30d` returns raw cumulative samples; the frontend plots input and output series.

The chart shows cumulative counters over time, not per-interval consumption rates.

### 7.7 Daily traffic

A UTC-midnight scheduler captures a `DailyUsageBaseline`. Dashboard daily usage subtracts that baseline from current lifetime usage. If the exact baseline is unavailable, it uses the closest prior/first sample and sets `traffic_today_complete=false`. Users created during the current UTC day are considered complete from their creation time.

### 7.8 Usage reset

1. The browser creates a UUID idempotency key.
2. The backend stores a pending `UsageReset` with pre-reset counters and prior offsets.
3. It records that an attempt is about to occur before calling RouterOS.
4. It invokes `/rest/ip/hotspot/user/reset-counters` for the resolved router `.id`.
5. It reads the user again and verifies counters decreased, or accepts an already-zero reset.
6. It advances durable offsets from the stored pre-state, adds at most one reset-linked usage sample, and marks the audit completed.
7. A retry with the same key resumes a pending operation or returns immediately for a completed operation without resetting twice.

This is the most carefully failure-aware workflow in the project.

## 8. Important Modules and Files

### 8.1 Backend entry and configuration

#### `backend/app/main.py`

- Creates the global FastAPI application and lifespan.
- Initializes the database and `MikroTikService`.
- Starts/stops APScheduler.
- Adds TrustedHost and CORS middleware.
- Implements request-body size checks and security response headers.
- Includes all API routers.

Status: **Implemented**, with multi-worker scheduler caveats described later.

#### `backend/app/config.py`

- Defines all environment configuration.
- Validates production secrets, Argon2 strength, RouterOS TLS use, and certificate verification.
- Caches settings with `lru_cache`.

Status: **Implemented**. Settings and database engine are module globals, which simplifies runtime but makes dynamic reconfiguration difficult.

#### `backend/app/security.py`

- Implements custom HMAC-SHA256 cookie sessions.
- Enforces administrator authentication and CSRF on mutating protected routes.
- Implements database-backed sliding-window event counting.

Status: **Implemented**, but this is single-admin authentication rather than general identity management.

#### `backend/app/logging_config.py`

- Recursively redacts exact sensitive mapping keys in log messages/arguments.
- Attaches filters to root/Uvicorn loggers and handlers.

Status: **Implemented but limited**. It does not scrub secrets embedded in arbitrary strings or unknown header/container types.

### 8.2 API modules

#### `backend/app/api/auth.py`

Login, session discovery, and logout. Uses generic authentication errors and Argon2 verification.

#### `backend/app/api/health.py`

- `/api/health`: process liveness only.
- `/api/readiness`: checks SQLite and RouterOS, returns 503 when either is unavailable.

#### `backend/app/api/dashboard.py`

Loads all local users, all router users, all active sessions, reconciles missing router presence, and calculates current/daily/lifetime totals.

#### `backend/app/api/users.py`

The largest and most important module. It contains request/response schemas, view composition, router-error mapping, sync-state handling, CRUD orchestration, compensation, session actions, reset orchestration, and usage-history endpoints.

Status: **Feature-complete for current scope**, but it mixes HTTP concerns, cross-system transaction logic, reconciliation, and view mapping in one 700+ line module. This is a maintainability pressure point.

### 8.3 Services

#### `backend/app/services/mikrotik.py`

- Builds a short-timeout HTTPX client for every request.
- Maps RouterOS/network failures into domain exceptions.
- Parses explicitly listed numeric and Boolean fields.
- Encapsulates HotSpot user/profile/session operations.
- Encodes RouterOS resource IDs in URL paths.

Status: **Implemented against mocked HTTP behavior; real RouterOS compatibility is unverified**.

#### `backend/app/services/usage.py`

- Calculates raw and durable lifetime counters.
- Detects counter decreases and advances offsets.
- Writes snapshots and snapshot-collection leases.
- Captures daily baselines.
- Queries range history and calculates daily usage completeness.

Status: **Implemented and tested in design**, with concurrency and long-term volume caveats.

### 8.4 Database

#### `backend/app/database/database.py`

- Creates the engine/session factory.
- Creates schema and applies three serialized SQLite migrations.
- Uses `BEGIN EXCLUSIVE` so concurrent worker startup cannot apply the same SQLite migration twice.

Status: **Implemented for SQLite**. Non-SQLite databases only receive `create_all`; there is no general migration tool.

#### Models

- `models/user.py`: local user metadata, intended policy, sync state, reset offsets, last observed raw counters.
- `models/usage.py`: usage samples, reset audit, daily baseline, and collection lease.
- `models/security.py`: rate-limit event log.

### 8.5 Frontend modules

- `components/auth-gate.tsx`: authentication state machine and login UI.
- `components/app-shell.tsx`: desktop/mobile shell and the two-route navigation.
- `components/dashboard-page.tsx`: non-overlapping polling, refresh behavior, summary cards, live table.
- `components/users-page.tsx`: search, list, editor, confirmations, notices, and detail-dialog orchestration.
- `components/user-details-dialog.tsx`: active devices, usage chart, disconnect/reset actions.
- `components/user-form-dialog.tsx`: create/edit forms and GiB conversion.
- `components/confirm-dialog.tsx` and `lib/use-dialog-focus.ts`: destructive-action confirmation and keyboard focus control.
- `services/api.ts`: all browser/backend contracts.
- `types/user.ts`: primary API view types.

`hooks/use-health.ts`, `types/health.ts`, and `components/status-card.tsx` appear to be remnants from the scaffold and are not imported by current pages.

### 8.6 Operational files

- `deploy/systemd/*.service`: hardened service examples.
- `deploy/nginx/mikrotik-hotspot.conf`: TLS and proxy example.
- `scripts/backup_sqlite.py` / `restore_sqlite.py`: integrity-checked, no-overwrite database copy tools.
- `scripts/router/read-only-discovery.rsc`: safe inspection script.
- `scripts/router/apply-hotspot.rsc` / `rollback-hotspot.rsc`: intentionally guarded and currently non-operational.
- `docs/mikrotik-hotspot-setup.md`: detailed manual router discovery/setup/test/rollback runbook.

## 9. API and Database Architecture

### 9.1 API inventory

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| GET | `/api/health` | Public | Process liveness |
| GET | `/api/readiness` | Public | Database and router readiness |
| POST | `/api/auth/login` | Public, rate-limited | Create administrator session |
| GET | `/api/auth/session` | Public | Report cookie-session state and CSRF token |
| POST | `/api/auth/logout` | Admin + CSRF | Delete session cookie |
| GET | `/api/dashboard` | Admin | Summary plus enriched users |
| POST | `/api/users` | Admin + CSRF + mutation limit | Create local/router user |
| GET | `/api/users` | Admin | Search/list enriched users |
| GET | `/api/users/{username}` | Admin | User plus active devices |
| PATCH | `/api/users/{username}` | Admin + CSRF + mutation limit | Update local/router user |
| POST | `/api/users/{username}/enable` | Admin + CSRF + mutation limit | Enable account |
| POST | `/api/users/{username}/disable` | Admin + CSRF + mutation limit | Disable account |
| POST | `/api/users/{username}/disconnect` | Admin + CSRF + mutation limit | Remove active sessions |
| DELETE | `/api/users/{username}` | Admin + CSRF + mutation limit | Delete account/history |
| POST | `/api/users/{username}/reset-usage` | Admin + CSRF + mutation limit + idempotency key | Reset counters safely |
| GET | `/api/users/{username}/usage-history` | Admin | Return cumulative samples |

### 9.2 Database schema

```mermaid
erDiagram
    USERS ||--o{ USAGE_SAMPLES : has
    USERS ||--o{ USAGE_RESETS : reset_for
    USERS ||--o{ DAILY_USAGE_BASELINES : baseline_for
    USAGE_RESETS o|--o| USAGE_SAMPLES : creates
    USAGE_COLLECTIONS o|--o{ USAGE_SAMPLES : groups

    USERS {
      int id PK
      string display_name
      string mikrotik_username UK
      bigint traffic_limit_bytes
      int device_limit
      bool active
      string sync_status
      string sync_error
      bigint usage_offset_in
      bigint usage_offset_out
      bigint last_router_bytes_in
      bigint last_router_bytes_out
      datetime created_at
      datetime updated_at
    }
    USAGE_SAMPLES {
      int id PK
      int user_id FK
      bigint bytes_in
      bigint bytes_out
      bigint total_bytes
      int usage_reset_id FK_UK
      int collection_id FK
      datetime sampled_at
    }
    USAGE_RESETS {
      int id PK
      string idempotency_key UK
      int user_id FK
      string status
      bigint pre_reset_raw_in
      bigint pre_reset_raw_out
      bigint prior_offset_in
      bigint prior_offset_out
      bigint post_reset_raw_in
      bigint post_reset_raw_out
      string error
      datetime reset_attempted_at
      datetime completed_at
    }
    DAILY_USAGE_BASELINES {
      int id PK
      int user_id FK
      date utc_day UK_with_user
      bigint total_bytes
      datetime captured_at
      bool complete
    }
    USAGE_COLLECTIONS {
      int id PK
      string collection_key UK
      string status
      string lease_owner
      datetime lease_expires_at
      datetime completed_at
    }
    RATE_LIMIT_EVENTS {
      int id PK
      string scope
      string identity
      datetime created_at
    }
```

### 9.3 Source-of-truth rules

| Data | Current authority |
| --- | --- |
| HotSpot credential | RouterOS only |
| Router user existence/session/raw counters/profile | RouterOS |
| Display name, intended limit/device count/enabled state | SQLite |
| Current-cycle usage shown per user | RouterOS raw counter |
| Lifetime usage/history/reset offsets | SQLite + RouterOS raw counter |
| Authentication session | Signed cookie, no server row |
| Mutation rate-limit history | SQLite |

The application does not fully reconcile field-level differences when RouterOS is changed outside the application. Presence is checked, but router-only users are ignored and local `active`, quota, and device-limit values are not compared to router values.

## 10. External Integrations

### 10.1 MikroTik RouterOS REST

Current REST paths include:

- `/rest/system/resource`
- `/rest/ip/hotspot/user`
- `/rest/ip/hotspot/user/{encoded-id}`
- `/rest/ip/hotspot/user/profile`
- `/rest/ip/hotspot/active`
- `/rest/ip/hotspot/active/{encoded-id}`
- `/rest/ip/hotspot/user/reset-counters`

Authentication uses HTTP Basic credentials supplied to HTTPX. Production validation requires HTTPS and certificate verification, but actual certificate trust and RouterOS REST semantics are not verified.

### 10.2 Browser/backend integration

The only public browser configuration is `NEXT_PUBLIC_API_URL`. The frontend uses cookie credentials and `cache: no-store` for every request. It stores neither passwords nor tokens in local/session storage.

### 10.3 Proposed but absent integrations

FreeRADIUS, PostgreSQL, Prometheus, Grafana, SNMP exporter, IPFIX collectors, ClickHouse, Vector/rsyslog, Loki, Zabbix, ELK/OpenSearch, MFA/identity provider, and secret-manager integrations appear only in proposed documentation, not code or deployment files.

## 11. Configuration and Deployment

### 11.1 Backend configuration groups

- Environment and docs: `ENVIRONMENT`, `DOCS_ENABLED`.
- Session/admin: secret, cookie name/TTL, username, Argon2 hash.
- Protection: login/mutation limits, rate window, request-body size, trusted hosts, CORS origins.
- RouterOS: host, username, password, port, TLS and verification flags.
- Database/frontend: database URL and frontend URL.
- Usage collection: enabled flag and interval.

The `FRONTEND_URL` setting exists but is not used by the inspected backend implementation; CORS is driven by `CORS_ORIGINS`.

### 11.2 Frontend configuration

- `NEXT_PUBLIC_API_URL` selects the backend origin.
- `NEXT_PUBLIC_DASHBOARD_POLL_INTERVAL_MS` is consumed in code but missing from `frontend/.env.example`.

### 11.3 Production process model

The example backend service starts two Uvicorn workers. Each worker initializes the database and starts its own scheduler. Snapshot collection uses a database lease to suppress duplicates. Daily baseline collection relies only on the table uniqueness check and does not have equivalent lease/error handling.

### 11.4 Database migrations

There are three hand-written SQLite migrations:

1. add sync and usage-offset fields to `users`;
2. connect reset audit to usage samples and add a partial unique index;
3. connect collection leases to usage samples and add a partial unique index.

Migrations execute under one exclusive SQLite transaction. There is no Alembic history, downgrade path, or production migration framework for PostgreSQL/other databases.

### 11.5 Backup and rollback

Database scripts verify source and destination using `PRAGMA integrity_check`, use SQLite's online backup API, write through a temporary file, and refuse overwrite. Router recovery is documented separately and emphasizes backup, Safe Mode, targeted rollback, and avoiding guessed topology.

## 12. Current Implementation Status

### 12.1 Fully implemented in repository code

- FastAPI/Next.js application structure.
- Single-admin authentication and cookie/CSRF flow.
- User CRUD and status actions.
- RouterOS REST abstraction and error mapping.
- Traffic and device-limit mapping.
- Active-session display/disconnect.
- Dashboard and usage-history UI.
- Snapshot scheduling and collection lease.
- Reset audit/idempotency/offset logic.
- Security headers, trusted hosts, CORS, request-size checks, and basic rate limiting.
- Deployment examples and SQLite backup/restore scripts.
- Automated test source covering major backend and frontend behaviors.

“Fully implemented” here means code exists for the current scope, not that it has been verified against production RouterOS.

### 12.2 Partially implemented

- **Router/database synchronization:** missing router users and certain compensation failures are detected; arbitrary external changes and router-only users are not reconciled.
- **Auditability:** resets have durable audit rows; other sensitive mutations have no domain audit log.
- **Health UI:** backend readiness exists, but the current shell shows a hard-coded green connection dot. The older health hook/type does not match the current liveness payload.
- **Database portability:** SQLAlchemy models are generic, but migrations and operational tools are SQLite-specific.
- **Production readiness:** hardening artifacts exist, but real deployment, certificate trust, firewall restrictions, dependency audits, and restore drills are unverified.
- **Usage semantics:** cumulative sampling and incomplete-day labeling are handled, but billing-grade accounting is not provided.

### 12.3 Planned but not implemented

- Actual RouterOS discovery and HotSpot deployment.
- The comprehensive monitoring architecture described in `docs/project-architecture-audit.md`.
- Central AAA/RADIUS accounting, flow collection, SNMP metrics, remote logs, and Grafana dashboards.
- VLAN/firewall/queue policy deployment from the new architecture plan.

### 12.4 Deprecated or unused candidates

- `frontend/hooks/use-health.ts`
- `frontend/types/health.ts`
- `frontend/components/status-card.tsx`
- `Settings.frontend_url`

These are not necessarily safe to delete without a requested cleanup, but no current production page imports them.

### 12.5 Potentially broken or unverified

- Real RouterOS calls, permissions, response shapes, and command semantics.
- Exact HotSpot topology and client behavior.
- Automated test/lint/typecheck/build status in the current environment.
- SQLite foreign-key cascade behavior, because no connection hook enables `PRAGMA foreign_keys=ON`.
- Multi-worker UTC-midnight baseline race behavior.
- Health hook contract if it is reintroduced.

## 13. Known Issues and Technical Debt

### 13.1 Critical blockers

#### K1. Real router and topology are not discovered

**Verified:** `docs/router/discovery.md` is entirely pending; router reachability previously failed; no RouterOS command was applied. Tests use fakes/mocked HTTP.

**Impact:** Production mutation could target the wrong interface/service, fail because of version/permission differences, or lock out management. No production claim is valid until the Phase 1 gate is completed.

#### K2. Verification toolchain was unavailable during this analysis

`pytest`, Node, and `npm` were not installed and no `.venv` or `node_modules` existed. Backend tests, frontend tests, lint, typecheck, build, and dependency audit were therefore not run. Python AST parsing succeeded for 31 files.

**Impact:** The current commit's green status cannot be independently confirmed from this environment.

### 13.2 High-priority engineering risks

#### H1. SQLite foreign keys are declared but not explicitly enabled

SQLAlchemy models rely on `ON DELETE CASCADE`/`SET NULL`, but `backend/app/database/database.py` does not enable SQLite `PRAGMA foreign_keys=ON`. SQLite disables enforcement by default per connection. The ORM relationship explicitly cascades only `User.usage_samples`; reset audits and daily baselines have no corresponding ORM cascade relationship.

**Impact:** Deleting a user may leave orphaned `usage_resets` and `daily_usage_baselines`, undermining data integrity and the UI statement that stored history is permanently removed.

#### H2. Two backend workers run two midnight jobs without a collection lease

Snapshot jobs use `UsageCollection` leases. `capture_daily_baselines()` does a read-then-insert against a unique `(user_id, utc_day)` constraint but does not catch `IntegrityError`. `_capture_daily_usage_baselines()` catches only `RouterError`.

**Impact:** A real race at UTC midnight can cause one worker's job to fail and log an APScheduler exception. One baseline will probably survive, but operational noise and transaction behavior are not controlled or tested.

#### H3. Sensitive-action audit is incomplete

Create, update, enable/disable, disconnect, and delete have no durable domain audit record. `RateLimitEvent` only records scope, client identity, and time and is periodically deleted. Reset has a proper audit model.

**Impact:** Production incident reconstruction and accountability do not meet the stated deployment/architecture expectations.

#### H4. Router drift reconciliation is presence-only

`_reconcile_router_presence()` detects only local users missing on RouterOS. It does not detect router-only users or compare disabled state, quota, or profile with local intended values.

**Impact:** UI can report an account active/limited one way while RouterOS enforces something else after out-of-band changes.

#### H5. The application becomes operationally unavailable when RouterOS is down

Dashboard and user-list/detail routes synchronously require successful RouterOS calls. They return 503/502 rather than serving local data with a degraded status.

**Impact:** Operators cannot inspect historical/local state during router outages—the exact time that diagnostic access may be most valuable.

### 13.3 Medium-priority issues

#### M1. Scalability is linear and chatty

Every dashboard poll loads all local users, all router users, and all active sessions. `get_user()` itself lists every router user. Mutations frequently perform multiple full-list requests. There is no pagination or caching.

**Impact:** Request time and router load grow with account/session count. The default 15-second dashboard poll multiplies this cost per active administrator tab.

#### M2. Usage history grows indefinitely

Snapshots default to every five minutes and no retention/downsampling job exists. Rate-limit cleanup occurs only during new rate-limited requests. Collection rows and historical samples have no pruning policy.

**Impact:** SQLite size, query cost, backup duration, and chart payloads grow continuously.

#### M3. The chart plots cumulative counters rather than interval usage

The API returns cumulative lifetime input/output values and the Recharts areas plot those values directly.

**Impact:** “Usage over time” shows a monotonic total, not traffic rate or consumption per interval. This may be acceptable, but the visualization semantics should be explicit.

#### M4. Legacy frontend health contract is inconsistent

`types/health.ts` requires `{status, mikrotik}` and `use-health.ts` calls `/api/health`, but the endpoint returns only `{status:"ok"}`. The hook is currently unused. The visible shell connection dot is always green and does not query readiness.

**Impact:** Reusing the hook would produce a runtime/typing semantic mismatch; current UI can imply router health without evidence.

#### M5. Rate limiting and audit share request transactions inconsistently

Sensitive mutation rate-limit events are added with `commit=False` and depend on the route's later commit. Router or database failure paths often roll back the event.

**Impact:** Repeated failed mutations may not count reliably toward the intended sensitive-operation limit.

#### M6. Hand-written migration system has limited evolution support

There is no downgrade, checksum, branch handling, or non-SQLite upgrade behavior. `create_all` is not a replacement for schema migration on an existing non-SQLite database.

#### M7. Backend dependency versions are not locked

Broad ranges permit different deployments to resolve different versions. Frontend is locked, backend is not.

#### M8. Router profile creation has a concurrency race

`ensure_device_limit_profile()` lists then creates without treating an intervening duplicate/conflict as success.

**Impact:** Simultaneous creation for the same new device count can yield a 409 even though the desired profile exists.

### 13.4 Lower-priority maintainability and UX debt

- `api/users.py` combines too many responsibilities and is difficult to reason about safely.
- There is no structured correlation/request ID or domain event logging.
- Error logs are intentionally generic, which protects secrets but reduces diagnostics.
- `NEXT_PUBLIC_DASHBOARD_POLL_INTERVAL_MS` is undocumented in the frontend environment example.
- The UI cannot set a zero/unlimited traffic limit because the numeric form minimum is `0.1`, while the backend permits zero.
- The API supports username rename, but the UI disables it.
- There is no explicit RouterOS-specific username validation beyond length/non-empty.
- The custom session token has no per-session server revocation, rotation, or session inventory.
- Logging redaction recognizes exact sensitive keys but is not a general secret scanner.
- No code coverage threshold or CI enforcement is present.

## 14. Recent Development Direction

### 14.1 Git history

The repository has only two commits:

1. `6cfbcb7` — `chore: capture initial project scaffold` (2026-09-20): basic FastAPI/Next.js skeleton, health endpoint, initial RouterOS scaffolding, and HotSpot setup documentation.
2. `4771ba9` — `first commit after Hermes` (2026-10-03): one large change adding authentication, CRUD, usage/reset logic, tests, polished UI, deployment, security, backup/restore, and execution prompts.

Because the second commit bundles most implementation work, Git history cannot reliably reveal incremental design decisions or regression points.

### 14.2 Most likely active direction

**Verified:** The most recent committed direction was completing the original 10-phase HotSpot Manager scope and production hardening.

**Inferred from the untracked architecture document and prior task context:** The owner is now considering expanding the product into a broader network monitoring/accounting system. That would be a significant scope transition and should begin with real discovery and architecture decisions, not immediate integration work.

## 15. Recommended Next Steps

### Priority 0 — Establish a trustworthy baseline

1. Provision the documented Python and Node toolchains without changing dependency versions.
2. Run backend tests, frontend tests, typecheck, lint, production build, Python package consistency, and JavaScript dependency audit.
3. Record exact pass/fail output and fix only after explicit authorization.
4. Add CI once the baseline is green so future status is reproducible.

### Priority 1 — Complete safe RouterOS discovery

1. Use the read-only discovery script through a trusted management path.
2. Complete `docs/router/discovery.md` with sanitized facts.
3. Create/download a text export and encrypted backup; verify recovery access.
4. Confirm RouterOS version, REST HTTPS/certificate trust, exact API permissions, HotSpot configuration, quotas, profiles, and reset endpoint behavior.
5. Test with one disposable user and one client before any broader rollout.

This is the main external blocker.

### Priority 2 — Resolve high-risk data and concurrency issues

1. Enable/test SQLite foreign-key enforcement and specify deletion retention semantics.
2. Make daily baseline creation lease-based or conflict-safe across workers.
3. Add durable audit records for all sensitive mutations.
4. Add field-level reconciliation and a safe operator repair workflow.
5. Decide whether degraded read-only pages should remain usable when RouterOS is offline.

### Priority 3 — Define operational scale and retention

1. Measure expected users, active sessions, polling tabs, snapshot frequency, and storage growth.
2. Add pagination/batching/caching appropriate to that scale.
3. Define snapshot retention and downsampling.
4. Add scheduler/data-age/backup-age visibility and alerts.

### Priority 4 — Decide product direction before adding monitoring infrastructure

Choose one of two paths:

- **Path A: finish and deploy the focused HotSpot Manager.** Preserve SQLite/single-router simplicity, close the risks above, and validate production operations.
- **Path B: evolve into the comprehensive monitoring platform.** Approve RADIUS as identity/accounting authority, choose Prometheus or Zabbix, choose flow/log stores, define VLANs/privacy/retention, and plan a staged migration. Do not bolt high-volume IPFIX or general metrics onto the current SQLite schema.

### Architectural decisions worth preserving

- Browser never communicates with RouterOS directly.
- Router secrets stay backend-only.
- Production refuses insecure RouterOS transport and weak secrets.
- Liveness remains independent from external dependencies; readiness reports them.
- Dangerous router changes require discovery, backup, read-back, and targeted rollback.
- Reset operations use durable idempotency and pre/post state.
- Cross-system failures do not report false success.
- Usage completeness/degradation is explicit rather than silently overstated.
- Dashboard polling does not overlap requests.

## 16. Open Questions

Only the project owner or real environment can answer these:

1. What MikroTik model and RouterOS version are deployed, and is it a lab or production router?
2. What is the verified WAN/LAN/bridge/VLAN/HotSpot topology?
3. Is a valid RouterOS HTTPS certificate already trusted by the backend host?
4. How many accounts, concurrent sessions, routers/sites, and peak throughput must the system support?
5. Is zero traffic limit intended to mean unlimited, and should the UI expose it?
6. Should user deletion erase reset/accounting audit records, or retain/pseudonymize them for compliance?
7. Should the management UI remain usable in read-only degraded mode when RouterOS is offline?
8. Are external RouterOS changes allowed, or must this application become the sole writer?
9. Is the new comprehensive monitoring architecture approved, or is it still a proposal?
10. If expansion is approved, is RADIUS acceptable as the authoritative identity/accounting source?
11. What retention, privacy, and legal requirements apply to per-user destinations, sessions, MAC/IP data, and logs?
12. Is deployment still single-host/two-worker systemd, or is high availability now required?

## 17. Glossary of Project-Specific Concepts

**Active device**  
A RouterOS `/ip hotspot active` session associated with a managed username. One user may have multiple active devices up to the profile's `shared-users` setting.

**Current-cycle usage**  
The current RouterOS HotSpot user `bytes-in + bytes-out` values. These return to zero when router counters are reset.

**Daily baseline**  
A lifetime-total checkpoint captured at UTC midnight. Dashboard daily traffic subtracts it from current lifetime totals.

**Device-limit profile**  
A RouterOS HotSpot user profile named `device-limit-N`, created by the application with `shared-users=N`.

**HotSpot user**  
An account under RouterOS `/ip hotspot user`, distinct from a RouterOS administrative `/user` account.

**Lifetime counters**  
Durable local offsets plus current RouterOS raw counters. They preserve historical totals across reset cycles.

**Managed user**  
A local SQLite `User` expected to have a same-name RouterOS HotSpot user.

**Reset audit**  
A durable `UsageReset` row storing idempotency key, pre/post raw counters, prior offsets, attempt/completion times, status, and error.

**Router `.id`**  
RouterOS's internal resource identifier, resolved before patch/delete/reset actions and URL-encoded when placed in REST paths.

**Snapshot collection lease**  
A `UsageCollection` row keyed by time bucket that ensures at most one backend worker writes samples for that scheduled interval.

**Sync degradation**  
A recorded condition where local and RouterOS state cannot be assumed consistent, currently most often a missing router user or failed compensation.

**Traffic limit**  
The local `traffic_limit_bytes` mirrored to RouterOS `limit-bytes-total` for a HotSpot user.

## Appendix A — Verification Record

### Performed

- Inspected all architecture-critical backend, frontend, deployment, script, documentation, configuration, and test files.
- Inspected repository inventory, branch, status, two-commit history, and commit statistics.
- Searched for TODO/FIXME/placeholder/unfinished markers and cross-component references.
- Enumerated API routes, configuration reads, model relationships, and external calls.
- Parsed all 31 Python files with `ast.parse` under `PYTHONDONTWRITEBYTECODE=1`; all parsed successfully.
- Ran `git diff --check`; no whitespace errors were reported.

### Not performed

- Backend pytest suite: `pytest` command unavailable.
- Frontend tests/typecheck/lint/build: Node and `npm` unavailable.
- Dependency installation/update: prohibited by the discovery request.
- Dependency vulnerability audit: toolchain unavailable.
- Real RouterOS connection or command: unsafe and topology/credentials unavailable.
- Browser/manual responsive test: frontend runtime unavailable.
- Database mutation or backup test during this analysis: not necessary for discovery and test runner unavailable.

### Working-tree note

At analysis start, `docs/project-architecture-audit.md` was already untracked. The only file intentionally created by this investigation is `PROJECT_CONTEXT.md`.

