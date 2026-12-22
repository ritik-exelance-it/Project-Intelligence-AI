# Project Intelligence AI: Phase 1–2 Security Audit

- **Updated:** 2026-12-22
- **Environment:** Local development only. No hosted or production Supabase project was accessed.
- **Current verdict:** **Blocked for Phase 3** until the open high-risk items and the required manual checks below are completed.

This is a living report. Later remediation batches should add a dated entry to the history and update the finding/checklist statuses without removing earlier entries.

## Summary

Project Intelligence AI is a web app for managing projects and their documents. It uses a Next.js frontend, a FastAPI backend, and Supabase for authentication, Postgres data, and file storage.

The project has working foundations for project/document management, authentication, and document uploads. Batch 0 repaired important authentication and private-chat access controls. Batch 1 now excludes local environment files from both Docker build contexts and disables sign-up in the local Supabase configuration while leaving the email provider enabled.

The security posture is **improved but not ready for Phase 3**. Important work remains on upload validation, client-controlled status fields, document versioning and cleanup, API hardening, vulnerable dependencies, and end-to-end testing. The hosted Supabase dashboard settings have not been changed or checked.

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
- A configured extension allowlist and a maximum file size check.

Some of these workflows are implemented but still have security and reliability gaps described below. A feature being present does not mean its security behavior has been fully tested.

## Improvements made before and during the audit

These are project improvements recorded in this workspace; they are not all security fixes.

