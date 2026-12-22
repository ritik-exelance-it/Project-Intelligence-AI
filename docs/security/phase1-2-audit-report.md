# Project Intelligence AI: Phase 1–2 Security Audit

- **Updated:** 2026-12-22
- **Environment:** Local development only. No hosted or production Supabase project was accessed.
- **Current verdict:** **Blocked for Phase 3** until the open high-risk items and the required manual checks below are completed.

This is a living report. Later remediation batches should add a dated entry to the history and update the finding/checklist statuses without removing earlier entries.

## Summary

Project Intelligence AI is a web app for managing projects and their documents. It uses a Next.js frontend, a FastAPI backend, and Supabase for authentication, Postgres data, and file storage.

The project has working foundations for project/document management, authentication, and document uploads. Batch 0 repaired important authentication and private-chat access controls. Batch 1 now excludes local environment files from both Docker build contexts and disables sign-up in the local Supabase configuration while leaving the email provider enabled. Batch 2 removes client control of project/document status and adds bounded upload validation for the allowed file formats. Batch 3 now allocates document versions atomically, rejects duplicate content within a project, cleans up Storage objects during rollback and deletion, and makes the local `documents` bucket private.

The security posture is **improved but not ready for Phase 3**. Important work remains on hosted Supabase settings, signed download URLs, API hardening, dependency findings, complete secret/database checks, and end-to-end testing. The Batch 3 migration and tests were applied only to the local development database; no hosted or production project was accessed.

### Plain-English terms used here

- **JWT (JSON Web Token):** a signed pass used to identify a user to the API.
- **RLS (Row-Level Security):** database rules that limit which rows a database user can read or change.
- **Mass assignment:** accepting fields from a request that only the server should control, such as a document's approval status.
- **Docker build context:** the files sent to Docker when it builds an image.
- **MIME type / file signature:** the declared file type / bytes that identify the file's actual format.
- **ZIP bomb:** a small compressed file that expands to a very large amount of data.
- **pgTAP:** a PostgreSQL testing tool used here to check database policies.
- **CORS:** browser rules controlling which websites may call the API.

## What Phase 1 and Phase 2 provide

### Phase 1: application and data foundations

- Next.js and TypeScript frontend with login and protected application pages.
- FastAPI backend with project, document, and authentication routes.
- Supabase Postgres schema and migrations, including the `pgvector` extension and document-chunk table.
- Supabase Auth bearer-token verification. The configured development signing algorithm was confirmed as HS256 by the user; the backend now pins HS256 and requires the expected token claims.
- RLS is enabled on the tables in the initial schema. Project/document sharing between authenticated users is intentional.
- Profiles can be marked inactive. The backend now checks the profile on authenticated requests.
- The application references a Storage bucket named `documents`; whether the hosted bucket is private has not been verified.

### Phase 2: project and document workflows

- Project create, edit, list, archive, and delete operations.
- Document create, list, edit, upload, and delete operations.
- Storage upload, document metadata, SHA-256 hash calculation, version records, and processing status fields.
- A configured extension allowlist and maximum compressed upload size.
- Batch 2 verifies file signatures/MIME, checks text encodings, streams under the upload cap, and limits Office archive expansion.

Some of these workflows are implemented but still have security and reliability gaps described below. A feature being present does not mean its security behavior has been fully tested.

## Improvements made before and during the audit

These are project improvements recorded in this workspace; they are not all security fixes.

- Repaired local Python/Pydantic configuration issues and restored backend startup in the existing development environment.
- Added CORS origin configuration for the local frontend and the developer's LAN frontend address. CORS methods and headers are still overly broad and remain an open item.
- Configured Next.js `allowedDevOrigins` for the development LAN host.
- Expanded the root `.gitignore` for environment files, build output, caches, local data, and generated files while keeping examples, lockfiles, migrations, and Compose configuration trackable.
- Added auth regression tests and fixed the JWT/profile checks and private chat RLS rules in Batch 0.
- Added Docker context exclusions and local sign-up restrictions in Batch 1.
- Added an atomic database trigger and uniqueness constraints for document versions and project-wide content hashes in Batch 3. Local pgTAP and PostgreSQL concurrency tests passed.
- Made the local `documents` Storage bucket private and added Storage cleanup on upload rollback and document deletion. The hosted bucket and signed-URL behavior still require manual verification.

