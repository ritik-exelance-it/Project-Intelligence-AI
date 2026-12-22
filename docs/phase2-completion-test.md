# Phase 2 Completion Test

## Objective
Verify that users can create projects and upload all supported file types.

## Prerequisites
- Phase 1 complete and tested
- Backend and frontend running
- User logged in
- Supabase Storage bucket "documents" created

## Test Steps

### 1. Create Supabase Storage Bucket
In Supabase dashboard:
1. Go to Storage
2. Create new bucket named "documents"
3. Set to Private
4. Save

### 2. Test Project Creation

#### Create a New Project
1. Navigate to http://localhost:3000/projects
2. Click "New Project" button
3. Fill in the form:
   - Name: "Test Project Alpha"
   - Slug: (auto-generated as "test-project-alpha")
   - Description: "A test project for Phase 2"
   - Objectives: "Test project creation and document upload"
4. Click "Create Project"

**Expected:**
- Redirect to projects list
- New project appears in the list
- Success!

#### Verify Project in Database
```bash
# Using Supabase SQL Editor or psql
SELECT * FROM projects ORDER BY created_at DESC LIMIT 1;
```

**Expected:** Project record with correct data

### 3. Test Document Upload

#### Upload PDF Document
1. Navigate to Documents page
2. Click "Upload Document" button
3. Select a test PDF file
4. Enter title: "Test PDF Document"
5. Enter description: "Testing PDF upload"
6. Click "Upload"

**Expected:**
- Upload progress (if implemented)
- Success message
- Document appears in documents list
- Status shows "processing"

#### Upload DOCX Document
Repeat with a .docx file

**Expected:** Successful upload

#### Upload TXT Document
Repeat with a .txt file

**Expected:** Successful upload

#### Upload MD Document
Repeat with a .md file

**Expected:** Successful upload

#### Upload XLSX Document
Repeat with a .xlsx file

**Expected:** Successful upload

#### Upload CSV Document
Repeat with a .csv file

**Expected:** Successful upload

### 4. Test File Validation

#### Invalid File Extension
1. Try to upload a .png or .jpg file

**Expected:**
- Error message: "File type not supported"
- No upload

#### File Too Large
1. Try to upload a file > 50MB

**Expected:**
- Error message: "File size exceeds maximum"
- No upload

### 5. Test Project Listing
1. Navigate to Projects page
2. Create 2-3 more projects

**Expected:**
- All projects displayed
- Sorted by creation date (newest first)
- Each project shows name, description

### 6. Test Document Listing
1. Navigate to Documents page

**Expected:**
- All uploaded documents displayed
- Shows title, project, status, upload date
- Sorted by creation date (newest first)

### 7. Backend API Tests

#### List Projects
```bash
TOKEN="your-jwt-token"

curl http://localhost:8000/api/v1/projects \
  -H "Authorization: Bearer $TOKEN"
```

**Expected:** Array of projects

#### Create Project
```bash
curl -X POST http://localhost:8000/api/v1/projects \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "API Test Project",
    "slug": "api-test-project",
    "description": "Created via API"
  }'
```

**Expected:** Created project object with 201 status

#### Get Project
```bash
PROJECT_ID="project-uuid-here"

curl http://localhost:8000/api/v1/projects/$PROJECT_ID \
  -H "Authorization: Bearer $TOKEN"
```

**Expected:** Project details

#### Update Project
```bash
curl -X PATCH http://localhost:8000/api/v1/projects/$PROJECT_ID \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "description": "Updated description"
  }'
```

**Expected:** Updated project object

#### List Documents
```bash
curl http://localhost:8000/api/v1/documents \
  -H "Authorization: Bearer $TOKEN"
```

**Expected:** Array of documents

#### Upload Document via API
```bash
curl -X POST http://localhost:8000/api/v1/documents/upload \
  -H "Authorization: Bearer $TOKEN" \
  -F "project_id=$PROJECT_ID" \
  -F "title=API Test Document" \
  -F "description=Uploaded via API" \
  -F "file=@/path/to/test.pdf"
```

**Expected:** Created document object with 201 status

### 8. Verify Database Records

#### Check Documents Table
```sql
SELECT id, title, project_id, status, created_at 
FROM documents 
ORDER BY created_at DESC 
LIMIT 5;
```

**Expected:** All uploaded documents present

#### Check Document Versions
```sql
SELECT dv.id, dv.document_id, dv.version_number, dv.original_filename, dv.file_size, dv.status
FROM document_versions dv
JOIN documents d ON d.id = dv.document_id
ORDER BY dv.created_at DESC
LIMIT 5;
```

**Expected:** Version record for each upload

#### Check Storage
In Supabase Storage:
1. Go to Storage > documents bucket
2. Check folders

**Expected:** Files organized by document_id

### 9. Test Project Update
1. Go to a project (future: edit button)
2. Update name or description via API

**Expected:** Project updates successfully

### 10. Test Project Deletion
1. Delete a test project via API

**Expected:**
- Project status changes to "archived"
- Project no longer appears in active list

## Success Criteria

✅ Users can create new projects
✅ Projects have required fields (name, slug)
✅ Projects appear in list immediately after creation
✅ Users can upload PDF files
✅ Users can upload DOCX files
✅ Users can upload TXT files
✅ Users can upload MD files
✅ Users can upload XLSX files
✅ Users can upload CSV files
✅ Invalid file types are rejected
✅ Oversized files are rejected
✅ Files are stored in Supabase Storage
✅ Document records created in database
✅ Document versions tracked
✅ File metadata captured (size, mime type, hash)
✅ All documents appear in documents list
✅ API endpoints work correctly
✅ Authentication required for all operations

## Phase 2 Complete!

If all tests pass, Phase 2 (Project and Document Management) is complete.

## Next Steps
Proceed to Phase 3: Document Processing and Validation

## Known Limitations (To be addressed in later phases)
- Documents don't show project name in list (needs JOIN query)
- No document content extraction yet
- No validation reports yet
- No approval workflow yet
- File upload doesn't show progress
- No duplicate detection yet

These will be implemented in Phase 3.
