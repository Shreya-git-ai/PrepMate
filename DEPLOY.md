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
| `DATABASE_TARGET_ID` | Stable non-secret label, e.g. `neon:<project>/<branch>/<database>`; use the same label for preflight confirmation |
| `SECRET_KEY` | Long random secret, not the example value |
| `GROQ_API_KEY` | Your Groq API key |
| `VECTOR_BACKEND` | `pgvector` |
| `EMBEDDING_BACKEND` | `fastembed` |
| `MAX_PDF_MB` | `5` |
| `MAX_PDF_PAGES` | `40` |
| `CORS_ORIGINS` | Your exact Vercel origin, e.g. `https://prepmate.vercel.app` |
| `GROQ_DAILY_CAP` | `500` (optional override) |
| `GROQ_TIMEOUT_SECONDS` | `45` (optional; accepted range 1–180) |
| `GROQ_MAX_RETRIES` | `1` (optional; accepted range 0–5) |

Set the Render Web Service **Health Check Path** to `/ready`. Readiness fails closed when PostgreSQL is behind the checked-in migration head or pgvector is missing/incompatible.

Startup requires the listed production variables. The app and migration URLs must identify the same PostgreSQL host, database, port and role. Neon pooled/direct endpoint hostnames are normalized for the `-pooler` suffix. `DATABASE_TARGET_ID` is an operator confirmation label; it does not prove the account's Neon identity by itself. The Groq model defaults are configured in `RAG/llm.py`; the client resolves configured IDs against Groq's model list and has fallback candidates. A provider outage can prevent model verification and live AI operations; it is not considered live verified by unit tests.

Run migrations as a separate deploy/release step or one-off Render Shell command, never from the web service startup:

```sh
ALEMBIC_DATABASE_URL="$ALEMBIC_DATABASE_URL" alembic upgrade head
```

Do not run either command until the production database has been identified and backed up, and the migration target is confirmed. The Chroma copy script preserves source chunk IDs and fields, skips records without user/document ownership metadata, inserts missing IDs only, and refuses to overwrite a conflicting same-ID target record. It must be run from a machine with the source `./vectorstore` collection. Its idempotence assumes the source collection is stable during the copy; it is not a substitute for a verified backup.

## Safe migration sequence (planning only)

1. In Neon and Render, independently confirm the project, branch, database and role represented by both URLs. Confirm the current revision with the read-only preflight. The current workstation database is not evidence of the production target.
2. Create a Neon backup/restore point and verify a restore into a separate branch. Keep the backup before schema or vector work.
3. Test the schema upgrade and, if applicable, Chroma copy on that restored branch. Check application-model tables/columns, `alembic current`, vector dimensions, source/target owned chunk counts, sample IDs/metadata, and a scoped retrieval before considering the production branch.
4. During a planned maintenance window, take a fresh backup, run the read-only preflight against the explicitly confirmed target, then run `alembic upgrade head` once with the direct URL. Never run it on startup. If this is a vector cutover, run `scripts/migrate_chroma_to_pgvector.py` only after the approved source snapshot is stable and the schema check passes.
5. Run preflight again; compare database and vector row counts with the recorded source inventory, check representative document IDs and metadata, verify `/ready`, then perform the live smoke workflow with its dedicated random account.
6. Rollback plan: stop/disable the new service traffic and restore the pre-change backup into a separate Neon branch, validate it there, then deliberately repoint the service only after matching its schema/vector backend. Do not assume Alembic downgrade reverses a vector data copy or that changing `VECTOR_BACKEND` alone restores compatibility.

No production target is identified by this repository configuration, and no migration, backup, or live smoke run has been executed as part of this preparation.

## Read-only production preflight

Run from the Render service shell after setting the production variables, or another secured environment with the same values. Supply the literal target label configured as `DATABASE_TARGET_ID`; the tool refuses to connect on mismatch. It only opens a read-only transaction and never applies migrations:

```sh
python scripts/production_preflight.py --expected-target 'neon:<project>/<branch>/<database>'
```

The check reports connectivity, checked-in Alembic head, ORM and chunk tables/columns, pgvector extension, and `vector(384)`. It should be run before and after a separately reviewed migration. Do not use the current workstation `.env` as production credentials.

Render free instances sleep while idle. The first request can take around 30 seconds; `/health` responds without touching the database or model, while `/ready` checks Postgres. The frontend calls `/health` on initial load and displays a wake-up note for slow starts.

## Vercel frontend

1. Import the repository and set the project root to `Frontend`.
2. Set the build command to `npm run build`. The Vite/Nitro configuration targets Vercel and emits `.vercel/output`; use that as the Vercel output directory if it is not detected automatically. Do not configure `dist` as the output directory.
3. Set `VITE_API_BASE_URL` to the Render service URL, e.g. `https://prepmate-api.onrender.com` (no trailing slash), before building. Production builds fail clearly on API requests if this variable is absent; localhost is used only in development.
4. Deploy. Copy the resulting exact HTTPS origin into Render's `CORS_ORIGINS`, save, and redeploy/restart the API. Production CORS requires this explicit setting and does not include localhost origins.

Do not use `*` for CORS because authenticated requests use credentials/authorization headers.

## Post-deployment smoke test

Run only after the intended Neon database is identified, backed up, migrated separately, and both preflight and `/ready` pass. Run the smoke command in that Render service's shell so the API URL and cleanup `DATABASE_URL` refer to the same service/database. The runner creates a fresh random account, uses the checked-in `tests/fixtures/python_one_shot.pdf`, and removes that account's owned application rows. It leaves rate-limit counters intact. If the cleanup database cannot find the newly created email and ID, it reports cleanup failure and does not delete another account. It refuses to send requests unless `ENV=production`, the target label matches, all required variables validate, and the API URL is HTTPS. It exercises live Groq and database services; mocked tests do not establish live functionality.

From the repository root in PowerShell, with the production environment securely available in the process (do not paste secrets into source control), run the read-only preflight first:

```powershell
python scripts/production_preflight.py --expected-target "neon:<project>/<branch>/<database>"
if ($LASTEXITCODE -ne 0) { throw "Production preflight failed" }
$api = "https://<your-render-service>.onrender.com"
Invoke-RestMethod "$api/health"
Invoke-RestMethod "$api/ready"
python scripts/live_smoke.py --api $api --expected-target "neon:<project>/<branch>/<database>"
```

The runner performs the end-to-end workflow and scoped cleanup. Alternatively, use a separately provisioned dedicated test account and approved test PDF manually; do not use a real learner account.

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

The expected result is `vector(384)`. The automated smoke runner only removes rows owned by the random account it created; it does not delete rate-limit counters or accept arbitrary IDs for deletion. For manually created test data, use an explicitly reviewed and backed-up cleanup procedure.
