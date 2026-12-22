@echo off
chcp 65001 >nul
setlocal

cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [yt-float-sub] 正在创建 Python 虚拟环境...
    python -m venv .venv
    if errorlevel 1 (
        echo [错误] 未找到 Python，请先安装 Python 3.10+ 并勾选 Add to PATH。
        pause
        exit /b 1
    )
    echo [yt-float-sub] 正在安装依赖...
    ".venv\Scripts\pip.exe" install -r requirements.txt
    if errorlevel 1 (
        echo [错误] 依赖安装失败，请检查网络连接。
        pause
        exit /b 1
    )
)

set PYTHONPATH=%CD%\src
start "" ".venv\Scripts\pythonw.exe" -m yt_float_sub.main
