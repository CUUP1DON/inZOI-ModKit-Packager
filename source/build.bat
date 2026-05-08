@echo off
setlocal
cd /d "%~dp0"

set LOG=build_log.txt
echo Build started %date% %time% > %LOG%

echo =========================================
echo  inZOI ModKit Packager -- Build Script
echo =========================================
echo.

echo [1/4] Installing dependencies...
pip install --upgrade pyinstaller sv_ttk Pillow >> %LOG% 2>&1
if errorlevel 1 (
    echo ERROR: pip install failed. See %LOG% for details.
    pause
    exit /b 1
)
echo [1/4] OK >> %LOG%

echo.
echo [2/4] Generating multi-size ICO from PNG...
python _make_icon.py >> %LOG% 2>&1
if errorlevel 1 (
    echo ERROR: Icon conversion failed. See %LOG% for details.
    pause
    exit /b 1
)
echo [2/4] OK >> %LOG%

echo.
echo [3/4] Building executable...
pyinstaller ^
  --clean ^
  --onefile ^
  --windowed ^
  --distpath "%~dp0output" ^
  --collect-all sv_ttk ^
  --collect-all PIL ^
  --add-data "icon/Inzoibuild copy.png;icon" ^
  --add-data "icon/Inzoibuild.ico;icon" ^
  --icon "icon/Inzoibuild.ico" ^
  --name "inZOI ModKit Packager" ^
  modkit_packager.py >> %LOG% 2>&1
if errorlevel 1 (
    echo ERROR: PyInstaller build failed. See %LOG% for details.
    pause
    exit /b 1
)
echo [3/4] OK >> %LOG%

echo.
echo [4/4] Done! Full log saved to %LOG%
echo.
echo   Executable:  output\inZOI ModKit Packager.exe
echo.
echo   NOTE: If the icon still shows incorrectly in Explorer, right-click
echo   the dist\ folder, choose Refresh, or sign out and back in to clear
echo   Windows' icon cache.
echo.
pause
