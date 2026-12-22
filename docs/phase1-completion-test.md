# Phase 1 Completion Test

## Objective
Verify that a user can log in and access the protected chat application.

## Prerequisites
- Supabase project created
- Database migrations applied
- Backend and frontend running
- Test user created in Supabase Auth

## Test Steps

### 1. Backend Health Check
```bash
curl http://localhost:8000/health
```
**Expected Response:**
```json
{
  "status": "healthy",
  "environment": "development",
  "version": "1.0.0"
}
```

### 2. Backend API Documentation
Navigate to: http://localhost:8000/docs

**Expected:** Swagger UI with API endpoints visible

### 3. Frontend Access
Navigate to: http://localhost:3000

**Expected:** Redirect to login page

### 4. Login Flow
1. Enter test user credentials
2. Click "Sign in"

**Expected:**
- Successful authentication
- Redirect to `/chat` page
- Chat interface visible
- Sidebar with navigation visible

### 5. Protected Routes Access
Try accessing:
- http://localhost:3000/chat
- http://localhost:3000/projects
- http://localhost:3000/documents

**Expected:**
- All pages load successfully when authenticated
- Pages show appropriate empty states
- Navigation works correctly

### 6. Auth Token Verification
With authenticated session, test the backend:

```bash
# Get the JWT token from browser DevTools (Application > Cookies > sb-access-token)
TOKEN="your-jwt-token"

curl -X POST http://localhost:8000/api/v1/auth/verify \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json"
```

**Expected Response:**
```json
{
  "valid": true,
  "user_id": "uuid",
  "email": "test@example.com",
  "message": "Token is valid"
}
```

### 7. Get User Profile
```bash
curl http://localhost:8000/api/v1/auth/me \
  -H "Authorization: Bearer $TOKEN"
```

**Expected Response:**
```json
{
  "id": "uuid",
  "email": "test@example.com",
  "is_active": true
}
```

### 8. Logout Flow
1. Click logout button in header
2. Verify redirect to login page
3. Try to access `/chat` directly

**Expected:**
- Successful logout
- Redirect to login page
- Attempting to access protected routes redirects to login

## Success Criteria

✅ Backend is running and healthy
✅ Frontend is running
✅ Database is accessible
✅ User can log in with valid credentials
✅ Protected routes are accessible when authenticated
✅ Protected routes redirect to login when not authenticated
✅ JWT token verification works
✅ User profile endpoint returns correct data
✅ Logout works correctly
✅ Navigation between pages works

## Phase 1 Complete!

If all tests pass, Phase 1 (Infrastructure and Authentication) is complete and verified.

## Next Steps
Proceed to Phase 2: Project and Document Management
