@echo off
setlocal
cd /d "%~dp0" || exit /b 1
if not exist "Atlas.py" goto :incomplete
if not exist "requirements.txt" goto :incomplete
if not exist "scripts\check_local_model.py" goto :incomplete
where.exe uv.exe >nul 2>nul
if errorlevel 1 goto :needuv
echo.
echo   Atlas Caliper - local workspace
echo.
echo   1   Try the sample with Python checks
echo   2   Open the workspace with local Gemma
echo   3   Test Gemma on three synthetic schedules
echo   Q   Quit
echo.
echo   First use may download Python 3.12 and the project libraries.
echo   For 2 and 3, install Gemma in LM Studio first. See START-HERE.md.
echo.
choice /c 123Q /n /m "Select 1, 2, 3 or Q: "
if errorlevel 5 goto :failed
if errorlevel 4 exit /b 0
if errorlevel 3 goto :compare
if errorlevel 2 goto :gemma
if not errorlevel 1 goto :failed
uv.exe run --python 3.12 --with-requirements requirements.txt python Atlas.py
if errorlevel 1 goto :failed
exit /b 0

:gemma
uv.exe run --python 3.12 --with-requirements requirements.txt python Atlas.py --lm-studio
if errorlevel 1 goto :failed
exit /b 0

:compare
uv.exe run --python 3.12 --with-requirements requirements.txt python scripts\check_local_model.py
if errorlevel 1 goto :failed
echo All three comparisons passed. Six Gemma responses were accepted for each review.
pause
exit /b 0

:needuv
echo Install uv from https://docs.astral.sh/uv/getting-started/installation/
echo Then reopen this launcher. See START-HERE.md for a Python-only setup.
goto :failed

:incomplete
echo Extract the entire Atlas ZIP before starting.
:failed
echo See START-HERE.md for setup and troubleshooting.
pause
exit /b 1
