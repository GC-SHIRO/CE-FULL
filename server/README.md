# CompoundEye Server

FastAPI + LangGraph backend for the CompoundEye Expo app. Holds the DeepSeek API key,
runs a single-node chat graph, streams tokens to the client over SSE, and persists
users / conversations / messages in SQLite.

## Setup

```bash
cd server
python -m venv .venv
.venv\Scripts\activate           # windows
# source .venv/bin/activate      # mac/linux
pip install -r requirements.txt
copy .env.example .env           # then edit DEEPSEEK_API_KEY
```

## Run

```bash
uvicorn compoundeye_server.main:app --reload --host 0.0.0.0 --port 8000 --app-dir src
```

Then `GET http://localhost:8000/health` should return `{"status":"ok"}`.

A dev `root` / `123` admin user is seeded automatically on first boot.

## Notes

- DB: `server/dev.db` (SQLite). Schema is created via `Base.metadata.create_all()` on
  startup. For production, swap in Alembic migrations and Postgres.
- Streaming chat endpoint: `POST /api/conversations/:id/messages/stream` (SSE).
