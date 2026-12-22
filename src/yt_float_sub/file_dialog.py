"""Native Windows file dialogs (works natively on Windows and via PowerShell bridge on WSL2)."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from typing import Optional

from PySide6.QtWidgets import QFileDialog, QWidget


def _is_wsl() -> bool:
    if sys.platform != "linux":
        return False
    try:
        return "microsoft" in os.uname().release.lower()
    except Exception:
        return False


def _win_to_wsl_path(win_path: str) -> str:
    m = re.match(r"^([A-Za-z]):[\\/](.*)$", win_path.strip())
    if not m:
        return win_path.strip()
    drive = m.group(1).lower()
    rest = m.group(2).replace("\\", "/")
    return f"/mnt/{drive}/{rest}"


def _run_ps_dialog(script: str) -> Optional[str]:
    try:
        proc = subprocess.run(
            ["powershell.exe", "-NoProfile", "-STA", "-Command", script],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
        )
        out = (proc.stdout or "").strip()
        if proc.returncode == 0 and out:
            return _win_to_wsl_path(out)
    except Exception:
        return None
    return None


def pick_save_file(
    parent: Optional[QWidget],
    title: str,
    default_name: str = "subtitles.txt",
    file_filter: str = "文本文件 (*.txt)|*.txt|所有文件 (*.*)|*.*",
    qt_filter: str = "文本文件 (*.txt);;所有文件 (*)",
) -> Optional[str]:
    """Open native Windows Save File dialog."""
    if _is_wsl():
        safe_title = title.replace("'", "''")
        safe_name = default_name.replace("'", "''")
        safe_filter = file_filter.replace("'", "''")
        ps = (
            "Add-Type -AssemblyName System.Windows.Forms; "
            "$d = New-Object System.Windows.Forms.SaveFileDialog; "
            f"$d.Title = '{safe_title}'; "
            f"$d.FileName = '{safe_name}'; "
            f"$d.Filter = '{safe_filter}'; "
            "$d.RestoreDirectory = $true; "
            "if ($d.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) { Write-Output $d.FileName }"
        )
        return _run_ps_dialog(ps)

    path, _ = QFileDialog.getSaveFileName(parent, title, default_name, qt_filter)
    return path or None


def pick_open_file(
    parent: Optional[QWidget],
    title: str,
    file_filter: str = "ADB 可执行文件 (adb.exe)|adb.exe|所有文件 (*.*)|*.*",
    qt_filter: str = "ADB 可执行文件 (adb.exe adb);;所有文件 (*)",
) -> Optional[str]:
    """Open native Windows Open File dialog."""
    if _is_wsl():
        safe_title = title.replace("'", "''")
        safe_filter = file_filter.replace("'", "''")
        ps = (
            "Add-Type -AssemblyName System.Windows.Forms; "
            "$d = New-Object System.Windows.Forms.OpenFileDialog; "
            f"$d.Title = '{safe_title}'; "
            f"$d.Filter = '{safe_filter}'; "
            "$d.RestoreDirectory = $true; "
            "if ($d.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) { Write-Output $d.FileName }"
        )
        return _run_ps_dialog(ps)

    path, _ = QFileDialog.getOpenFileName(parent, title, "", qt_filter)
    return path or None
