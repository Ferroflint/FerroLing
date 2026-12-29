@echo off
chcp 65001 >nul
setlocal

pushd "%~dp0" || (
    echo [错误] 无法切换到脚本所在目录: %~dp0
    pause
    exit /b 1
)

set "BUILD_ROOT=%TEMP%\yt-float-sub-build"
set "VENV_DIR=%BUILD_ROOT%\venv"
set "WORK_DIR=%BUILD_ROOT%\work"
set "SPEC_DIR=%BUILD_ROOT%\spec"
if not exist "%BUILD_ROOT%" mkdir "%BUILD_ROOT%"

echo [yt-float-sub] 正在准备打包环境...
where uv >nul 2>&1
if %errorlevel%==0 (
    if not exist "%VENV_DIR%\Scripts\python.exe" (
        uv venv "%VENV_DIR%" --python 3.12 || goto :fail
    )
    uv pip install --python "%VENV_DIR%\Scripts\python.exe" -r requirements.txt pyinstaller || goto :fail
) else (
    if not exist "%VENV_DIR%\Scripts\python.exe" (
        python -m venv "%VENV_DIR%" || goto :fail
    )
    "%VENV_DIR%\Scripts\pip.exe" install -r requirements.txt pyinstaller || goto :fail
)

echo [yt-float-sub] 正在使用 PyInstaller 打包 YTFloatSub.exe...
"%VENV_DIR%\Scripts\pyinstaller.exe" --noconfirm --clean --onefile --windowed --name YTFloatSub --paths src --distpath dist --workpath "%WORK_DIR%" --specpath "%SPEC_DIR%" --exclude-module PySide6.QtWebEngine --exclude-module PySide6.QtWebEngineCore --exclude-module PySide6.QtWebEngineWidgets --exclude-module PySide6.QtPdf --exclude-module PySide6.Qt3DCore --exclude-module PySide6.QtMultimedia --exclude-module PySide6.QtQml --exclude-module PySide6.QtQuick launcher.py || goto :fail

echo.
echo [完成] 输出文件: %CD%\dist\YTFloatSub.exe
popd
pause
exit /b 0

:fail
echo.
echo [失败] 打包过程中出现错误，请检查上方日志。
popd
pause
exit /b 1
