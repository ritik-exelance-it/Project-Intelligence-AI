 # Quick Start Guide

## Prerequisites Check
- [ ] Node.js 18+ installed (`node --version`)
- [ ] Python 3.11+ installed (`python --version`)
- [ ] Supabase account created
- [ ] Ollama installed (optional for Phase 1)

## 5-Minute Setup

### 1. Create Supabase Project (3 minutes)
1. Go to https://supabase.com and create new project
2. Wait for database to initialize
3. Copy these values (you'll need them):
   - Project URL: `https://xxxxx.supabase.co`
   - Anon/Public Key: `eyJhbGc...`
   - Service Role Key: `eyJhbGc...` (keep secret!)
   - Supabase Auth publishes signing keys through its JWKS endpoint; the backend retrieves the trusted public key from the project URL.

### 2. Run Database Migrations (1 minute)
1. In Supabase dashboard, go to SQL Editor
2. Create new query
3. Run the migration files in filename order:
   - `20240101000000_initial_schema.sql`
   - `20261222124000_owner_private_conversations.sql`
   - `20261222150000_document_version_storage_safety.sql`
   - `20261223100000_active_user_data_api.sql`
   - `20261223170000_profiles_for_auth_users.sql`
4. Use one new SQL query per migration and verify each query succeeds before continuing

### 3. Setup Backend (1 minute)
```powershell
cd backend

# Create virtual environment
python -m venv venv
.\venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Create .env file
cp .env.example .env

# Edit .env and add your Supabase credentials
notepad .env
```

**Update these in .env:**
```
SUPABASE_URL=https://xxxxx.supabase.co
SUPABASE_SERVICE_ROLE_KEY=your-service-role-key
SUPABASE_ANON_KEY=your-anon-key
```

### 4. Setup Frontend (1 minute)
```powershell
cd frontend

# Install dependencies
npm install

# Create .env.local
cp .env.local.example .env.local

# Edit .env.local
notepad .env.local
```

**Update these in .env.local:**
```
NEXT_PUBLIC_SUPABASE_URL=https://xxxxx.supabase.co
NEXT_PUBLIC_SUPABASE_ANON_KEY=your-anon-key
NEXT_PUBLIC_API_URL=http://localhost:8000
```

### 5. Create Test User
In Supabase dashboard:
1. Go to Authentication > Users
2. Click "Add User" > "Create new user"
3. Enter email and password
4. Click "Create user"

### 6. Start the Application

**Terminal 1 - Backend:**
```powershell
cd backend
.\venv\Scripts\activate
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

**Terminal 2 - Frontend:**
```powershell
cd frontend
npm run dev
```

### 7. Test It Out
1. Open http://localhost:3000
2. Login with test user credentials
3. You should see the chat interface!

## Verify Installation

Backend health check:
```powershell
curl http://localhost:8000/health
```

API documentation:
http://localhost:8000/docs

Frontend:
http://localhost:3000

## Troubleshooting

### "Module not found" errors (Backend)
```powershell
cd backend
.\venv\Scripts\activate
pip install -r requirements.txt --force-reinstall
```

### "Cannot find module" errors (Frontend)
```powershell
cd frontend
Remove-Item -Recurse -Force node_modules
Remove-Item package-lock.json
npm install
```

### "Invalid JWT" errors
- Ensure `SUPABASE_URL` is the correct project URL and its Auth JWKS endpoint is reachable.
- Check that the backend and Supabase Auth use the expected issuer and signing algorithm.
- Verify SUPABASE_SERVICE_ROLE_KEY is the service role, not anon key

### Database connection failed
- Verify Supabase project URL is correct
- Check if service role key is valid
- Ensure migrations have been run

### Login not working
- Create test user in Supabase Auth dashboard
- Check browser console for errors
- Verify anon key in frontend .env.local

## What's Included (Phase 1)

✅ Complete authentication flow
✅ Protected routes
✅ JWT token verification
✅ Chat interface (UI)
✅ Projects page (UI)
✅ Documents page (UI)
✅ Database schema with all tables
✅ Full API documentation

## Next Steps

After Phase 1 is working:
- Phase 2: Implement project and document management
- Phase 3: Add document processing
- Phase 4: Implement vector search
- Phase 5: Build RAG chat
- Phase 6: Add advanced features

See `IMPLEMENTATION_STATUS.md` for detailed roadmap.

## Need Help?

- Architecture: See `docs/architecture.md`
- Database: See `docs/database-schema.md`
- Full setup: See `docs/setup.md`
- Testing: See `docs/phase1-completion-test.md`
