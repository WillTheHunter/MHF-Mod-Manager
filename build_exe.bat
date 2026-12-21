@echo off
rem ============================================================================
rem  Builds MHFModManager.exe  (no Python needed to RUN the result)
rem  Works with ANY installed Python 3.9+: it fetches its own Python 3.13 (via uv) into build_venv for the build.
rem  PySide6 is pinned to 6.9.3 because newer Qt needs icuuc.dll, which Wine/Proton lacks.
rem  Result: dist_exe\MHFModManager\MHFModManager.exe   -> zip that whole folder and share it.
rem ============================================================================
setlocal
cd /d "%~dp0"
set "PY0=py"
where py >nul 2>nul || set "PY0=python"
echo [1/4] preparing an isolated build environment (downloads Python 3.13 for the build only; your own Python is not touched)...
%PY0% -m pip install --user --quiet uv || goto :fail
%PY0% -m uv venv "%~dp0build_venv" --python 3.13 --clear || goto :fail
set "PY=%~dp0build_venv\Scripts\python.exe"
%PY0% -m uv pip install --python "%PY%" "PySide6==6.9.3" "shiboken6==6.9.3" py7zr rarfile pyinstaller || goto :fail
echo [2/4] building the exe (takes a few minutes)...
set PYTHONDONTWRITEBYTECODE=1
"%PY%" -m PyInstaller --noconfirm --clean --windowed --name MHFModManager --icon "%~dp0assets\app.ico" ^
  --add-data "%~dp0assets;assets" --collect-all py7zr --hidden-import mm.filepatch --hidden-import mm.patchui --hidden-import mm.gamedata --hidden-import mm.stalk --hidden-import configparser --hidden-import struct --hidden-import json --hidden-import re --hidden-import zlib --hidden-import hashlib --hidden-import shutil --exclude-module pkg_resources ^
  --distpath "%~dp0dist_exe" --workpath "%~dp0build_tmp" --specpath "%~dp0build_tmp" "%~dp0ModManager.pyw" || goto :fail
echo [3/4] copying loader files next to the exe...
set OUT=dist_exe\MHFModManager
xcopy /E /I /Y core "%OUT%\core" >nul
xcopy /E /I /Y mod_packages "%OUT%\mod_packages" >nul
xcopy /E /I /Y sdk "%OUT%\sdk" >nul
copy /Y README.txt "%OUT%\" >nul
copy /Y MOD_FORMAT.txt "%OUT%\" >nul
echo [4/4] self test...
"%OUT%\MHFModManager.exe" --selftest --no-elevate
rmdir /S /Q build_tmp 2>nul
rmdir /S /Q build_venv 2>nul
echo.
echo Done:  %OUT%\MHFModManager.exe
pause
exit /b 0
:fail
echo.
echo BUILD FAILED - see the messages above.
pause
exit /b 1
