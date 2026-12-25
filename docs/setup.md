# Project Intelligence AI - Setup Guide

## Prerequisites

- Node.js 18+ and npm
- Python 3.11+
- Docker and Docker Compose
- Supabase account
- Ollama installed locally

## Step 1: Supabase Setup

1. Create a new Supabase project at https://supabase.com
2. Note down your project credentials:
   - Project URL
   - Anon/Public Key
   - Service Role Key
   - JWT Secret

3. Run the database migrations:
   ```bash
   cd supabase
   # Apply every migration in filename order through the SQL Editor or Supabase CLI:
   # 20240101000000_initial_schema.sql
   # 20261222124000_owner_private_conversations.sql
   # 20261222150000_document_version_storage_safety.sql
   # 20261223100000_active_user_data_api.sql
   # 20261223170000_profiles_for_auth_users.sql
   # 20261225000000_chunks_hnsw_and_integrity.sql
   # 20261225000001_auth_activation_policy.sql
   # 20261225000002_schema_integrity_and_cleanup.sql
   ```

## Account activation

New auth users are created with `profiles.is_active = false`. This prevents unapproved
accounts from accessing projects or documents. Activate a user in the Supabase SQL
Editor or Table Editor:

```sql
update public.profiles
set is_active = true
where email = 'user@example.com';
```

Confirm the hosted Supabase project also has signups disabled. In
`supabase/config.toml`, `enable_signup = false` applies to local Supabase; for hosted
projects, disable signups in Authentication > Providers or review hosted dashboard settings.

## Step 2: Backend Setup

1. Navigate to backend directory:
   ```bash
   cd backend
   ```

2. Create virtual environment:
   ```bash
   python -m venv venv
   # Windows
   .\venv\Scripts\activate
   # Linux/Mac
   source venv/bin/activate
   ```

3. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```

4. Create `.env` file from `.env.example`:
   ```bash
   cp .env.example .env
   ```

5. Update `.env` with your Supabase credentials

6. Run the backend:
   ```bash
   uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
   ```

## Step 3: Frontend Setup

1. Navigate to frontend directory:
   ```bash
   cd frontend
   ```

2. Install dependencies:
   ```bash
   npm install
   ```

3. Create `.env.local` from `.env.local.example`:
   ```bash
   cp .env.local.example .env.local
   ```

4. Update `.env.local` with your Supabase credentials

5. Run the frontend:
   ```bash
   npm run dev
   ```

## Step 4: Ollama Setup

1. Install Ollama from https://ollama.ai

2. Pull required models:
   ```bash
   ollama pull llama3.1:8b
   ollama pull nomic-embed-text
   ```

3. Verify Ollama is running:
   ```bash
   curl http://localhost:11434/api/tags
   ```

## Step 5: Docker Setup (Optional)

If you prefer to use Docker:

1. Update docker-compose.yml with your credentials

2. Start all services:
   ```bash
   docker-compose up -d
   ```

3. View logs:
   ```bash
   docker-compose logs -f
   ```

## Step 6: Create Test User

1. Go to your Supabase project dashboard
2. Navigate to Authentication > Users
3. Click "Add User"
4. Create a test user with email and password

## Step 7: Verify Installation

1. Open http://localhost:3000
2. Login with your test user credentials
3. You should see the chat interface

## Troubleshooting

### Backend won't start
- Check Python version: `python --version` (should be 3.11+)
- Verify Supabase credentials in `.env`
- Check if port 8000 is available

### Frontend won't start
- Check Node version: `node --version` (should be 18+)
- Clear node_modules and reinstall: `rm -rf node_modules package-lock.json && npm install`
- Verify environment variables in `.env.local`

### Database connection issues
- Verify Supabase URL and keys
- Check if pgvector extension is enabled
- Ensure migrations have been run

### Ollama issues
- Check if Ollama service is running
- Verify models are downloaded: `ollama list`
- Check Ollama URL in backend `.env`

## Next Steps

After successful setup:
1. Create your first project
2. Upload sample documents
3. Test the chat functionality
4. Review the API documentation at http://localhost:8000/docs
