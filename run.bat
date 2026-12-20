@echo off
rem stlxw 启动器：首次运行会把依赖装到本目录的 .venv 里，之后直接起
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo [1/2] 首次运行，建虚拟环境...
  py -3 -m venv .venv || python -m venv .venv
  if errorlevel 1 goto :fail
  ".venv\Scripts\python.exe" -m pip install --upgrade pip
  ".venv\Scripts\python.exe" -m pip install "Pillow>=9" winsdk dxcam
)
echo [2/2] 启动识屏翻译...
set PYTHONPATH=%~dp0
".venv\Scripts\python.exe" -m stlxw %*
if errorlevel 1 goto :fail
exit /b 0
:fail
echo.
echo 启动失败。把这行输出发给开发者：Apache/依赖安装或系统 OCR 需要确认。
pause
exit /b 1
