# Excelerate Backend

REST API for the Excelerate CAIE A Level exam-practice platform. Deployable independently on Vercel. Uses LibSQL (local file DB or Turso in production).

## Tech stack

- Node.js (ESM) + [Hono](https://hono.dev)
- [Drizzle ORM](https://orm.drizzle.team) + [@libsql/client](https://docs.turso.tech)
- JWT auth (`jose`) + `bcryptjs`
- Zod validation

**Included now:** Past-paper RAG (hybrid BM25 + optional dense) via a Python FastAPI sidecar. Node proxies `/api/rag/*`.

**Still deferred:** OCR and LLM study-coach. Coach replies remain rule-based. Attempt marking uses the question’s prebaked mark scheme.

## Folder structure

```text
excelerate-backend/
├── api/index.js          # Vercel serverless entry
├── pastpaper_rag/        # Imported RAG architecture (+ FastAPI server.py)
│   ├── data/             # Junction → ../pastpaper_rag/data (indexes, not copied)
│   ├── rag/ ingest/ …
│   └── server.py         # RAG HTTP service (:8790)
├── src/
│   ├── index.js          # Local server
│   ├── app.js            # Hono app
│   ├── db/               # schema, migrate, seed
│   ├── lib/              # auth helpers, responses
│   ├── middleware/       # cors, auth, errors
│   └── routes/           # REST modules (incl. rag.js proxy)
├── .env.example
├── vercel.json
└── README.md
```

## Prerequisites

- Node.js 18+
- Python 3.10+ (for RAG sidecar). Prefer the existing venv at `../pastpaper_rag/.venv`
- Frontend repo at `../frontend` (needed for `db:seed`, which reads `src/data.js`)
- Indexed past-paper data under Desktop `pastpaper_rag/data` (linked via junction)

## Local setup

```powershell
cd c:\Users\hp\Desktop\excelerate-backend
copy .env.example .env
npm install
npm run db:reset
npm run rag:install   # once — uses Desktop .venv when present
# terminal 1
npm run rag:dev
# terminal 2
npm run dev
```

API: `http://127.0.0.1:8787`  
RAG sidecar: `http://127.0.0.1:8790`

### Demo accounts

| Email | Password | Role |
|-------|----------|------|
| `student@excelerate.app` | `password123` | student |
| `teacher@excelerate.app` | `password123` | teacher |
| `reviewer@excelerate.app` | `password123` | reviewer |

### Environment profiles

`.env` is the file dotenv loads. Profiles are provided:

| File | Use |
|------|-----|
| `.env.dev` | Local LibSQL, localhost CORS, RAG sidecar on `:8790` |
| `.env.prod` | Turso/Vercel placeholders (DB URL, token, JWT secret, origins) |
| `.env.test` | Isolated `test.db` on port `8788` |
| `.env.example` | Tracked template |

Copy the profile you want onto `.env`. `.env.*` is gitignored; `.env.example` is
tracked. The RAG sidecar has matching profiles in `pastpaper_rag/.env*`.

### RAG retrieval trial

`pastpaper_rag/RESULTS.md` documents a four-paper trial: 108 parsed parts, hybrid
BM25 + dense retrieval, per-query metrics (part-level hit@3 0.89 for CS, 1.00 for
physics), example queries and the parser fixes made along the way. Start the
sidecar with `npm run rag:dev`; the API proxies it under `/api/rag/*`.

## Environment variables

| Variable | Required | Description |
|----------|----------|-------------|
| `PORT` | no | Local port (default `8787`) |
| `DATABASE_URL` | yes | `file:local.db` locally, or `libsql://…` on Turso |
| `TURSO_AUTH_TOKEN` | prod | Turso token when using remote LibSQL |
| `JWT_SECRET` | yes | Long random secret for JWTs |
| `CORS_ORIGINS` | yes | Comma-separated allowed origins |
| `NODE_ENV` | no | `development` / `production` |
| `RAG_SERVICE_URL` | no | Python RAG base URL (default `http://127.0.0.1:8790`) |
| `RAG_TIMEOUT_MS` | no | Proxy timeout for RAG calls (default `60000`) |
| `GROQ_API_KEY` | RAG LLM | Groq key for query expansion / generation (preferred) |
| `LLM_PROVIDER` | no | `groq` / `gemini` / `auto` (default auto) |
| `LLM_MODEL` | no | Default `qwen/qwen3.8-27b` when using Groq |

## API overview

All JSON responses: `{ "ok": true, "data": … }` or `{ "ok": false, "error": "…" }`.

Auth header: `Authorization: Bearer <token>`

| Method | Path | Auth | Purpose |
|--------|------|------|---------|
| GET | `/api/health` | — | Health check |
| POST | `/api/auth/register` | — | Register student/teacher |
| POST | `/api/auth/login` | — | Login → token + user |
| GET | `/api/auth/me` | yes | Current user |
| PATCH | `/api/auth/me` | yes | Update name/email |
| GET | `/api/bootstrap` | optional | Full frontend-shaped payload |
| GET | `/api/subjects` | — | Subjects + topics |
| GET | `/api/questions` | — | Question list (filters) |
| GET | `/api/questions/:id` | — | One question |
| GET | `/api/questions/:id/stats` | — | Appearance stats |
| GET | `/api/questions/:id/discussion` | — | Discussion thread |
| POST | `/api/questions/:id/discussion` | yes | Add comment |
| GET | `/api/attempts` | yes | User attempts |
| POST | `/api/attempts` | yes | Submit attempt (canned marks) |
| GET | `/api/progress` | yes | Topic progress |
| GET | `/api/community` | optional | Community feed |
| POST | `/api/community` | yes | Post solution |
| POST | `/api/community/:id/like` | yes | Toggle like |
| POST | `/api/community/:id/comments` | yes | Comment / reply |
| GET | `/api/notes` | — | Teacher notes |
| POST | `/api/notes` | teacher | Create note |
| GET | `/api/notifications` | yes | Role notifications |
| POST | `/api/notifications/read-all` | yes | Mark all read |
| GET | `/api/classes` | yes | Classes |
| POST | `/api/classes` | teacher | Create class |
| GET | `/api/classes/:id` | yes | Class detail |
| POST | `/api/classes/:id/share` | teacher | Share note/questions (persisted) |
| GET | `/api/reviews` | reviewer | Review queue |
| PATCH | `/api/reviews/:id` | reviewer | Approve / reject / edit |
| GET | `/api/coach/messages` | yes | Coach history |
| POST | `/api/coach/messages` | yes | Send message (canned reply) |
| GET | `/api/rag/health` | — | RAG sidecar health (proxied) |
| GET | `/api/rag/subjects` | — | Indexed subjects |
| GET | `/api/rag/search?q=&subject=&top=&dense=` | — | Quick search |
| POST | `/api/rag/search` | — | Full search body (filters, dense/rerank flags) |

### RAG notes

- Architecture lives in `pastpaper_rag/` (copied from Desktop). Heavy `data/` stays on Desktop via a directory junction — do not copy ~700MB indexes into git.
- Past papers + leaf records + dense vectors are already in that data tree:
  - `data/cs/out/records.jsonl` + `embeddings.npy` (~3k parts)
  - `data/physics/out/records.jsonl` + `embeddings.npy` (~8.8k parts)
- Search defaults to **hybrid BM25 + dense** (`use_dense: true`). Needs `fastembed` (or sentence-transformers) in the RAG venv for query encoding; vectors themselves are prebuilt — do not re-embed unless regenerating the index.
- Optional LLM query expansion uses Groq when `GROQ_API_KEY` is set (`use_llm_expand: true`).
- OCR + full LLM study-coach UI still deferred.

## Vercel deployment

1. Create a new GitHub repo and push this folder:
   ```powershell
   cd c:\Users\hp\Desktop\excelerate-backend
   git init
   git add .
   git commit -m "Initial Excelerate backend"
   gh repo create excelerate-backend --private --source=. --remote=origin --push
   ```
2. In [Vercel](https://vercel.com): **Add New Project** → import the repo.
3. Create a free [Turso](https://turso.tech) database (or use any LibSQL URL).
4. Set Vercel env vars: `DATABASE_URL`, `TURSO_AUTH_TOKEN`, `JWT_SECRET`, `CORS_ORIGINS` (include your GitHub Pages origin).
5. Deploy. Note the URL, e.g. `https://excelerate-backend.vercel.app`.
6. Run migrations/seed once against production (from your machine with prod env):
   ```powershell
   $env:DATABASE_URL="libsql://…"
   $env:TURSO_AUTH_TOKEN="…"
   npm run db:reset
   ```
7. Point the frontend at the API URL (see frontend README / `API_BASE` config).

## Frontend connection

Local frontend (`python -m http.server 8765`) should call:

```text
http://127.0.0.1:8787
```

Production GitHub Pages should call your Vercel URL. Keep CORS origins updated.
