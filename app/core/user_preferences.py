"""
User Preferences Persistence Module for ClipForge.
Stores and loads user-selected defaults (such as subtitle style preset, font, size, outline, bold, shadow)
so selections persist across application restarts.
"""

from pathlib import Path
import json
import os
import shutil
import sys
from typing import Any, Dict, Optional


DEFAULT_SUBTITLE_PREFS: Dict[str, Any] = {
    "style_preset": "black_white_flat",
    "primary_color": "&H00000000",
    "outline_color": "&H00FFFFFF",
    "font_name": "Microsoft YaHei",
    "font_size": 10,
    "position": "center",
    "outline_width": 2,
    "shadow": 0,
    "bold": True,
}

DEFAULT_COLOR_MATRIX_PREFS: Dict[str, Any] = {
    "video_bitrate_mode": "6M",
    "custom_bitrate_mbps": 8.0,
    "video_speed": 1.0,
    "audio_pitch_shift": False,
}


def get_default_preferences_path() -> Path:
    """Returns the persistent JSON preferences path for both dev and frozen exe modes."""
    if getattr(sys, "frozen", False):
        base_dir = Path(sys.executable).parent
    else:
        base_dir = Path(__file__).resolve().parent.parent.parent
    return base_dir / "config" / "user_preferences.json"


class UserPreferencesStore:
    """Atomic JSON-backed store for user UI preferences."""

    def __init__(self, prefs_path: Optional[str | Path] = None):
        self.prefs_path = Path(prefs_path).resolve() if prefs_path else get_default_preferences_path()

    def load_all(self) -> Dict[str, Any]:
        if not self.prefs_path.is_file():
            return {}
        try:
            data = json.loads(self.prefs_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def save_all(self, data: Dict[str, Any]) -> None:
        self.prefs_path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = self.prefs_path.with_suffix(".tmp")
        try:
            temp_path.write_text(
                json.dumps(data, ensure_ascii=False, indent=2),
                encoding="utf-8"
            )
            if os.name == "nt" and self.prefs_path.exists():
                os.replace(temp_path, self.prefs_path)
            else:
                shutil.move(str(temp_path), str(self.prefs_path))
        except Exception:
            if temp_path.exists():
                temp_path.unlink(missing_ok=True)
            raise

    def get_subtitle_prefs(self) -> Dict[str, Any]:
        merged = dict(DEFAULT_SUBTITLE_PREFS)
        raw = self.load_all().get("subtitle")
        if isinstance(raw, dict):
            merged.update(raw)
        return merged

    def save_subtitle_prefs(self, updates: Dict[str, Any]) -> Dict[str, Any]:
        data = self.load_all()
        current = dict(DEFAULT_SUBTITLE_PREFS)
        if isinstance(data.get("subtitle"), dict):
            current.update(data["subtitle"])
        current.update(updates)
        data["subtitle"] = current
        self.save_all(data)
        return current

    def get_color_matrix_prefs(self) -> Dict[str, Any]:
        merged = dict(DEFAULT_COLOR_MATRIX_PREFS)
        raw = self.load_all().get("color_matrix")
        if isinstance(raw, dict):
            merged.update(raw)
        return merged

    def save_color_matrix_prefs(self, updates: Dict[str, Any]) -> Dict[str, Any]:
        data = self.load_all()
        current = dict(DEFAULT_COLOR_MATRIX_PREFS)
        if isinstance(data.get("color_matrix"), dict):
            current.update(data["color_matrix"])
        current.update(updates)
        data["color_matrix"] = current
        self.save_all(data)
        return current
