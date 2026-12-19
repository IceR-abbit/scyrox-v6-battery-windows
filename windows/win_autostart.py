"""Windows startup (HKCU Run registry) management using standard library only."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path


RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
APP_VALUE_NAME = "ScyroxV6Battery"


def resolve_pythonw_executable(executable: str | Path | None = None) -> Path:
    current = Path(executable or sys.executable)
    if current.name.lower() == "pythonw.exe" and current.exists():
        return current
    sibling = current.with_name("pythonw.exe")
    if sibling.exists():
        return sibling
    found = shutil.which("pythonw.exe")
    if found:
        return Path(found)
    return current


def build_autostart_command(
    script_path: Path,
    executable: str | Path | None = None,
) -> str:
    pythonw = resolve_pythonw_executable(executable)
    resolved_script = script_path.resolve()
    return f'"{pythonw}" "{resolved_script}"'


def is_autostart_enabled(value_name: str = APP_VALUE_NAME) -> bool:
    if sys.platform != "win32":
        return False
    import winreg

    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            RUN_KEY_PATH,
            0,
            winreg.KEY_READ,
        ) as key:
            value, _ = winreg.QueryValueEx(key, value_name)
            return bool(value)
    except FileNotFoundError:
        return False
    except OSError:
        return False


def set_autostart_enabled(
    enabled: bool,
    script_path: Path,
    value_name: str = APP_VALUE_NAME,
) -> bool:
    if sys.platform != "win32":
        return False
    import winreg

    if enabled:
        command = build_autostart_command(script_path)
        with winreg.CreateKeyEx(
            winreg.HKEY_CURRENT_USER,
            RUN_KEY_PATH,
            0,
            winreg.KEY_SET_VALUE,
        ) as key:
            winreg.SetValueEx(key, value_name, 0, winreg.REG_SZ, command)
        return True

    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            RUN_KEY_PATH,
            0,
            winreg.KEY_SET_VALUE,
        ) as key:
            winreg.DeleteValue(key, value_name)
    except FileNotFoundError:
        pass
    return False
