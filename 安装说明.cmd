@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
title 安装或修复采购工作台环境

where py >nul 2>nul
if errorlevel 1 (
  echo 未检测到 Python Launcher ^(py^)。
  echo 请先安装 Python，并勾选 Add Python to PATH。
  pause
  exit /b 1
)

REM 优先尝试项目内 .venv；公司电脑若禁止 Python 向当前目录写入，
REM 自动改用用户目录中的 oa-workbench-venv。
set "VENV_DIR=%CD%\.venv"
set "PYTHON_EXE=%VENV_DIR%\Scripts\python.exe"

if not exist "%PYTHON_EXE%" (
  echo 正在尝试在项目目录创建虚拟环境...
  py -m venv "%VENV_DIR%" >nul 2>nul
)

if not exist "%PYTHON_EXE%" (
  echo 当前项目目录禁止 Python 创建 .venv，自动改用用户目录。
  set "VENV_DIR=%USERPROFILE%\oa-workbench-venv"
  set "PYTHON_EXE=%USERPROFILE%\oa-workbench-venv\Scripts\python.exe"
  if not exist "%PYTHON_EXE%" py -m venv "%USERPROFILE%\oa-workbench-venv"
)

if not exist "%PYTHON_EXE%" (
  echo.
  echo 创建 Python 环境失败，请把当前窗口截图发给 ChatGPT。
  pause
  exit /b 1
)

echo 正在安装/修复依赖...
"%PYTHON_EXE%" -m pip install -r requirements.txt

if errorlevel 1 (
  echo.
  echo 依赖安装失败，请把当前窗口截图发给 ChatGPT。
  pause
  exit /b 1
)

echo.
echo 完成。以后直接双击“启动采购工作台.cmd”。
pause
endlocal
