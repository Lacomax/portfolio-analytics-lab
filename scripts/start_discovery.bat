@echo off
REM Discovery Daemon Start Script
REM Runs symbol discovery every hour

cd /d "%~dp0.."

echo ======================================
echo DISCOVERY DAEMON
echo ======================================
echo.

if "%1"=="background" (
    echo Starting in background mode...
    start "Discovery Daemon" /MIN cmd /c "python discover_symbols.py --full --daemon --interval 60 --top 25"
    echo Daemon started in minimized window.
    echo Check data/discovery.db for results.
    echo Use: python discover_symbols.py --history
) else if "%1"=="stop" (
    echo Stopping daemon...
    taskkill /FI "WINDOWTITLE eq Discovery Daemon*" /F 2>nul
    echo Daemon stopped.
) else (
    echo Running in foreground mode (Ctrl+C to stop)...
    python discover_symbols.py --full --daemon --interval 60 --top 25
)
