@echo off
setlocal

set "ROOT=%~dp0"
cd /d "%ROOT%"

if not exist "%ROOT%backend\venv\Scripts\python.exe" (
    echo [ERROR] Backend virtual environment not found.
    echo Create it with: cd backend ^&^& python -m venv venv
    pause
    exit /b 1
)

if not exist "%ROOT%frontend\node_modules" (
    echo [ERROR] Frontend dependencies are not installed.
    echo Install them with: cd frontend ^&^& npm install
    pause
    exit /b 1
)

echo Starting Project Intelligence AI...

start "Project Intelligence Backend" cmd /k "cd /d ""%ROOT%backend"" && call venv\Scripts\activate.bat && python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000"

start "Project Intelligence Ingestion Worker" cmd /k "cd /d ""%ROOT%backend"" && call venv\Scripts\activate.bat && python -m app.workers.ingestion_worker"
start "Project Intelligence Embedding Worker" cmd /k "cd /d ""%ROOT%backend"" && call venv\Scripts\activate.bat && python -m app.workers.embedding_worker"

start "Project Intelligence Frontend" cmd /k "cd /d ""%ROOT%frontend"" && npm run dev"

echo Backend:  http://localhost:8000
echo Frontend: http://localhost:3000
echo.
echo Both applications were started in separate terminal windows.

timeout /t 3 /nobreak >nul
start "" "http://localhost:3000"

endlocal
