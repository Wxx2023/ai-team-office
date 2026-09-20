@echo off
setlocal
set "HERE=%~dp0"
set "PY="
rem 依次探测已知的 Python 安装位置，避免用到会失败的应用商店占位程序。
for /d %%D in ("%LOCALAPPDATA%\Python\pythoncore-*") do if exist "%%~fD\pythonw.exe" set "PY=%%~fD\pythonw.exe"
if not defined PY for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*") do if exist "%%~fD\pythonw.exe" set "PY=%%~fD\pythonw.exe"
if not defined PY if exist "%LOCALAPPDATA%\Python\bin\pythonw.exe" set "PY=%LOCALAPPDATA%\Python\bin\pythonw.exe"
if not defined PY for %%P in (pythonw.exe) do if not "%%~$PATH:P"=="" set "PY=%%~$PATH:P"
if not defined PY (
  echo.
  echo   未找到 Python，无法启动 AI 总裁办。
  echo   请先安装 Python 3.11 或更高版本，然后重新运行本文件。
  echo.
  pause
  exit /b 1
)
start "" "%PY%" "%HERE%launch.py"