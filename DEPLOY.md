# Render + Neon + Vercel deployment

## Neon

1. Create a Neon project and database. Enable the `vector` extension (the migration also runs `CREATE EXTENSION IF NOT EXISTS vector`).
2. Copy the **pooled** connection string for the Render app and the **direct** connection string for migration commands. Keep both private.

## Render API

1. Create a Render **Web Service** from this repository, runtime **Python**.
2. Set the root directory to the repository root.
3. Set **Build Command** to `pip install -r requirements.txt`.
4. Set **Start Command** to `uvicorn api.app:app --host 0.0.0.0 --port $PORT --workers 1`.
5. Set these environment variables:

| Key | Value |
| --- | --- |
| `ENV` | `production` |
| `DATABASE_URL` | Neon pooled URL (`postgresql://...`) |
| `ALEMBIC_DATABASE_URL` | Neon direct URL (`postgresql://...`) |
| `SECRET_KEY` | Long random secret, not the example value |
| `GROQ_API_KEY` | Your Groq API key |
| `VECTOR_BACKEND` | `pgvector` |
| `EMBEDDING_BACKEND` | `fastembed` |
| `MAX_PDF_MB` | `5` |
| `MAX_PDF_PAGES` | `40` |
| `CORS_ORIGINS` | Your exact Vercel origin, e.g. `https://prepmate.vercel.app` |
| `GROQ_DAILY_CAP` | `500` (optional override) |

Set the Render Web Service **Health Check Path** to `/ready`. Readiness fails closed when PostgreSQL is behind the checked-in migration head or pgvector is missing/incompatible.

Run migrations as a separate deploy/release step or one-off Render Shell command, never from the web service startup:

```sh
ALEMBIC_DATABASE_URL="$ALEMBIC_DATABASE_URL" alembic upgrade head
```

For a one-time vector migration from an existing local Chroma collection, configure `DATABASE_URL` to Neon, run the migration above, then run `python scripts/migrate_chroma_to_pgvector.py` from a machine that has access to the existing `./vectorstore` directory. The script is idempotent and reports source/target counts.

Render free instances sleep while idle. The first request can take around 30 seconds; `/health` responds without touching the database or model, while `/ready` checks Postgres. The frontend calls `/health` on initial load and displays a wake-up note for slow starts.

## Vercel frontend

1. Import the repository and set the project root to `Frontend`.
2. Set the build command to `npm run build`. The Vite/Nitro configuration targets Vercel and emits `.vercel/output`; use that as the Vercel output directory if it is not detected automatically. Do not configure `dist` as the output directory.
3. Set `VITE_API_BASE_URL` to the Render service URL, e.g. `https://prepmate-api.onrender.com` (no trailing slash), before building. Production builds fail clearly on API requests if this variable is absent; localhost is used only in development.
4. Deploy. Copy the resulting exact HTTPS origin into Render's `CORS_ORIGINS`, save, and redeploy/restart the API. Production CORS requires this explicit setting and does not include localhost origins.

Do not use `*` for CORS because authenticated requests use credentials/authorization headers.

## Post-deployment smoke test

Run this only after the intended Neon database has been backed up, migrated separately, and `/ready` reports ready. Use a dedicated test account and a PDF approved for this purpose; the workflow writes normal application records.

From PowerShell 7, set the public API URL and check the health endpoints:

```powershell
$api = "https://<your-render-service>.onrender.com"
Invoke-RestMethod "$api/health"
Invoke-RestMethod "$api/ready"
```

Then sign in to the deployed Vercel site with the test account and complete this live workflow:

1. Upload the approved educational PDF and wait for its document status to become `processed`.
2. Ask a question whose answer is plainly stated in the PDF. Confirm the response cites the expected filename and page.
3. Generate quizzes at two difficulty levels, submit answers, and confirm explanations and mastery history are saved after a refresh.
4. Open revision notes for a weak topic after enough attempts; confirm each note cites a page from the uploaded document.

These checks exercise the deployed Groq and PostgreSQL services; automated tests use mocks for Groq. For a read-only pgvector dimension check in the Neon SQL editor, run:

```sql
SELECT format_type(a.atttypid, a.atttypmod) AS embedding_type
FROM pg_attribute AS a
JOIN pg_class AS c ON c.oid = a.attrelid
WHERE c.relname = 'document_chunks'
  AND a.attname = 'embedding'
  AND NOT a.attisdropped;
```

The expected result is `vector(384)`. Do not run destructive cleanup commands against the live test data; remove test records only through an explicitly reviewed, backed-up data-retention procedure.
