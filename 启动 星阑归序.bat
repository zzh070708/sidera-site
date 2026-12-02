@echo off
chcp 65001 >nul
cd /d "%~dp0"
title 星阑归序 · 本地预览（摄像头手势需要这个窗口）

where py >nul 2>nul
if not errorlevel 1 goto usepy
where python >nul 2>nul
if not errorlevel 1 goto usepython
goto useps

:usepy
py -3 _tools\serve.py
goto end

:usepython
python _tools\serve.py
goto end

:useps
echo 未找到 Python 3，改用系统自带的 PowerShell 启动。
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0_tools\serve.ps1"
goto end

:end
echo.
echo 服务已停止。关闭本窗口即可。
pause
