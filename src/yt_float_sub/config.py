"""Application configuration management."""

from __future__ import annotations

import json
import shutil
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import List


def _default_adb_path() -> str:
    if shutil.which("adb"):
        return "adb"
    if sys.platform == "win32":
        candidates = [
            Path.home() / "platform-tools" / "adb.exe",
            Path("C:/platform-tools/adb.exe"),
            Path.home() / "AppData/Local/Android/Sdk/platform-tools/adb.exe",
        ]
        for c in candidates:
            if c.exists():
                return str(c)
    return "adb"


DEFAULT_CONFIG_PATH = Path.cwd() / "config.json"


DEFAULT_MEDIA_PACKAGES = [
    "com.google.android.youtube",
    "app.revanced.android.youtube",
    "app.rvx.android.youtube",
    "com.netease.cloudmusic",
    "com.netease.cloudmusic.lite",
    "com.spotify.music",
    "com.spotify.lite",
]


@dataclass
class AppConfig:
    # Window geometry & appearance
    window_x: int = 200
    window_y: int = 760
    window_width: int = 940
    window_height: int = 150
    primary_font_size: int = 24
    secondary_font_size: int = 20
    font_family: str = "Microsoft YaHei UI"
    primary_color: str = "#FFFFFF"
    secondary_color: str = "#FFE082"
    line_spacing: int = 6
    bilingual_gap: int = 8
    text_shadow_enabled: bool = True
    text_opacity: float = 0.95  # 0.2 ~ 1.0
    bg_opacity: float = 0.0  # 0.0 = pure text overlay
    always_on_top: bool = True
    locked: bool = False
    right_click_pauses_phone: bool = True
    show_bilingual: bool = True

    # Subtitle & sync settings
    primary_lang: str = "auto"  # "auto" picks video's original/manual track or en
    secondary_lang: str = "zh-Hans"
    offset_ms: int = 0
    poll_interval_sec: float = 1.2

    # ADB, FerroLing Wi-Fi & network settings
    connection_mode: str = "auto"  # "auto" | "ferroling" | "adb"
    ferroling_host: str = ""  # Optional manual phone IP for FerroLing companion app
    adb_path: str = field(default_factory=_default_adb_path)
    adb_serial: str = ""  # Optional device serial if multiple devices attached
    proxy: str = ""  # e.g. "http://127.0.0.1:7890"
    youtube_packages: List[str] = field(
        default_factory=lambda: list(DEFAULT_MEDIA_PACKAGES)
    )

    @classmethod
    def load(cls, path: Path = DEFAULT_CONFIG_PATH) -> "AppConfig":
        if not path.exists():
            return cls()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return cls()
        valid_fields = {f for f in cls.__dataclass_fields__}
        filtered = {k: v for k, v in data.items() if k in valid_fields}
        cfg = cls(**filtered)
        # Ensure NetEase & Spotify packages are automatically included for upgraded configs
        for pkg in DEFAULT_MEDIA_PACKAGES:
            if pkg not in cfg.youtube_packages:
                cfg.youtube_packages.append(pkg)
        return cfg

    def save(self, path: Path = DEFAULT_CONFIG_PATH) -> None:
        path.write_text(
            json.dumps(asdict(self), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