- Repaired local Python/Pydantic configuration issues and restored backend startup in the existing development environment.
- Added CORS origin configuration for the local frontend and the developer's LAN frontend address. CORS methods and headers are still overly broad and remain an open item.
- Configured Next.js `allowedDevOrigins` for the development LAN host.
- Expanded the root `.gitignore` for environment files, build output, caches, local data, and generated files while keeping examples, lockfiles, migrations, and Compose configuration trackable.
- Added auth regression tests and fixed the JWT/profile checks and private chat RLS rules in Batch 0.
- Added Docker context exclusions and local sign-up restrictions in Batch 1.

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
| DB-02 | Medium | **Open** | Project and document request models accept client-supplied `status`. A caller may be able to archive a project or set a document to a processing/approval state without the server completing that workflow. | `ProjectBase` and `ProjectUpdate` accept status in [`project.py`](../../backend/app/models/project.py#L7); `DocumentUpdate` accepts it in [`document.py`](../../backend/app/models/document.py#L19), and the service passes update fields to the database. Batch 2 will remove client control and add regression tests. |
| UPLOAD-01 | High | **Open** | Upload checks the filename extension, then reads the entire file into memory before checking the size. It does not verify MIME type or file signature; text encoding and compressed DOCX/XLSX expansion limits were not found. A renamed file could be accepted, and oversized or highly compressed input could consume resources. | The code checks the extension at [`documents.py`](../../backend/app/api/v1/endpoints/documents.py#L44), reads the whole upload at line 52, and checks its size only afterward at line 56. No upload tests cover the requested file-type, size, renamed-file, or archive cases. Batch 2 is planned. |
| UPLOAD-02 | Medium | **Open** | If Storage succeeds but database version creation fails, cleanup deletes the document row but does not remove the stored object. Normal document deletion also removes only the database row. This can leave orphaned files. | The failure handler calls `delete_document` in [`documents.py`](../../backend/app/api/v1/endpoints/documents.py#L105); that service deletes only the row in [`document_service.py`](../../backend/app/services/document_service.py#L111). Batch 3 will coordinate Storage and database cleanup. |
| UPLOAD-03 | High | **Open** | The code uploads to a bucket named `documents`, but this repository does not establish whether the bucket is private or whether downloads use short-lived signed URLs. If it is public, documents may be exposed. | `storage.from_("documents")` is used in [`document_service.py`](../../backend/app/services/document_service.py#L145). No bucket declaration or signed-URL creation was found under `supabase/` or the backend. The hosted Storage setting must be checked manually; no public bucket was confirmed by this audit. |
| DOC-01 | Medium | **Open** | Version numbers are allocated by reading the latest number and adding one. Two simultaneous uploads can choose the same number, and the schema has no unique constraint on `(document_id, version_number)`. | Allocation is in [`document_service.py`](../../backend/app/services/document_service.py#L175); the initial schema only declares `version_number INTEGER NOT NULL` in [`20240101000000_initial_schema.sql`](../../supabase/migrations/20240101000000_initial_schema.sql#L44). Batch 3 will add an atomic allocation strategy and a unique constraint after checking existing data. |
| DOC-02 | Medium | **Open** | SHA-256 is calculated and stored, but identical content is not rejected or otherwise handled as a duplicate. Repeat uploads can create redundant versions and storage. | Hash calculation is in [`document_service.py`](../../backend/app/services/document_service.py#L127); the upload path stores the hash but does not query for duplicates. Batch 3 is planned. |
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

## Audit checklist (checks 1–9)

| # | Status | Evidence and remaining work |
|---|---|---|
| 1. Secrets | **NOT VERIFIED** | `.env` files are ignored by Git and now excluded from both Docker contexts. No credential-pattern matches were recorded in the earlier staged-source scan. Full original Git history, local logs, and built frontend bundle still need a complete scan. No secret values were printed. |
| 2. Authentication | **FAIL** | JWT signature/claims and inactive-profile checks are fixed and tested; local sign-up is blocked and anonymous sign-in is off. Hosted dashboard settings are not verified, actual invited-user sign-in was not proven, `getSession()` remains in Next middleware, and root/docs remain public. |
| 3. Authorization/database | **FAIL** | Chat ownership and profile-update controls pass local pgTAP. Project/document sharing is intentional. Client-controlled status, version uniqueness, all effective grants/views/functions, and direct Data API access remain open or unverified. |
| 4. Upload security | **FAIL** | Extension and post-read size checks exist, but streaming limits, content/signature validation, encoding checks, archive limits, duplicate rejection, Storage cleanup, and private-bucket confirmation remain open. |
| 5. API/frontend | **FAIL** | Wildcard CORS methods/headers, public root/docs, `getSession()`, and missing upload limits/security headers remain open. |
| 6. Dependencies | **FAIL** | `npm audit` and `pip-audit` reported advisories. Lockfiles exist; dependency remediation is pending. |
| 7. Functionality | **NOT VERIFIED** | Backend tests, SQL tests, frontend type-check/build/lint, and Docker builds passed. Full login/logout/expiry, project CRUD, each upload type, versioning, status transitions, and error-state end-to-end tests have not run. |
| 8. Negative tests | **NOT VERIFIED** | No-token, expired/tampered/wrong-issuer tokens, inactive/missing profile, and two-user chat RLS cases are covered. Direct Data API access, oversized/renamed/zip-bomb files, duplicate/traversal uploads, and concurrent versions remain untested. |
| 9. Code quality | **FAIL** | Known unused `python-jose` dependency and unpinned top-level Python requirements remain. Broader dead-code, duplicate-logic, hard-coded-config, and out-of-scope review is incomplete. |

## Batch plan

| Batch | Scope and possible breakage | Tests before completion | Undo plan |
|---|---|---|---|
| 0 — complete | Pin and verify JWT behavior; enforce active profiles; make conversations/messages/feedback owner-private. Existing users without active profiles may be denied, and shared chats are intentionally no longer visible to other users. | Backend auth tests; local migration; 21 pgTAP assertions; frontend type-check/lint/build. Passed. Commit `64b7dff`. | Revert application changes only with approval. Because the migration was applied, do not erase it from history; use a reviewed compensating migration if rollback is needed. |
| 1 — complete | Add backend/frontend `.dockerignore`; disable public and anonymous sign-up while keeping the email provider enabled. New public registrations should fail; email sign-in for existing/invited users should continue. Overly broad ignore rules could omit files needed in images. | Local Auth config flags and blocked sign-up request; Compose image builds and image-content checks; backend tests, frontend type-check/lint/build, and local pgTAP. Passed except actual invited-user sign-in remains unverified. | Revert this batch's commit and restart only the local Supabase stack. Do not turn hosted sign-up back on as a rollback without an explicit decision. |
| 2 — pending | Remove client control of status; stream uploads under a hard size cap; validate declared and actual file type, text encoding, and DOCX/XLSX expansion. Valid but unusual files may be rejected, and clients sending status fields may need adjustment. | Model/API regression tests; bounded-upload tests; one benign valid and invalid sample for each allowed format; malformed and oversized files; DOCX/XLSX expansion limits. | Revert the application change if needed. No schema rollback is expected unless the implementation adds a migration. |
| 3 — pending | Enforce unique document version numbers with atomic allocation; reject duplicate hashes; delete Storage objects on rollback/delete; verify bucket privacy and signed-URL lifetime. Existing duplicate versions could prevent the unique constraint from applying; Storage deletion cannot be undone without a backup. | Preflight duplicate query; migration test; concurrent same-document upload test; duplicate-content test; forced partial-failure cleanup test; bucket/URL setting check. | Revert code and use a compensating migration to remove a newly added constraint if necessary. Restore any deleted objects only from a backup. |
| 4 — pending | Verify Next.js users with `getUser()`, narrow CORS, add upload rate limits/security headers, and hide API docs outside development. Legitimate origins/methods may be blocked; rate limits may reject bursts; headers can affect embeds. | Auth middleware tests; allowed/disallowed CORS preflights; rate-limit tests; header assertions; confirm docs are development-only. | Revert the application/config commit and restore the known development allowlist while retesting. |
| 5 — pending | Remove unused Python packages unless needed for Batch 2, address `ecdsa`/`python-jose`, and pin requirements. Removing a transitive package or pinning too tightly can break imports or Python-version compatibility. | Import/dependency comparison, `pip-audit`, `pip check`, backend tests, and clean environment install. | Revert the dependency and lockfile changes together. |
| 6 — pending, separate branch | Upgrade Next.js following its official migration guidance. This is a breaking major-version change and may affect middleware, configuration, or build behavior. | Review breaking changes before editing; run type-check, lint, build, and frontend tests on the separate branch. | Abandon the branch or revert its commit; do not merge until approved. |
| Final audit — pending | Rerun checks 1–9 after approved batches and update this report. | Repeat secret/dependency scans, full tests, negative tests, and manual hosted-development checks. | Keep this report's history; revert only the specific remediation commit if needed. |

## Manual checks for the project owner

Perform these only on the intended **development** Supabase project:

1. In Supabase Dashboard → **Authentication → General settings**, turn off **Allow new users to sign up** and **Allow anonymous sign-ins**.
2. In **Authentication → Sign In / Providers**, keep the **Email** provider enabled. Invite a test user through the administrator/invitation flow, then verify that the invited user can sign in while a public sign-up is rejected.
3. Check that the development project's Storage bucket named `documents` is **private**. Confirm download links are short-lived signed URLs, not permanent public URLs.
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
| Backend tests | Passed; 14 tests. Python compile check also passed. |
| Frontend type-check | Passed after the production build completed. |
| Frontend lint | Passed in the current worktree with two existing React hook dependency warnings. It used the untracked `frontend/.eslintrc.json`, which is intentionally excluded from the Batch 1 commit; lint from a clean checkout is therefore not verified. |
| Frontend production build | Passed. |
| Docker backend/frontend image builds | Passed. Local env files were absent from the built images; backend venv/cache paths were absent. |
| Local sign-up configuration | Passed at config level: signup disabled, anonymous sign-ins disabled, email provider enabled; local public sign-up request returned HTTP 400. |
| Existing invited-user sign-in | **Not verified end-to-end.** The email provider is enabled and the frontend login code still calls `signInWithPassword`, but a valid invited account was not available for a successful local sign-in test. |
| Backend static type-check | **Not verified.** Pylance continued using the global interpreter despite the attempted workspace switch. |

## Report history

| Date | Update |
|---|---|
| 2026-12-22 | Created this report after Batch 1. Recorded Batch 0 fixes and test evidence, Batch 1 Docker/Auth changes, remaining findings, manual dashboard settings, and the plan for later batches. |
