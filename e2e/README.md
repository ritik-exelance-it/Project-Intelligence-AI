# E2E Browser Tests

Browser tests are located in `tests/` and use Playwright with a safety guard to prevent
accidental writes to production databases.

## Test Modes

- **Default mode**: All URLs must be localhost/127.0.0.1. All specs except `phase4-readonly.spec.ts` run, including `phase4-search.spec.ts`, 
  which writes test data. This ensures test data is created only against local instances.
- **E2E_READONLY=1**: `SUPABASE_URL` may also be `*.supabase.co`, but `API_URL` and `FRONTEND_URL` must stay local. 
  ONLY `phase4-readonly.spec.ts` runs.
- **Other E2E_READONLY values**: Tests are disabled (error).

**Important**: When running in default mode, the API and workers must ALSO be started
against your local Supabase instance, NOT against any cloud servers.

## Environment Variables

`E2E_READONLY` works only when set in the shell environment (PowerShell: `$env:E2E_READONLY='1'; npm test; Remove-Item Env:E2E_READONLY`),
not from `.env.test` file.

## Setup for Local Testing (default mode)

1. Create `e2e/.env.test` from `e2e/.env.test.example`
2. Ensure all URLs point to local development:
   - `SUPABASE_URL=http://127.0.0.1:54321`
   - `API_URL=http://127.0.0.1:8000`
   - `FRONTEND_URL=http://127.0.0.1:3000`
3. The tests also require the backend API and workers running against local Supabase.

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

## Running Tests

```bash
cd e2e
npm test
```

## Safety Guarantee

The `env-guard.js` module ensures that:
- API and frontend URLs are always local (prevents hitting production APIs)
- Each mode runs only its own tests
- Malformed URLs like `supabase.co.evil.com` and `localhost.evil.com` are rejected

## Available Tests

### Default Mode (E2E_READONLY empty or unset)
- `phase1-3.spec.ts` - Core functionality tests
- `phase4-search.spec.ts` - Search functionality tests (writes test data, requires local API/Workers)

### E2E_READONLY=1 Mode
- `phase4-readonly.spec.ts` - Read-only search tests against cloud Supabase
