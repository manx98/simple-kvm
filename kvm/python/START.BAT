@echo off
setlocal
if not exist "%~dp0KVM.PYZ" exit /b 1
where py.exe >nul 2>&1
if not errorlevel 1 (
  py -3 "%~dp0KVM.PYZ" %*
) else (
  where python.exe >nul 2>&1
  if errorlevel 1 (
    echo Install native Windows Python 3.6 or later.
    pause
    exit /b 1
  )
  python "%~dp0KVM.PYZ" %*
)
set "rc=%errorlevel%"
if not "%rc%"=="0" if "%~1"=="" pause
exit /b %rc%
