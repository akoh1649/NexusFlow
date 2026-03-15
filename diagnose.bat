@echo off
chcp 65001 >nul 2>&1
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
set "LOG=%~dp0diagnose.txt"
cd /d "%~dp0"

echo NexusFlow v21 - Full Diagnose > "%LOG%"
echo ================================== >> "%LOG%"
echo Date: %DATE%  Time: %TIME% >> "%LOG%"
echo Root: %CD% >> "%LOG%"
echo. >> "%LOG%"

REM --- Environment ---
python --version >> "%LOG%" 2>&1
node --version >> "%LOG%" 2>&1
python -m pip --version >> "%LOG%" 2>&1
echo. >> "%LOG%"

REM --- Key packages ---
python -c "import uvicorn; print('uvicorn', uvicorn.__version__)" >> "%LOG%" 2>&1
python -c "import pydantic_ai; print('pydantic_ai', pydantic_ai.__version__)" >> "%LOG%" 2>&1
python -c "import fastapi; print('fastapi', fastapi.__version__)" >> "%LOG%" 2>&1
echo. >> "%LOG%"

REM --- Test server import (catches all ImportError crashes) ---
echo [TEST] Importing server... >> "%LOG%"
python -X utf8 -c "import sys; sys.path.insert(0,chr(46)); from app.server import app; print(chr(91)+chr(79)+chr(75)+chr(93)+chr(32)+chr(83)+chr(101)+chr(114)+chr(118)+chr(101)+chr(114)+chr(32)+chr(105)+chr(109)+chr(112)+chr(111)+chr(114)+chr(116)+chr(32)+chr(79)+chr(75))" >> "%LOG%" 2>&1
if errorlevel 1 (
    echo [FAIL] Server import FAILED - see error above >> "%LOG%"
) else (
    echo [OK] Server import passed >> "%LOG%"
)
echo. >> "%LOG%"

REM --- Try actually starting server for 8 seconds ---
echo [TEST] Starting server for 8 seconds... >> "%LOG%"
echo (Any errors below are the real crash cause) >> "%LOG%"
python -X utf8 -m uvicorn app.server:app --host 0.0.0.0 --port 18999 --timeout-graceful-shutdown 1 >> "%LOG%" 2>&1 &
timeout /t 8 /nobreak >nul
taskkill /f /im python.exe >nul 2>&1
echo. >> "%LOG%"
echo [TEST] Server run complete >> "%LOG%"
echo. >> "%LOG%"

REM --- Show results ---
echo ================================== >> "%LOG%"
type "%LOG%"
echo.
echo Full log at: %CD%\diagnose.txt
echo.
pause
