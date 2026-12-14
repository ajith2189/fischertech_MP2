@echo off
rem Starts the AIDA agent GUI. Double-click this file, or run it from a terminal.
rem Close the window (or press Ctrl+C) to stop the agent.
cd /d "%~dp0"

rem If the agent is already running on port 8501, just open it in the browser.
netstat -ano | findstr /R /C:":8501 .*LISTENING" >nul
if %errorlevel%==0 (
    echo Agent is already running. Opening http://localhost:8501
    start "" http://localhost:8501
    exit /b 0
)

echo Starting the agent at http://localhost:8501 ...
start "" http://localhost:8501
".venv\Scripts\python.exe" -m streamlit run app.py --server.address localhost --server.port 8501 --server.headless true --browser.gatherUsageStats false
pause
