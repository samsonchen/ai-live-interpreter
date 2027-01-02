@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
title AI Live Interpreter

rem Messages follow the Windows display language: any Chinese setting shows Traditional Chinese, anything else English.
set "UILANG="
for /f "usebackq delims=" %%L in (`powershell -NoProfile -Command "(Get-UICulture).Name" 2^>nul`) do set "UILANG=%%L"
set "AI_LIVE_INTERPRETER_CONSOLE_LANG=en"
set "M_INSTALL=Installing uv for this user. This happens only once and needs the internet."
set "M_NO_UV=uv could not be installed. Check the internet connection, then start again."
set "M_START=Starting. The first start installs Python and the packages and takes a few minutes."
set "M_FAILED=It stopped with an error. Read the messages above, then press any key to close this window."
if /i not "%UILANG:~0,2%"=="zh" goto messages_ready
set "AI_LIVE_INTERPRETER_CONSOLE_LANG=zh-TW"
set "M_INSTALL=正在為這個使用者安裝 uv。只有第一次需要，而且要連上網路。"
set "M_NO_UV=無法安裝 uv。請檢查網路連線，再重新啟動。"
set "M_START=啟動中。第一次啟動會安裝 Python 和套件，需要幾分鐘。"
set "M_FAILED=程式因錯誤而停止。請看上面的訊息，再按任意鍵關閉這個視窗。"
:messages_ready

rem Already running, maybe from another folder: open its page. uv can't change the packages while they are in use.
rem Full paths, because other programs are also called find and curl.
if not "%~1"=="" goto not_running
"%SystemRoot%\System32\curl.exe" -s -m 2 --noproxy "*" http://127.0.0.1:8400/api/healthz 2>nul | "%SystemRoot%\System32\find.exe" "ai-live-interpreter-console" >nul
if errorlevel 1 goto not_running
start "" http://127.0.0.1:8400/
exit /b 0
:not_running

set "UV=uv"
where uv >nul 2>nul
if not errorlevel 1 goto run
set "UV=%USERPROFILE%\.local\bin\uv.exe"
if exist "%UV%" goto run
echo %M_INSTALL%
powershell -NoProfile -ExecutionPolicy ByPass -Command "irm https://astral.sh/uv/install.ps1 | iex"
if exist "%UV%" goto run
echo.
echo %M_NO_UV%
pause >nul
exit /b 1

:run
rem Some offices, schools and antivirus programs inspect HTTPS with their own certificate that only Windows knows; let uv trust it, too.
set "UV_SYSTEM_CERTS=1"
set "PYTHONUTF8=1"
rem Not in this folder: Windows allows 260 characters for a path, and the packages need many of them.
set "UV_PROJECT_ENVIRONMENT=%LOCALAPPDATA%\ai-live-interpreter-console\venv"
echo %M_START%
echo.
"%UV%" run --python 3.13 --frozen --no-dev --project app\console ai-live-interpreter-console %*
if errorlevel 1 goto failed
exit /b 0

:failed
echo.
echo %M_FAILED%
pause >nul
exit /b 1
