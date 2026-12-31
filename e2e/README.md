# E2E local setup

These tests are local-only. The global setup refuses any Supabase/API/frontend URL that does not use localhost or 127.0.0.1.

## Create test users

Create two users in local Supabase:

- `TEST_ADMIN_EMAIL` / `TEST_ADMIN_PASSWORD` with profile role `admin`
- `TEST_USER_EMAIL` / `TEST_USER_PASSWORD` with profile role `user`

Use Supabase Studio local Auth users, then set `public.profiles.role` in local SQL.

## Local environment

Copy `.env.test.example` to `.env.test` and fill local placeholders.

Never print `.env.test` or any keys.

## Start local services

PowerShell exact commands:

```powershell
npx supabase start
curl.exe http://192.168.41.84:11434/api/tags
```

On the Ubuntu Ollama server, start Ollama with:

```bash
ollama serve
```

API:

```powershell
$env:SUPABASE_URL='http://127.0.0.1:54321'
$env:SUPABASE_SERVICE_ROLE_KEY='<local service-role key from npx supabase status>'
$env:SUPABASE_ANON_KEY='<local anon key from npx supabase status>'
$env:SUPABASE_JWKS_URL='http://127.0.0.1:54321/auth/v1/.well-known/jwks.json'
$env:SUPABASE_AUTH_ISSUER='http://127.0.0.1:54321/auth/v1'
$env:OLLAMA_BASE_URL='http://192.168.41.84:11434'
$env:OLLAMA_EMBEDDING_MODEL='nomic-embed-text'
Set-Location backend
.\venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Frontend:

```powershell
$env:NEXT_PUBLIC_SUPABASE_URL='http://127.0.0.1:54321'
$env:NEXT_PUBLIC_SUPABASE_ANON_KEY='<local anon key>'
$env:NEXT_PUBLIC_API_URL='http://127.0.0.1:8000'
Set-Location frontend
npm run dev
```

Ingestion worker:

```powershell
$env:SUPABASE_URL='http://127.0.0.1:54321'
$env:SUPABASE_SERVICE_ROLE_KEY='<local service-role key>'
$env:SUPABASE_ANON_KEY='<local anon key>'
$env:OLLAMA_BASE_URL='http://192.168.41.84:11434'
Set-Location backend
.\venv\Scripts\python.exe -m app.workers.ingestion_worker
```

Embedding worker:

```powershell
$env:SUPABASE_URL='http://127.0.0.1:54321'
$env:SUPABASE_SERVICE_ROLE_KEY='<local service-role key>'
$env:SUPABASE_ANON_KEY='<local anon key>'
$env:OLLAMA_BASE_URL='http://192.168.41.84:11434'
$env:OLLAMA_EMBEDDING_MODEL='nomic-embed-text'
Set-Location backend
.\venv\Scripts\python.exe -m app.workers.embedding_worker
```

## Run

From `e2e/`:

```powershell
npm test
```
