# MikroTik HotSpot Manager

Phase 0 provides the FastAPI/SQLite backend foundation, a minimal Next.js frontend, and a safe MikroTik RouterOS REST connectivity check.

## Requirements

- Python 3.11+
- Node.js 20.9+
- A RouterOS account permitted to read `/rest/system/resource`

## Backend

```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload
```

On Windows PowerShell, activate the environment with `.venv\Scripts\Activate.ps1`.

Edit `backend/.env` with the router address and the dedicated API account credentials. Keep that file private.

## Frontend

```bash
cd frontend
npm install
cp .env.example .env.local
npm run dev
```

## Local URLs

- Frontend: http://localhost:3000
- Backend: http://localhost:8000
- Health: http://localhost:8000/api/health
- Swagger: http://localhost:8000/docs

If the router is unavailable, the health endpoint remains healthy and reports `"mikrotik": "disconnected"`.

## MikroTik HotSpot Setup

The backup-first Phase 1 RouterOS setup and verification procedure is documented in [docs/mikrotik-hotspot-setup.md](docs/mikrotik-hotspot-setup.md). Do not apply it until the router topology and recovery path have been verified.
