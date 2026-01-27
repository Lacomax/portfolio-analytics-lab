@echo off
REM Start Trading Dashboard
REM Opens at http://localhost:8501

cd /d "%~dp0"
streamlit run dashboard_app.py
