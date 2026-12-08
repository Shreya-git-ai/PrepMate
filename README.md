# PrepMate

PrepMate turns PDFs into searchable study material, grounded Q&A, topic quizzes, revision notes, and mastery tracking. Retrieval is scoped to the authenticated user and can be narrowed to a document or topic.

## Architecture

- FastAPI and PostgreSQL store accounts, documents, topics, chats, quizzes, attempts, rate counters, and mastery history.
- Alembic manages schema migrations; the app does not create tables at startup.
- ChromaDB is the local vector store; Neon Postgres with pgvector is the persistent production vector store.
- FastEmbed (ONNX) and PyPDF handle embeddings and extraction; Groq generates answers, quizzes, revision notes, and topic taxonomies.
- React and TanStack Router provide the authenticated frontend.

```mermaid
flowchart LR
  Browser[Vercel React app] -->|HTTPS, CORS| API[Render FastAPI, one worker]
  API --> Neon[(Neon Postgres + pgvector)]
  API --> Embed[FastEmbed ONNX, 384D]
  API --> Groq[Groq generation API]
```

## Features

- User-scoped PDF ingestion, grounded Q&A, quizzes, revision notes, and mastery tracking.
- 384-dimensional normalized MiniLM embeddings with cosine similarity in both vector backends.
- Local Chroma workflow and hosted Neon pgvector workflow.
- Sample notes demo, upload limits, rate limits, readiness checks, and lazy model warm-up.

## Windows quickstart

Requirements: Windows, PowerShell, Python 3.12, Node.js, npm, and PostgreSQL listening on `localhost:5432`.

From PowerShell at the repository root, run:

```powershell
.\scripts\dev_setup.ps1
```

The script creates and activates ` .\venv`, installs local/test dependencies from `requirements-dev.txt`, creates `.env` from `.env.example` only when `.env` is missing, checks the configured PostgreSQL connection, and applies migrations. It never prints database credentials. Set `DATABASE_URL`, a long random `SECRET_KEY`, and `GROQ_API_KEY` in `.env` before starting the app. Do not replace an existing `.env` with the example.

If the setup script reports a database login, missing database, or server error, fix `DATABASE_URL` and rerun it. Use the password configured for your local `postgres` role; do not guess or use the example password. If it contains URL-reserved characters, percent-encode them in the connection URL.

Start the backend in one PowerShell window:

```powershell
.\venv\Scripts\python.exe -m uvicorn api.app:app --reload --port 8000
```

Start the frontend in another:

```powershell
cd Frontend
npm ci
npm run dev
```

In this workstation check, `npm run dev` selected port `8080`; the API CORS list allows localhost and 127.0.0.1 origins on both ports 5173 and 8080. If Vite prints another port, add that origin to `api/app.py` or set the Vite server port to an allowed origin. The frontend API URL defaults to `http://127.0.0.1:8000`; set `VITE_API_BASE_URL` in `Frontend/.env.local` only when the backend runs elsewhere. API docs are at `http://127.0.0.1:8000/docs`.

### Troubleshooting

- **Upload fails with invalid API key:** set `GROQ_API_KEY` in the project-root `.env` to a valid Groq API key, then stop and restart Uvicorn so it loads the updated environment. The API health endpoint reports whether the key is configured, missing, or invalid without exposing it.

- **Signup error:** read the displayed HTTP status and backend detail. `Cannot reach the server at ...` means the browser cannot reach the API; start Uvicorn and confirm the URL. HTTP 503 with a database message means PostgreSQL login, database, or server configuration needs attention.
- **Uvicorn says `No module named numpy`:** install into this project's Python 3.12 venv with `& .\venv\Scripts\python.exe -m pip install -r requirements.txt`, then run Uvicorn with that same interpreter. `bcrypt==4.0.1` is pinned for compatibility with `passlib==1.7.4`.
- **Postgres password authentication fails:** edit only the password in `DATABASE_URL` in `.env` to match the password configured for your local `postgres` role. Run `python scripts/check_db.py` to diagnose without displaying the password.
- **Database `prepmate` does not exist:** create it in PostgreSQL (`createdb prepmate` or `CREATE DATABASE prepmate;`), ensure `DATABASE_URL` names `prepmate`, and rerun setup to apply migrations.
- **CORS or connection errors in the frontend:** leave the API on port 8000 and use an allowed Vite origin (5173 or 8080), or add the actual origin to `api/app.py`. Set `VITE_API_BASE_URL` in `Frontend/.env.local` if the API runs elsewhere. Restart both processes after changing these values.

