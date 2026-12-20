@echo off
rem Portwright launcher for Windows (cmd and PowerShell). Runs bin\portwright.py with Python 3.9+.
setlocal
set "PW_PY=%PORTWRIGHT_PYTHON%"
if not defined PW_PY (
  where py >nul 2>nul && set "PW_PY=py -3"
)
if not defined PW_PY set "PW_PY=python"
%PW_PY% -I -X utf8 "%~dp0portwright.py" %*
exit /b %ERRORLEVEL%