Earlier browser checks confirmed that the login page and backend health endpoint responded. No real user credentials were submitted, so those checks did not prove a successful sign-in.

## Findings

**Status meanings:** “Fixed and verified” means a change was made and the stated test passed. “Changed but not verified” means some mitigation exists, but an important part still needs testing or a manual action. “Open” means it remains unresolved or unverified.

| ID | Severity | Status | What was wrong and what could have happened | Evidence, changes, and test evidence |
|---|---|---|---|---|
| AUTH-01 | High | **Fixed and verified** | Token checks did not explicitly require all security-critical claims and the configured issuer. A correctly signed token with missing or wrong claims could be accepted. | The backend now pins HS256 and requires `exp`, `iss`, `aud`, and `sub` in [`security.py`](../../backend/app/core/security.py#L44). The issuer is derived from the configured Supabase URL. Tests cover wrong issuer, expired and tampered tokens in [`test_auth.py`](../../backend/tests/test_auth.py#L135). User confirmed HS256 for the development project. Included in commit `64b7dff`. |
| AUTH-02 | High | **Fixed and verified** | The API did not reject a valid token for a missing or inactive profile, and `/me` reported every user as active. A user deactivated by an administrator could retain access. | The backend looks up the profile using the verified token subject and denies missing/inactive profiles in [`security.py`](../../backend/app/core/security.py#L71); `/me` returns the real state in [`auth.py`](../../backend/app/api/v1/endpoints/auth.py#L36). The migration also revokes client profile updates. Tests cover two token subjects and inactive/missing profiles; backend suite: 14 passed. |
| DB-01 | High | **Fixed and verified** | The original database policies let any authenticated user read and change another user's conversations, messages, and feedback. That would expose private chat history. | The original broad policies are in [`20240101000000_initial_schema.sql`](../../supabase/migrations/20240101000000_initial_schema.sql#L282). The new migration scopes those rows to the conversation owner and revokes direct client table privileges in [`20261222124000_owner_private_conversations.sql`](../../supabase/migrations/20261222124000_owner_private_conversations.sql#L10). Local pgTAP: **21/21 passed**, including two-user visibility and denied cross-owner writes. Shared project/document access was not changed because it is intended. |
| AUTH-03 | High | **Changed but not verified** | Public sign-up was enabled. Because authenticated users share projects/documents, an uninvited account could gain access to shared records. | Local config now sets `enable_signup = false`, disables anonymous sign-ins, and keeps the email provider enabled in [`config.toml`](../../supabase/config.toml#L33). Local Auth reported `GOTRUE_DISABLE_SIGNUP=true`, anonymous users `false`, and email provider `true`; a local public sign-up request returned HTTP 400. The frontend still uses `signInWithPassword` in [`login/page.tsx`](../../frontend/app/(auth)/login/page.tsx#L21). A successful sign-in with a valid invited account was not verified, and the hosted project's dashboard settings remain for the user to change. |
| DOCKER-01 | High | **Fixed and verified** | Both Dockerfiles copy their entire build context. Before Batch 1, local `.env` files, virtual environments, caches, or generated files could be copied into images or build cache. | Added [`backend/.dockerignore`](../../backend/.dockerignore) and [`frontend/.dockerignore`](../../frontend/.dockerignore). `docker compose build backend frontend` succeeded; Docker reported context transfers of about 327 KB and 157 KB. The built backend image did not contain `/app/.env`, `/app/venv`, or `/app/__pycache__`; the frontend image did not contain `/app/.env.local`. Host env files were not displayed. |
| DB-02 | Medium | **Fixed and verified** | Before Batch 2, project and document request models accepted client-supplied `status`. A caller could archive a project or set a document state without the server completing that workflow. | Status is no longer an input field, and request models reject extra fields in [`project.py`](../../backend/app/models/project.py#L16) and [`document.py`](../../backend/app/models/document.py#L14). Response models still include status. The project creation form and frontend request types no longer send it. The pre-fix regression test failed for all three status inputs; the full backend suite now passes **43 tests**, including the request-model regression tests in [`test_request_models.py`](../../backend/tests/test_request_models.py#L9). |
| UPLOAD-01 | High | **Fixed and verified** | Before Batch 2, upload checked only the filename extension, read the whole file before checking its size, and did not verify actual content. Renamed files and highly compressed Office archives could therefore be accepted or consume excessive resources. | [`documents.py`](../../backend/app/api/v1/endpoints/documents.py#L49) now checks metadata, reads in 64 KiB chunks up to the configured 50 MB limit, and validates content before creating a document record. [`file_validation.py`](../../backend/app/core/file_validation.py#L50) checks MIME and signatures, validates text encodings, and counts actual decompressed bytes in chunks without extracting or recursing into nested archives. DOCX/XLSX limits are configurable as `DOCX_XLSX_MAX_EXPANDED_SIZE_MB` (default 200 MiB) and `DOCX_XLSX_MAX_ENTRIES` (default 1,000) in [`config.py`](../../backend/app/core/config.py#L48) and [`backend/.env.example`](../../backend/.env.example#L22). Tests cover all seven allowed extensions, renamed content, just-under/at/over size and archive boundaries, understated ZIP size headers, encrypted/corrupt archives, nested archives, and traversal filenames in [`test_file_validation.py`](../../backend/tests/test_file_validation.py#L37) and [`test_file_validation.py`](../../backend/tests/test_file_validation.py#L200). Full backend suite: **43 passed**. |
| UPLOAD-02 | Medium | **Fixed and verified** | If Storage succeeds but database version creation fails, the stored file could be left behind. Normal document deletion also removed only the database row. | [`documents.py`](../../backend/app/api/v1/endpoints/documents.py#L131) now attempts rollback cleanup, and [`document_service.py`](../../backend/app/services/document_service.py#L121) removes version objects before deleting their database references. Unit tests verify cleanup ordering and that a failed Storage cleanup retains the database row. Full backend suite: **48 passed, 2 skipped**; the two local database integration tests passed separately. |
| UPLOAD-03 | High | **Changed but not verified** | A public bucket could expose private documents, and permanent public links would not expire. | The Batch 3 migration creates or sets the local `documents` bucket to private; local SQL query and pgTAP assertion both confirmed `public = false`. Hosted bucket privacy is not verified, and no short-lived signed-URL flow was found or added. The project owner must check the hosted development bucket and download behavior. |
| DOC-01 | Medium | **Fixed and verified** | Concurrent uploads could allocate the same version number, and the schema did not enforce uniqueness. | [`20261222150000_document_version_storage_safety.sql`](../../supabase/migrations/20261222150000_document_version_storage_safety.sql) adds an atomic database counter/trigger and a unique index on `(document_id, version_number)`. The local concurrency test passed with two simultaneous inserts receiving versions 1 and 2; pgTAP also verified sequential allocation and rejection without consuming a number. |
| DOC-02 | Medium | **Fixed and verified** | Identical file content could be uploaded repeatedly into the same project, creating redundant versions and storage. | The Batch 3 migration adds a unique project/hash index; [`document_service.py`](../../backend/app/services/document_service.py#L224) performs an early duplicate check and maps a concurrent unique-index conflict to a duplicate error. Local pgTAP and the concurrent duplicate integration test confirmed that only one insert succeeds. |
| DOC-03 | Medium | **Fixed and verified** | The first Batch 3 implementation referenced an undefined variable after inserting a document version. A successful insert could therefore raise an error and trigger upload rollback. | Review found the undefined `version_number` in the success logger in [`document_service.py`](../../backend/app/services/document_service.py#L278). The logger now uses the database-allocated `version.version_number`; a focused regression test verifies successful version creation, and the full backend suite passed. |
| WEB-01 | Medium | **Open** | Next.js middleware uses `getSession()` to decide whether to redirect a user. This is not the server-verified user check required by the audit. The backend independently verifies tokens, but the frontend route gate should not trust local session state alone. | [`middleware.ts`](../../frontend/middleware.ts#L59). Batch 4 will use `getUser()` for server-side checks and test expired/tampered sessions. |
| API-01 | Low | **Open** | The root route and API documentation are public. The docs disclose endpoint shapes, which can make it easier to map the API; this does not by itself prove private data is exposed. | FastAPI sets public `/docs` and `/redoc` in [`main.py`](../../backend/app/main.py#L14), and `/` is public at line 59. Batch 4 will disable interactive docs outside development and check non-health routes. |
| API-02 | Medium | **Open** | CORS origins are configured, but allowed HTTP methods and headers use wildcards. This permits more cross-origin request shapes than necessary. | [`main.py`](../../backend/app/main.py#L21). Batch 4 will narrow methods/headers and retest both intended login origins. |
| API-03 | Medium / Low | **Open** | No upload rate limit or application security-header middleware was found. Repeated uploads could consume resources; missing browser headers reduce defense in depth. | Source review of the FastAPI setup and upload route. Batch 4 is planned; no rate-limit or header tests have run. |
| DEP-01 | Critical (npm) | **Open** | Dependency audits reported 8 npm advisories (1 critical, 4 high, 1 moderate, 2 low). Python audit reported findings involving `ecdsa==0.19.2` and `python-jose==3.5.0`; the saved audit summary did not retain per-package severities or fix versions. `python-jose` was not found imported in application source, and top-level `requirements.txt` entries are not pinned, although `requirements.lock` and `package-lock.json` exist. | Results recorded by `npm audit` and `pip-audit`. No dependency changes have been made. Batch 5 will handle Python dependencies; the Next.js upgrade is isolated to Batch 6 because the suggested remediation is a breaking major-version jump. |
| SEC-01 | High | **Open (verification gap)** | A complete secret scan across all original Git history, local logs, and the built frontend bundle has not been demonstrated. No secret value is included in this report. | Earlier staged-source scanning reported no credential-pattern matches, and `.env` files are Git-ignored. This workspace has a newly created local Git baseline, not the original upstream history. Batch 1 verified environment-file exclusion from built Docker images, but did not complete the entire requested scan. Rotate any credential if your own history or build logs show it was committed or exposed. |
| TEST-01 | Low | **Open (verification gap)** | End-to-end project/document workflows and most required negative cases have not been exercised. The passing unit and SQL tests do not prove every file type, session-expiry, Storage, or failure path. | Current evidence: backend **14 passed**, SQL **21 passed**, frontend type-check/build passed, lint passed with two existing hook-dependency warnings, and Docker images built. The backend static type-check remains unverified because Pylance continued selecting the global interpreter. See checklist 7–8. |
| DB-03 | Medium | **Open (verification gap)** | RLS is enabled on the tables in the initial migration, but the audit has not verified every effective grant, view, `SECURITY DEFINER` function, or direct Data API request using the publishable key. These checks are needed to prove database policy behavior beyond the tested chat tables. | RLS declarations are in [`20240101000000_initial_schema.sql`](../../supabase/migrations/20240101000000_initial_schema.sql#L237). The local pgTAP suite verifies the new chat-table controls, not every exposed table or hosted grant. |

### Findings intentionally not raised

- Authenticated users' shared access to projects and documents is intentional in the stated access model; it is not reported as a flaw.
- The current request models do not expose `uploaded_by` or `storage_path` as create fields in the code reviewed. The status fields are the confirmed mass-assignment concern.

## Before and after

| Area | Before | After the completed work |
|---|---|---|
| JWT validation | Explicit required claims and issuer checks were missing. | HS256 is pinned; `exp`, `iss`, `aud`, and `sub` are required and checked. |
| Deactivated users | A valid token was not tied to an active profile; `/me` always said active. | Backend looks up the profile by the token subject and rejects missing/inactive profiles. |
| Private conversations | Any authenticated user could access other users' chat rows. | RLS scopes conversations, messages, and feedback to their owner; direct client grants are revoked. |
| Profile activation | A user could update their own profile under the old policy. | Client update grants/policy are removed; the backend checks activation state. |
| Local sign-up | Local configuration allowed sign-up. | Local sign-up and anonymous sign-in are disabled; the email provider remains enabled. Hosted settings still need a manual change. |
| Docker inputs | Docker could receive local env files and development artifacts. | Separate backend/frontend `.dockerignore` files exclude those files; image inspection confirmed local env files and backend venv/cache were absent. |
| Client-controlled status | Project/document request models accepted status fields. | Request models reject status and other unexpected fields; response models retain status, and the frontend create request no longer sends it. |
| File uploads | Extension-only validation and a post-read size check did not verify actual content or bound decompression. | Uploads are read under the compressed-size cap, MIME/signatures and text encodings are checked, and Office archive output and entry counts are bounded before storage. |
| Version numbering | The application selected `MAX(version_number) + 1`, which could collide under concurrent uploads. | A database trigger increments a document counter atomically, with a unique index as a final safeguard. |
| Duplicate uploads | Repeated uploads of the same content could create redundant versions in a project. | A project/hash unique index rejects duplicates even when simultaneous requests race; the API service maps that conflict to a duplicate error. |
| Storage lifecycle | Rollback and deletion could leave stored files behind. | The service removes Storage objects before deleting their database references and reports cleanup failures rather than silently deleting database rows. |
| Local bucket privacy | The repository did not ensure that the local document bucket was private. | The Batch 3 migration enforces a private local bucket; hosted settings and signed download URLs remain manual checks. |

## Audit checklist (checks 1–9)

| # | Status | Evidence and remaining work |
|---|---|---|
| 1. Secrets | **NOT VERIFIED** | `.env` files are ignored by Git and now excluded from both Docker contexts. No credential-pattern matches were recorded in the earlier staged-source scan. Full original Git history, local logs, and built frontend bundle still need a complete scan. No secret values were printed. |
| 2. Authentication | **FAIL** | JWT signature/claims and inactive-profile checks are fixed and tested; local sign-up is blocked and anonymous sign-in is off. Hosted dashboard settings are not verified, actual invited-user sign-in was not proven, `getSession()` remains in Next middleware, and root/docs remain public. |
| 3. Authorization/database | **FAIL** | Chat ownership and profile-update controls pass local pgTAP. Project/document sharing is intentional. Batch 2 rejects client-controlled project/document status. Batch 3 version uniqueness and duplicate-hash constraints passed local SQL and concurrency tests. All effective grants/views/functions and direct Data API access remain unverified. |
| 4. Upload security | **FAIL** | Batch 2 verifies bounded reads, allowed MIME/signatures, text encoding, and actual DOCX/XLSX expansion and entry limits. Batch 3 verifies duplicate rejection, cleanup behavior, and local bucket privacy. Hosted bucket privacy and signed-URL lifetime remain unverified. |
| 5. API/frontend | **FAIL** | Wildcard CORS methods/headers, public root/docs, `getSession()`, and missing upload limits/security headers remain open. |
| 6. Dependencies | **FAIL** | `npm audit` and `pip-audit` reported advisories. Lockfiles exist; dependency remediation is pending. |
| 7. Functionality | **NOT VERIFIED** | Backend suite: **48 passed, 2 skipped**; both local database concurrency tests passed separately; Batch 3 pgTAP: **9/9 passed**. Frontend production build and `tsc --noEmit` passed. Full login/logout/expiry, project CRUD, each upload type, status transitions, Storage API behavior, and error-state end-to-end tests have not run. Frontend lint is not verified: Next.js 16 no longer supports the configured `next lint` command, and direct ESLint fails while loading the pre-existing untracked `.eslintrc.json`. |
| 8. Negative tests | **NOT VERIFIED** | No-token, expired/tampered/wrong-issuer tokens, inactive/missing profile, and two-user chat RLS cases are covered. Batch 2 tests oversized reads, renamed files, expansion/entry boundaries, understated ZIP sizes, encrypted/corrupt archives, and traversal-safe storage paths. Batch 3 verifies concurrent duplicate rejection and version allocation. Direct Data API access, actual upload endpoint behavior, and several other negative cases remain untested. |
| 9. Code quality | **FAIL** | Known unused `python-jose` dependency and unpinned top-level Python requirements remain. Broader dead-code, duplicate-logic, hard-coded-config, and out-of-scope review is incomplete. |

## Batch plan

| Batch | Scope and possible breakage | Tests before completion | Undo plan |
|---|---|---|---|
| 0 — complete | Pin and verify JWT behavior; enforce active profiles; make conversations/messages/feedback owner-private. Existing users without active profiles may be denied, and shared chats are intentionally no longer visible to other users. | Backend auth tests; local migration; 21 pgTAP assertions; frontend type-check/lint/build. Passed. Commit `64b7dff`. | Revert application changes only with approval. Because the migration was applied, do not erase it from history; use a reviewed compensating migration if rollback is needed. |
| 1 — complete | Add backend/frontend `.dockerignore`; disable public and anonymous sign-up while keeping the email provider enabled. New public registrations should fail; email sign-in for existing/invited users should continue. Overly broad ignore rules could omit files needed in images. | Local Auth config flags and blocked sign-up request; Compose image builds and image-content checks; backend tests, frontend type-check/lint/build, and local pgTAP. Passed except actual invited-user sign-in remains unverified. | Revert this batch's commit and restart only the local Supabase stack. Do not turn hosted sign-up back on as a rollback without an explicit decision. |
| 2 — complete | Remove client control of status; stream uploads under the configured 50 MB cap; validate MIME/signatures and text encoding; limit DOCX/XLSX to 200 MiB expanded and 1,000 entries by default. These limits are configurable. Clients still sending status fields receive validation errors; encrypted, corrupt, ZIP64, multi-disk, or unsupported-compression Office archives are rejected. | Request-model regression tests; bounded-reader under/at/over-limit tests; valid samples for all seven allowed extensions; MIME mismatch, renamed file, invalid text, understated ZIP size, expansion/entry boundary, encrypted/corrupt archive, nested archive, and traversal-path tests. Full backend suite: **43 passed**; compile and Pylance syntax checks passed. Frontend type-check, lint, and production build passed. | Revert the Batch 2 application/configuration commit if needed. No schema or database rollback is required. |
| 3 — complete (local development only) | Enforce unique document version numbers with atomic allocation; reject duplicate hashes; remove Storage objects during rollback/deletion; set the local bucket private. Existing duplicate data could have blocked the migration; preflight checks found zero conflicting version/hash groups and zero versions lacking a project association. Storage deletion cannot be undone without a backup. Hosted bucket privacy and signed-URL behavior remain open. | Preflight queries; local migration; pgTAP **9/9**; two local PostgreSQL concurrency tests; cleanup unit tests; full backend suite **48 passed, 2 skipped**; frontend build/type-check. The configured frontend lint command is unavailable under the current Next.js version, so lint remains unverified. | Revert the Batch 3 code and tests. Do not erase the applied migration; use a reviewed compensating migration if rollback is required. Restore any deleted objects only from a backup. |
| 4 — pending | Verify Next.js users with `getUser()`, narrow CORS, add upload rate limits/security headers, and hide API docs outside development. Legitimate origins/methods may be blocked; rate limits may reject bursts; headers can affect embeds. | Auth middleware tests; allowed/disallowed CORS preflights; rate-limit tests; header assertions; confirm docs are development-only. | Revert the application/config commit and restore the known development allowlist while retesting. |
| 5 — pending | Remove unused Python packages unless needed for Batch 2, address `ecdsa`/`python-jose`, and pin requirements. Removing a transitive package or pinning too tightly can break imports or Python-version compatibility. | Import/dependency comparison, `pip-audit`, `pip check`, backend tests, and clean environment install. | Revert the dependency and lockfile changes together. |
| 6 — pending, separate branch | Upgrade Next.js following its official migration guidance. This is a breaking major-version change and may affect middleware, configuration, or build behavior. | Review breaking changes before editing; run type-check, lint, build, and frontend tests on the separate branch. | Abandon the branch or revert its commit; do not merge until approved. |
| Final audit — pending | Rerun checks 1–9 after approved batches and update this report. | Repeat secret/dependency scans, full tests, negative tests, and manual hosted-development checks. | Keep this report's history; revert only the specific remediation commit if needed. |

## Manual checks for the project owner

Perform these only on the intended **development** Supabase project:

1. In Supabase Dashboard → **Authentication → General settings**, turn off **Allow new users to sign up** and **Allow anonymous sign-ins**.
2. In **Authentication → Sign In / Providers**, keep the **Email** provider enabled. Invite a test user through the administrator/invitation flow, then verify that the invited user can sign in while a public sign-up is rejected.
3. Check that the **hosted development** project's Storage bucket named `documents` is **private**. The local development bucket was verified private by SQL and pgTAP. Confirm hosted download links are short-lived signed URLs, not permanent public URLs; this repository does not currently establish signed-URL expiration.
4. Verify the project's current JWT signing algorithm still matches HS256 before deploying this backend configuration. Do not share signing keys or tokens.
5. Test project/document visibility with two development accounts and test direct Supabase Data API access with the publishable key. Confirm intended shared project/document access and owner-only conversations.
6. Review any upstream/original Git history, CI/build logs, and deployed frontend assets for credentials. This workspace's local baseline does not prove that earlier upstream history was scanned. Rotate any credential you discover was exposed.
7. Compose builds warned that Supabase environment variables were unset in the current root shell. Before running the Compose application, provide its required development values through a safe local environment mechanism; do not put service-role credentials in frontend variables.

No hosted or production settings were changed by this work.

## Current validation record

| Validation | Result |
|---|---|
| Batch 0 migration recorded in local database | Passed; version `20261222124000` found locally. |
| Local SQL ownership tests | Passed; 21/21 pgTAP assertions. A run during local container load briefly lost its Postgres connection; after restarting the local stack without deleting volumes, the test passed. |
| Backend tests | Passed; **43 tests**. Python compile check and Pylance syntax checks for the modified Python files also passed. |
| Batch 3 local PostgreSQL concurrency tests | Passed; **2 tests** verified distinct concurrent version numbers and only one same-project duplicate hash insert. Test-owned rows were cleaned up; post-test queries found zero `batch3-*` projects and zero test versions. |
| Batch 3 local pgTAP | Passed; **9/9 assertions**, including private bucket state, unique indexes, atomic version numbering, and duplicate rejection. The migration was applied and recorded only in the local development database. |
| Batch 3 service cleanup tests | Passed; **5 focused tests** cover Storage cleanup before row deletion, preserving a row on cleanup failure, partial-upload cleanup, duplicate error mapping, and successful database-allocated version handling. |
| Backend full suite after Batch 3 | Passed; **48 passed, 2 skipped**. The two integration tests were run separately against the local database and passed. Existing Pydantic/FastAPI deprecation warnings remain. |
| Python syntax check | Passed for the changed service, endpoint, and test files using `py_compile`. |
| Frontend type-check | Passed after the production build generated Next.js type files. A concurrent first attempt raced with that generation and was rerun sequentially. |
| Frontend type-check after Batch 3 | Passed; `npx tsc --noEmit` completed successfully after the production build. |
| Frontend lint after Batch 3 | **Not verified.** `npm run lint` invokes `next lint`, which Next.js 16 reports as an invalid project directory. `npx eslint .` fails while loading the pre-existing untracked `.eslintrc.json` with a circular-config error. That unrelated config was not modified or committed. |
| Frontend production build after Batch 3 | Passed with Next.js 16.5.3; its build included TypeScript checking. Next.js emitted React 18 and middleware-convention deprecation warnings. It rewrote `frontend/tsconfig.json` during the build; that generated change was restored and is excluded from Batch 3. |
| Docker backend/frontend image builds | Passed. Local env files were absent from the built images; backend venv/cache paths were absent. |
| Local sign-up configuration | Passed at config level: signup disabled, anonymous sign-ins disabled, email provider enabled; local public sign-up request returned HTTP 400. |
| Existing invited-user sign-in | **Not verified end-to-end.** The email provider is enabled and the frontend login code still calls `signInWithPassword`, but a valid invited account was not available for a successful local sign-in test. |
| Backend static type-check | **Not verified.** Pylance continued using the global interpreter despite the attempted workspace switch. |

## Report history

| Date | Update |
|---|---|
| 2026-12-22 | Created this report after Batch 1. Recorded Batch 0 fixes and test evidence, Batch 1 Docker/Auth changes, remaining findings, manual dashboard settings, and the plan for later batches. |
| 2026-12-22 | Updated after Batch 2. Recorded server-controlled status fields, bounded upload/MIME/signature/text/archive validation, new regression tests, updated checklist and batch plan, and current backend/frontend validation evidence. |
| 2026-12-22 | Updated after Batch 3. Recorded local atomic version allocation, project-wide duplicate rejection, Storage cleanup, local private-bucket verification, the migration/test evidence, the discovered and fixed version-logger defect, updated checklist/manual checks, and remaining hosted/lint/end-to-end gaps. |
