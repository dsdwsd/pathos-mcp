@echo off
setlocal EnableExtensions

if "%PATHOS_BRIDGE_PORT%"=="" set "PATHOS_BRIDGE_PORT=18765"
set "SCRIPT_DIR=%~dp0"

if not "%PATHOS_GAME_DIR%"=="" (
    if not exist "%PATHOS_GAME_DIR%\PathosGame.exe" (
        echo [ERROR] PathosGame.exe not found in PATHOS_GAME_DIR: "%PATHOS_GAME_DIR%"
        exit /b 1
    )
    cd /d "%PATHOS_GAME_DIR%"
    PathosGame.exe wm du %*
    exit /b %ERRORLEVEL%
)

if exist "PathosGame.exe" (
    PathosGame.exe wm du %*
    exit /b %ERRORLEVEL%
)

if exist "%SCRIPT_DIR%..\Game\PathosGame.exe" (
    cd /d "%SCRIPT_DIR%..\Game"
    PathosGame.exe wm du %*
    exit /b %ERRORLEVEL%
)

echo PathosGame.exe was not found.
echo.
echo Usage:
echo   1. Set PATHOS_GAME_DIR to the Pathos directory containing PathosGame.exe:
echo        set PATHOS_GAME_DIR=C:\path\to\Pathos
echo        %~nx0 [extra args]
echo   2. Or place the game files under "%SCRIPT_DIR%..\Game\" ^(containing PathosGame.exe^).
echo   3. Or run this script directly from the directory containing PathosGame.exe.
echo.
echo Environment variables:
echo   PATHOS_BRIDGE_PORT  HTTP bridge port ^(default: 18765^)
echo   DOTNET_ROOT         Optional custom .NET runtime root
exit /b 1
