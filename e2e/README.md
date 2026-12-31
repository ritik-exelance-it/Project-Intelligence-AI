# E2E Browser Tests

Browser tests are located in `tests/` and use Playwright with a safety guard to prevent
accidental writes to production databases.

## Test Modes

- **Default mode**: All URLs must be localhost/127.0.0.1. All specs run, including `phase4-search.spec.ts` 
  which writes test data. This ensures test data is created only against local instances.
- **E2E_READONLY=1**: `SUPABASE_URL` may also be `*.supabase.co`, but `API_URL` and `FRONTEND_URL` must stay local. 
  ONLY `phase4-readonly.spec.ts` runs.
- **Other E2E_READONLY values**: Tests are disabled (error).

**Important**: When running in default mode, the API and workers must ALSO be started
against your local Supabase instance, NOT against any cloud servers.

## Environment Variables

`E2E_READONLY` works only when set in the shell environment (e.g., `E2E_READONLY=1 npm test`),
not from `.env.test` file.

## Setup for Local Testing

1. Create `e2e/.env.test` from `e2e/.env.test.example`
2. Ensure all URLs point to local development:
   - `SUPABASE_URL=http://127.0.0.1:54321`
   - `API_URL=http://127.0.0.1:8000`
   - `FRONTEND_URL=http://127.0.0.1:3000`
3. The tests also require the backend API and workers running against local Supabase.

## Running Tests

```bash
cd e2e
npm test
```

## Safety Guarantee

The `env-guard.js` module ensures that:
- API and frontend URLs are always local (prevents hitting production APIs)
- When `E2E_READONLY` is empty or `1`, the correct test set runs
- Malformed URLs like `supabase.co.evil.com` and `localhost.evil.com` are rejected

## Available Tests

### Default Mode (E2E_READONLY empty or unset)
- `phase1-3.spec.ts` - Core functionality tests
- `phase4-search.spec.ts` - Search functionality tests (writes test data, requires local API/Workers)

### E2E_READONLY=1 Mode
- `phase4-readonly.spec.ts` - Read-only search tests against cloud Supabase
