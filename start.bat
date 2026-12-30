@echo off
rem Double-click to run the app on this computer. Close the window to stop it.
cd /d "%~dp0"
set "PY=%USERPROFILE%\anaconda3\python.exe"
if not exist "%PY%" set "PY=python"
if not exist ".venv\Scripts\python.exe" (
  echo First start: setting things up. This needs internet.
  "%PY%" -m venv .venv || goto failed
)
rem The AI key is optional. It is read from your Windows user settings, never from a file in this folder.
for /f "tokens=2,*" %%a in ('reg query HKCU\Environment /v LLM_API_KEY 2^>nul') do set "LLM_API_KEY=%%b"
".venv\Scripts\python.exe" -m pip install -q -r requirements.txt || goto failed
start "" /b cmd /c "timeout /t 4 /nobreak >nul & start "" http://127.0.0.1:8010"
".venv\Scripts\python.exe" -m uvicorn app:app --host 127.0.0.1 --port 8010
:failed
echo.
echo The app stopped. If there is an error above, copy it into the chat.
pause
