@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
title 采购执行工作台

set "PYTHON_EXE=.venv\Scripts\python.exe"
if not exist "%PYTHON_EXE%" set "PYTHON_EXE=%USERPROFILE%\oa-workbench-venv\Scripts\python.exe"

if not exist "%PYTHON_EXE%" (
  echo.
  echo [提示] 尚未建立采购工作台运行环境。
  echo 请先双击“安装或修复运行环境.cmd”。
  echo.
  pause
  exit /b 1
)

REM localhost 不走系统代理，避免切换 VPN/代理影响本地工作台。
set NO_PROXY=127.0.0.1,localhost
set no_proxy=127.0.0.1,localhost

start "采购执行工作台服务" /min "%PYTHON_EXE%" -m streamlit run app.py --server.address 127.0.0.1 --server.port 8501 --browser.gatherUsageStats false
ping 127.0.0.1 -n 3 >nul
start "" "http://127.0.0.1:8501"
endlocal
