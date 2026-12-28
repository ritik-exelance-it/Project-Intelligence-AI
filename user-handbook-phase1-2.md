# Project Intelligence AI User Handbook - Phases 1-3

## Audience

This handbook explains the features completed or implemented in Agile Phases 1,
2 and 3. Phase 1 provides secure sign-in and the protected application shell;
Phase 2 provides projects and document uploads; Phase 3 provides document
processing, validation, review and approval before indexing.

This is a Phase 1-3 handbook. Indexing, semantic search and chat answers are
Phase 4 and later capabilities. A combined updated handbook is available at
[user-handbook-phase1-2-3.md](./user-handbook-phase1-2-3.md).

## Project terms

- **Project:** A container for related documents and future project knowledge.
- **Document:** A file uploaded to a project.
- **Document version:** A separately tracked copy of a document.
- **Active user:** A signed-in invited account whose `is_active` profile value
  is enabled.
- **Private conversation:** Chat history that belongs to one user and is not
  shared with other users.
- **Storage:** Supabase object storage for uploaded files. Project Intelligence
  AI uses a private bucket.

## Phase 1: Sign in and access

### Before you start

An administrator or project owner must create your account through Supabase
invite or administration. Public sign-up is disabled.

You need:

- The application URL
- Your invited email address
- Your password
- A local or work-network connection when the application is running locally

### Sign in

1. Open the application and select the login page.
2. Enter your invited email address.
3. Enter your password.
4. Select **Sign in**.

On success, the application opens the protected chat area. A deactivated or
missing profile cannot access authenticated API routes.

### Protected pages

The application checks your Supabase session before allowing access to protected
pages. If your session is missing or invalid, the application directs you to
the login page.

### Sign out

1. Select **Logout** in the application header.
2. The application asks Supabase to end the login session.
3. After success, the browser returns to `/login`.

Supabase invalidates the refresh token during logout. A previously issued
access token may remain technically valid for the rest of its short lifetime.
The backend and database also enforce the active profile, so a deactivated
account is denied protected access.

## Phase 2: Manage projects

### Shared access

Every active invited user can view all projects and documents. This is an
intentional Phase 1–2 access model.

Conversations and feedback remain private to their owner. A user cannot switch
their conversation or feedback ownership to another user.

### View projects

Open **Projects** in the application navigation. The list shows projects loaded
from the server.

A project normally includes:

- Name
- Description or objectives
- Technology stack
- Status
- Creator

### Create a project

1. Open **Projects**.
2. Select **New Project** or the equivalent create action.
3. Enter the project name.
4. Enter an optional description.
5. Enter the project objectives if needed.
6. Enter or select the technology stack if the form provides it.
7. Save or create the project.

The server creates identity, status, and ownership fields. Do not try to set
these values in the browser because they are server-managed.

### Edit a project

Open the project edit action, change editable fields, and save.

Archive and delete behavior depends on the active UI route and the permissions
of the server. Status values are not editable through browser-controlled fields.

## Manage documents

### View documents

Open **Documents** and select or filter by a project. The list shows uploaded
documents and metadata.

The current interface does not render extracted document content or generated
validation reports. These features belong to later phases.

### Upload a document

1. Open **Documents**.
2. Select **Upload**.
3. Choose a project.
4. Choose one of the supported files:
   - PDF: `.pdf`
   - Microsoft Word: `.docx`
   - Text: `.txt`
   - Markdown: `.md`
   - Microsoft Excel: `.xlsx` or `.xls`
   - CSV: `.csv`
5. Select Upload.

The server validates:

- File extension
- Declared and detected file type
- File signature or magic bytes
- Text encoding for text formats
- Maximum file size
- DOCX/XLSX decompression limits
- Duplicate SHA-256 content within the project

The standard upload limit is 50 MB. Office archive limits default to 200 MB of
expanded content and 1,000 archive entries.

If validation fails, the application shows an error and does not accept the
file. A renamed executable, corrupted file, or duplicate in the same project
should be rejected.

### Document versions

The system allocates version numbers in the database. Repeated upload of
different content creates a new version; uploading the same content twice in
one project is rejected as duplicate content.

Each version tracks:

- Original filename
- Storage path
- MIME type
- File size
- SHA-256 hash
- Processing/status metadata

### Upload results

A successful upload creates a document and version record. A failed database
operation can trigger storage cleanup. The private Storage bucket means
documents are not publicly downloadable.

## What users cannot do

- Publicly register from the login screen
- Access the app after an administrator deactivates the account
- Read another user's private conversation
- Move a private message or feedback to another owner
- Set project/document status in a browser request
- Set server-managed document version values
- Upload unsupported or disguised executable files
- Upload more than the configured size or archive limits

## Common issues

### Failed to fetch

Check:

1. FastAPI is running on port `8000`.
2. Next.js is running on port `3000`.
3. Browser and backend use the same loopback or LAN configuration.
4. `CORS_ORIGINS` includes the exact frontend origin.
5. Supabase is running locally or the environment points to the intended
   development project.

Do not change the browser to use the backend service-role key.

### Login succeeds but the page returns to login

Confirm:

- The Supabase user exists.
- Email login is enabled.
- The matching profile row exists.
- The profile `is_active` value is `true`.
- The browser can reach the Supabase Auth endpoint.

### Upload is rejected

Confirm:

- The file extension is supported.
- The file contents match the extension.
- The file is smaller than 50 MB.
- DOCX/XLSX archives are not corrupt or excessively expanded.
- The exact content is not already uploaded to the project.

### Logout does not appear to complete

Wait for the logout request to finish before closing the browser. A network or
Supabase error is not treated as a successful logout. An old access token may
remain valid until expiry, but the application route should no longer accept
inactive profiles and refresh-token reuse is rejected.

## Security expectations

- Keep the Supabase service-role key only on the backend.
- Never place credentials in `NEXT_PUBLIC_*` variables.
- Never commit `.env`, `.env.local`, hosted backups, private keys, or database
  exports.
- Use invite-only accounts.
- Use the private Storage bucket.
- Sign out on a shared or public computer.

## Agile delivery summary

I have completed Phase 1 and Phase 2 as the first two product increments:

| Agile phase | Increment | User outcome |
|---|---|---|
| Phase 1 | Authentication and infrastructure | Invited active users can sign in and access protected pages. |
| Phase 2 | Projects and document intake | Active users can view shared projects/documents and upload validated versions. |
| Phase 3 | Processing, validation and review | Supported documents can be parsed, screened, inspected and submitted for human approval (live deployment check required). |

The combined Phase 1-3 guide is
[user-handbook-phase1-2-3.md](./user-handbook-phase1-2-3.md). The next product
increment is Phase 4: chunking, embeddings and vector search.
