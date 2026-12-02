@echo off
chcp 65001 >nul
cd /d "%~dp0"
title CRM Slice Miami
if exist ".venv\Scripts\python.exe" (set PY=".venv\Scripts\python.exe") else (set PY=python)
echo Regenerando Excel...
%PY% -m src.build_excel
echo.
echo Iniciando CRM en http://127.0.0.1:8050 (cierra esta ventana para detenerlo)
%PY% -m src.crm_app
pause