## Environment variables

| Variable | Purpose | Default/example |
| --- | --- | --- |
| `DATABASE_URL` | PostgreSQL connection URL | `postgresql://postgres:<password>@localhost:5432/prepmate` |
| `ALEMBIC_DATABASE_URL` | Direct database URL used only for migrations | Falls back to `DATABASE_URL` |
| `ENV` | Enables production startup checks | `development` |
| `SECRET_KEY` | JWT signing secret | Replace with a long random value |
| `ALGORITHM` | JWT signing algorithm | `HS256` |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Access token lifetime | `30` |
| `GROQ_API_KEY` | Groq API credential | Required for generated content |
| `GROQ_QNA_MODEL` | Q&A model | `llama-3.3-70b-versatile` |
| `GROQ_QUIZ_MODEL` | Quiz model | `llama-3.3-70b-versatile` |
| `GROQ_REVISION_MODEL` | Revision note model | `llama-3.3-70b-versatile` |
| `GROQ_TAXONOMY_MODEL` | Topic taxonomy model | `llama-3.3-70b-versatile` |
| `ASK_MIN_SIMILARITY` | Minimum cosine similarity for Q&A when more than five scoped chunks exist | `0.30` |
| `ASK_MAX_TOKENS` | Maximum generated answer length | `1200` |
| `ASK_DEBUG` | Log query, scope, retrieved IDs/similarities, and decision (never chunk text) | `0` |
| `MAX_PDF_MB` | PDF upload size limit | `5` |
| `MAX_PDF_PAGES` | PDF page limit | `40` |
| `VECTOR_BACKEND` | `chroma` or `pgvector` | `chroma` |
| `EMBEDDING_BACKEND` | `fastembed` or dev-only `sentence_transformers` | `fastembed` |
| `CORS_ORIGINS` | Comma-separated exact browser origins | Local Vite origin |
| `VITE_API_BASE_URL` | Public API URL used by the Vercel frontend | Set in Vercel |
| `GROQ_DAILY_CAP` | Shared daily generation cap | `500` |
| `LOGIN_PER_MIN_IP` / `SIGNUP_PER_HOUR_IP` | Auth limits per forwarded client IP | `5` / `3` |
| `UPLOADS_PER_HOUR_USER` / `ASK_PER_MIN_USER` / `QUIZ_PER_HOUR_USER` | User action limits | `3` / `10` / `5` |

## Tests and checks

Backend tests use a temporary SQLite database and mock external model calls:

```powershell
$env:DATABASE_URL = "sqlite:///./test.db"
$env:SECRET_KEY = "test"
$env:GROQ_API_KEY = "dummy"
.\venv\Scripts\python.exe -m pytest -q
Remove-Item .\test.db -ErrorAction SilentlyContinue
```

Frontend checks:

```powershell
cd Frontend
npm ci
npm run lint
npm run build
```

GitHub Actions runs the backend suite and frontend lint/type checks on pushes and pull requests.

### Evaluation

Run `python scripts/eval.py` with a configured database, Groq key, and indexed sample documents. The script prints an `ASK` section with retrieval metrics per evaluation case and a `QUIZ` section with validation counts to stdout.

For hosted deployment, follow [DEPLOY.md](DEPLOY.md). Apply schema changes separately with `alembic upgrade head` using `ALEMBIC_DATABASE_URL`; the API never runs migrations on startup.
### Rebuilding the Q&A index

New Chroma collections use cosine distance (`hnsw:space=cosine`), and Q&A similarity is `1 - distance`. Existing collections cannot change their distance metric in place. `python scripts/reindex_chroma.py` reports existing, legacy, and rebuildable chunk counts without changing data. Review those counts, then run `python scripts/reindex_chroma.py --apply` to rebuild from stored PDFs and Postgres topics. This re-embeds all eligible PDFs and removes legacy chunks that lack ownership metadata. Use `python scripts/calibrate_ask.py` to inspect best cosine scores for representative questions on an owned processed library before adjusting `ASK_MIN_SIMILARITY`.

## Uploaded course PDFs

PDF files under `data/raw/` are ignored by Git. Before sharing course PDFs with others, confirm you have permission to redistribute them.

<!-- LOVABLE:BEGIN -->
> [!IMPORTANT]
> This project is connected to [Lovable](https://lovable.dev). Avoid rewriting
> published git history — force pushing, rebasing, amending, or squashing commits
> already pushed may lose project history in Lovable.
>
> Commits pushed to the connected branch sync back to Lovable, so keep it working.
<!-- LOVABLE:END -->
