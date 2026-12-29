# Project Intelligence AI User Handbook - Phases 1-3

## Audience

This handbook covers the implemented Phase 1 sign-in and protected application,
Phase 2 project/document management, and Phase 3 document processing, validation
and human review. Vector indexing and RAG chat belong to later phases.

## Accounts and access

- Accounts are invite-only; public sign-up is not available.
- A Supabase Auth account must have a matching active application profile.
- All active authenticated users can access projects and documents in this MVP.
- Document review/approval actions are restricted to admins.
- Conversations and feedback are private to their owner in the implemented access model.

## Phase 1: Sign in

1. Open `/login`.
2. Enter an invited email and password.
3. Select **Sign in**.
4. Continue to the protected application.

If sign-in succeeds but access is denied, check that the Supabase user has a
matching profile with `is_active=true`. Use **Logout** to end the browser session.

## Phase 2: Projects

Open **Projects** to list projects, create a project, edit it, or use available
archive/delete actions. Project identity, timestamps and ownership are
server-managed. The MVP has no project-membership permission model.

## Phase 2: Upload documents

Open **Documents**, choose a project and upload a supported file:

- PDF: `.pdf`
- Word: `.docx`
- Text: `.txt`
- Markdown: `.md`
- Excel: `.xlsx` or `.xls`
- CSV: `.csv`

The default upload limit is 50 MB. DOCX/XLSX expanded-content and entry limits
are configurable. The server checks extension, file type/signature, archive
safety and duplicate SHA-256 content in the project.

An accepted upload creates a document/version and queues processing. Storage is
private; do not grant public bucket access.

## Phase 3: Processing lifecycle

The target lifecycle is:

```text
uploaded -> validating -> pending_review/review_required
                         |-> approved_pending_index
                         |-> rejected
failed can be retried
```

The running Python worker claims jobs, downloads and parses the file, runs
checks and writes a report. If the worker is not running, a document can remain
`uploaded`.

## Phase 3: Inspect a document

Open a document details panel to view:

- Current processing status
- Validation report and risk level
- Individual check findings
- Extracted text preview
- Job status/error

The extracted preview is plain text; uploaded content must be treated as
untrusted.

## Phase 3: Validation results

Checks may include:

- File/signature and archive integrity
- Duplicate content
- Empty, incomplete or unreadable content
- Source metadata
- Extraction anomalies
- Prompt-injection patterns
- Suspicious or malformed URLs
- Hidden or unsafe content indicators

The result is a set of review flags, not a guarantee of factual trustworthiness
or safety. Missing or suspicious findings require human judgment.

## Phase 3: Approve or reject

Only an admin can review.

1. Open a document in `pending_review` or `review_required`.
2. Read the report and extracted preview.
3. Enter reviewer notes. Flagged documents require notes.
4. Select **Approve** or **Reject**.

Approval moves the current version to `approved_pending_index`; indexing is not
performed by Phase 3. Rejection moves it to `rejected`.

If processing fails:

1. Open document details.
2. Read the job error.
3. Select **Retry** if the uploader or an admin is signed in.

## Supported formats and limitations

- OCR for scanned PDFs is optional and is not reliable unless implemented and tested.
- Antivirus/ClamAV integration is optional.
- Contradiction detection and project-relevance checks are conservative heuristic review signals, not certainty classifications.
- Prompt-injection and URL checks are heuristic.
- Windows parser isolation uses time/size controls; Linux/macOS may add memory isolation.

## Live Phase 3 operation checklist

Before relying on Phase 3:

1. Apply the Phase 3 Supabase migrations.
2. Configure the private `documents` bucket and backend environment.
3. Start the ingestion worker.
4. Upload a representative file of each supported format.
5. Confirm processing status, preview and report.
6. Approve and reject a test document.
7. Confirm retry behavior for a failed job.

The current test project has completed this live flow at API and browser level:
supported-format uploads, validation findings, refusal rules, admin/user roles,
approval/rejection, old-version conflicts, worker stop/restart, preview,
validation report, login/logout, project/document UI and phone-width usability.

## What is not yet available

- Document chunking and embedding
- pgvector indexing
- Semantic/keyword/hybrid search
- Grounded RAG answers
- Citations and SSE chat streaming
- Conversation history and feedback

These belong to later phases.

## Troubleshooting

### Document remains `uploaded`

The worker may not be running, may be unable to access Supabase, or the job may
need migration/database configuration. Start:

```text
python -m app.workers.ingestion_worker
```

### Upload is rejected

Check extension, detected file type/signature, 50 MB limit, archive limits,
corruption and duplicate content in the selected project.

### Login loops or API access fails

Check the exact frontend CORS origin, Supabase URL/Auth settings, matching
profile, active status and valid access token.

### Worker or document test differs locally

Do not run local destructive tests against hosted Supabase. Confirm the target
URL and use the repository's local-test guard and local test project.

## Security

- Keep the Supabase service-role key only on the backend.
- Never expose credentials in `NEXT_PUBLIC_*` variables.
- Keep document storage private.
- Treat extracted content as untrusted.
- Human review is required before indexing.
- Do not claim that validation checks prove factual accuracy or safety.
