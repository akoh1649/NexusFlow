@echo off
chcp 65001 >nul 2>&1
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
set "LOG=%~dp0startup.log"
cd /d "%~dp0"

echo NexusFlow v25 > "%LOG%"
echo Time: %DATE% %TIME% >> "%LOG%"

echo.
echo   NexusFlow v25 - Starting...
echo.

REM --- Python check ---
python -X utf8 -c "import sys; sys.path.insert(0,chr(46)); from app.server import app; print(chr(79)+chr(75))" >> "%LOG%" 2>&1
if errorlevel 1 (
    echo [ERROR] Server failed to load. See startup.log
    type "%LOG%"
    pause & exit /b 1
)

REM --- Python deps ---
echo [1/3] Checking Python dependencies...
REM --prefer-binary avoids building source packages (e.g. uvloop, which is
REM  Unix-only and has no Windows wheel, causing a build error).
REM  pip will pick a pre-built wheel if one exists, otherwise skip source-only packages.
python -m pip install -r requirements.txt -q ^
    --prefer-binary ^
    --disable-pip-version-check >> "%LOG%" 2>&1
if errorlevel 1 (
    echo [WARN] Some packages may not have installed correctly. See startup.log for details.
    echo        This is usually safe to ignore on Windows if uvloop is mentioned.
)

REM --- Frontend ---
if not exist "frontend\dist\index.html" goto BUILD
if not exist "frontend\node_modules" goto BUILD
goto LAUNCH

:BUILD
echo [2/3] Building frontend (first run, ~30s)...
cd frontend
if not exist "node_modules" (
    echo       Installing npm packages...
    call npm install --legacy-peer-deps >> "%LOG%" 2>&1
    if errorlevel 1 ( echo npm install failed & cd .. & type "%LOG%" & pause & exit /b 1 )
)
call npm run build >> "%LOG%" 2>&1
if errorlevel 1 ( echo npm build failed & cd .. & type "%LOG%" & pause & exit /b 1 )
cd ..

:LAUNCH
echo [3/3] Starting server...
echo.
echo   Open http://localhost:8000 in your browser
echo   Press Ctrl+C to stop
echo.
python -X utf8 -m uvicorn app.server:app --host 0.0.0.0 --port 8000

pause
