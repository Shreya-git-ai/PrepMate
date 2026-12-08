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

Run migrations as a separate deploy/release step or one-off Render Shell command, never from the web service startup:

```sh
ALEMBIC_DATABASE_URL="$ALEMBIC_DATABASE_URL" alembic upgrade head
```

For a one-time vector migration from an existing local Chroma collection, configure `DATABASE_URL` to Neon, run the migration above, then run `python scripts/migrate_chroma_to_pgvector.py` from a machine that has access to the existing `./vectorstore` directory. The script is idempotent and reports source/target counts.

Render free instances sleep while idle. The first request can take around 30 seconds; `/health` responds without touching the database or model, while `/ready` checks Postgres. The frontend calls `/health` on initial load and displays a wake-up note for slow starts.

## Vercel frontend

1. Import the repository and set the project root to `Frontend`.
2. Use the Vite build defaults (`npm run build`, output `dist`).
3. Add `VITE_API_BASE_URL` with the Render service URL, e.g. `https://prepmate-api.onrender.com` (no trailing slash).
4. Deploy. Copy the resulting exact HTTPS origin into Render's `CORS_ORIGINS`, save, and redeploy/restart the API.

Do not use `*` for CORS because authenticated requests use credentials/authorization headers.
