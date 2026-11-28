@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

echo YT Downloader -- setup ^& launch
echo.

rem ------------------------------------------------------------- Python --
set "PYTHON="
where python >nul 2>&1 && set "PYTHON=python"
if not defined PYTHON (
    where py >nul 2>&1 && set "PYTHON=py"
)
if not defined PYTHON (
    echo   X Python not found.
    echo     Install it from https://www.python.org/downloads/  (get 3.9+^)
    echo     During setup, tick "Add python.exe to PATH".
    pause
    exit /b 1
)
for /f "tokens=2" %%v in ('%PYTHON% --version 2^>^&1') do set PYVER=%%v
echo   OK  Python %PYVER% found (%PYTHON%^)

rem ------------------------------------------------------------- tkinter --
%PYTHON% -c "import tkinter" >nul 2>&1
if errorlevel 1 (
    echo   X  tkinter isn't available for %PYTHON%.
    echo      Reinstall Python from https://www.python.org/downloads/ using the
    echo      official installer -- it bundles tkinter by default.
    pause
    exit /b 1
)
echo   OK  tkinter available

rem ------------------------------------------------------------------ pip --
echo.
echo Checking Python packages...
%PYTHON% -m pip install -q -r requirements.txt
if errorlevel 1 (
    echo   X  pip install failed -- see the error above.
    pause
    exit /b 1
)
echo   OK  yt-dlp installed/up to date

rem --------------------------------------------------------------- ffmpeg --
echo.
echo Checking system tools...
where ffmpeg >nul 2>&1
if errorlevel 1 (
    echo   !  ffmpeg not found -- muxing/reporting will fail without it.
    echo      Install it with:  winget install ffmpeg
    echo      ^(or download from https://ffmpeg.org/download.html and add it to PATH^)
) else (
    echo   OK  ffmpeg found
)

rem ----------------------------------------------------------- JS runtime --
set "JSFOUND="
for %%r in (deno node bun qjs) do (
    if not defined JSFOUND (
        where %%r >nul 2>&1 && set "JSFOUND=%%r"
    )
)
if defined JSFOUND (
    echo   OK  JS runtime found ^(!JSFOUND!^) -- the app auto-detects and uses whichever you have
) else (
    echo   !  No JS runtime found ^(deno/node/bun/quickjs^) -- yt-dlp needs one to solve
    echo      YouTube's player challenge, or downloads will fail/be low quality.
    echo      Recommended, zero extra config:  winget install --id=DenoLand.Deno
)

rem -------------------------------------------------------------- launch --
echo.
echo Launching YT Downloader...
%PYTHON% yt_downloader_gui.py
if errorlevel 1 (
    echo.
    echo The app exited with an error -- see above.
    pause
)
