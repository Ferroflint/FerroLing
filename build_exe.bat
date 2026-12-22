@echo off
chcp 65001 >nul
setlocal

cd /d "%~dp0"

echo [yt-float-sub] 正在准备打包环境...
where uv >nul 2>&1
if %errorlevel%==0 (
    uv venv .venv-build --python 3.12
    uv pip install --python .venv-build\Scripts\python.exe -r requirements.txt pyinstaller
    ".venv-build\Scripts\pyinstaller.exe" --noconfirm --clean --onefile --windowed --name YTFloatSub --paths src --exclude-module PySide6.QtWebEngine --exclude-module PySide6.QtWebEngineCore --exclude-module PySide6.QtWebEngineWidgets --exclude-module PySide6.QtPdf --exclude-module PySide6.Qt3DCore --exclude-module PySide6.QtMultimedia --exclude-module PySide6.QtQml --exclude-module PySide6.QtQuick launcher.py
) else (
    python -m venv .venv-build
    ".venv-build\Scripts\pip.exe" install -r requirements.txt pyinstaller
    ".venv-build\Scripts\pyinstaller.exe" --noconfirm --clean --onefile --windowed --name YTFloatSub --paths src --exclude-module PySide6.QtWebEngine --exclude-module PySide6.QtWebEngineCore --exclude-module PySide6.QtWebEngineWidgets --exclude-module PySide6.QtPdf --exclude-module PySide6.Qt3DCore --exclude-module PySide6.QtMultimedia --exclude-module PySide6.QtQml --exclude-module PySide6.QtQuick launcher.py
)

echo.
echo [完成] 输出文件: %CD%\dist\YTFloatSub.exe
pause
