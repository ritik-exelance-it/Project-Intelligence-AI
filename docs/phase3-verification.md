# Phase 3 Verification

This report records the live API and browser checks completed for Phase 3.
It describes what users can now rely on; it does not claim that document
indexing, semantic search or RAG answers are implemented.

## Test evidence

| Area | Result |
|---|---|
| Backend pytest | 213 passed, 2 skipped |
| Frontend lint | Passed |
| Frontend TypeScript check | Passed |
| Frontend production build | Passed |
| Real API Phase 3 script | All checks passed |
| Playwright Chromium | 7 browser tests passed |
| Browser console/network diagnostics | Recorded for every browser test |

## Real API checks

The existing `phase3_test/e2e_phase3.py` runner was executed through
`e2e/run_phase3.py`, which loads `e2e/.env.test` and `backend/.env`.

Passed checks:

- PDF, DOCX, XLSX, XLS, CSV and TXT uploads reached `pending_review`.
- Prompt-injection text reached `review_required`.
- Renamed non-PDF `.pdf` was refused.
- DOCX containing a macro was refused.
- Normal users received 403 for approve/reject.
- Admin approval produced `approved_pending_index`.
- Admin rejection produced `rejected`.
- Flagged approval without notes returned 422.
- Approving twice returned 409.
- Approving a non-current version returned 409 with
  `Only the current document version can be reviewed`.
- Worker stopped: upload stayed queued/pending.
- Worker restarted: queued upload finished to `pending_review`.
- `/validation` returned findings/checks.
- `/preview` returned extracted text.

## Browser checks

Playwright Chromium ran seven tests:

1. Wrong-password login, correct login, logout and protected-page redirect.
2. Create project, edit project, clear description, refresh and archive.
3. Document drag/drop upload, status/details/findings, approve/reject,
   flagged-note requirement, duplicate refusal and fake-PDF refusal.
4. Normal-user role hides Approve/Reject.
5. Chat send, repeated Enter, refresh/reopen, regenerate, edit, rename,
   search, archive and delete.
6. Same-tab logout/login as other user; old admin chats absent.
7. 390px phone-width menus/dialogs remain usable.

The final browser rerun passed 6 tests; the documents test was rerun alone and
passed. Combined, all 7 browser tests passed.

## What this means for users

- Invited users can sign in and access protected pages.
- A normal user can create/manage projects and upload supported documents.
- A document upload is queued and processed by the worker.
- Users can inspect current status, validation findings and extracted text.
- A stopped worker leaves uploads queued; restarting the worker resumes them.
- Admins can approve or reject a current document version.
- Flagged documents require reviewer notes.
- Normal users cannot approve or reject.
- Approval does not index the document; it produces `approved_pending_index`.
- Rejection produces `rejected`.
- A non-current version cannot be reviewed.
- Browser flows for login, projects, documents, roles, chat and phone-width
  layouts work in Chromium.

## Scope limits

- Phase 3 does not chunk, embed or index documents.
- Approved documents remain `approved_pending_index` until later phases.
- Prompt-injection, URL and relevance checks are heuristic review signals.
- Human review remains mandatory.
- OCR and antivirus integration remain optional scope.
