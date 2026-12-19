"""Shared UI state, settings, and formatting helpers for the Windows app."""

from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any


TRAY_TOOLTIP_MAX_LENGTH = 127


@dataclass(frozen=True)
class BatterySnapshot:
    connected: bool = False
    charging: bool = False
    cached: bool = False
    level: int = 0
    raw_level: int = 0
    target_level: int = 0
    voltage_mv: int = 0
    mode: str = ""
    error: str = "正在读取…"

    @classmethod
    def from_result(cls, result: dict[str, Any]) -> BatterySnapshot:
        connected = result.get("connected") is True
        if not connected:
            return cls(
                connected=False,
                mode=str(result.get("mode") or ""),
                error=str(result.get("error") or "鼠标未连接"),
            )
        level = max(0, min(100, int(result.get("level", 0))))
        raw_level = max(0, min(100, int(result.get("raw_level", level))))
        target_level = max(0, min(100, int(result.get("target_level", level))))
        voltage_mv = max(0, int(result.get("voltage_mv", 0)))
        return cls(
            connected=True,
            charging=result.get("charging") is True,
            cached=result.get("cached") is True,
            level=level,
            raw_level=raw_level,
            target_level=target_level,
            voltage_mv=voltage_mv,
            mode=str(result.get("mode") or ""),
            error="",
        )


@dataclass
class WindowSettings:
    show_floating: bool = False
    always_on_top: bool = True
    floating_x: int | None = None
    floating_y: int | None = None


def settings_file_path() -> Path:
    configured_state_home = os.environ.get("XDG_STATE_HOME")
    if configured_state_home:
        base_dir = Path(configured_state_home)
    elif sys.platform == "win32":
        local_app_data = os.environ.get("LOCALAPPDATA")
        base_dir = (
            Path(local_app_data)
            if local_app_data
            else Path.home() / "AppData" / "Local"
        )
    else:
        base_dir = Path.home() / ".local" / "state"
    return base_dir / "scyrox-v6-battery" / "windows_settings.json"


def load_window_settings(path: Path | None = None) -> WindowSettings:
    target = path or settings_file_path()
    if not target.exists():
        return WindowSettings()
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
        floating_x = data.get("floating_x")
        floating_y = data.get("floating_y")
        return WindowSettings(
            show_floating=bool(data.get("show_floating", False)),
            always_on_top=bool(data.get("always_on_top", True)),
            floating_x=int(floating_x) if isinstance(floating_x, (int, float)) else None,
            floating_y=int(floating_y) if isinstance(floating_y, (int, float)) else None,
        )
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return WindowSettings()


def save_window_settings(
    settings: WindowSettings,
    path: Path | None = None,
) -> None:
    target = path or settings_file_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    temp_path = target.with_suffix(f".{os.getpid()}.tmp")
    temp_path.write_text(
        json.dumps(
            {
                "show_floating": settings.show_floating,
                "always_on_top": settings.always_on_top,
                "floating_x": settings.floating_x,
                "floating_y": settings.floating_y,
            },
            separators=(",", ":"),
        ),
        encoding="utf-8",
    )
    os.replace(temp_path, target)


def connection_mode_label(mode: str) -> str:
    if mode == "wired":
        return "有线连接"
    if mode == "wireless":
        return "无线连接"
    return "未知连接"


def format_tray_tooltip(snapshot: BatterySnapshot) -> str:
    if not snapshot.connected:
        text = f"Scyrox V6\n{snapshot.error or '鼠标未连接'}"
        return text[:TRAY_TOOLTIP_MAX_LENGTH]

    mode_label = connection_mode_label(snapshot.mode)
    lines = [f"Scyrox V6 · {snapshot.level}%"]
    if snapshot.cached:
        lines.append(f"{mode_label} · 鼠标休眠，显示缓存电量")
    else:
        voltage = f"{snapshot.voltage_mv / 1000:.3f} V"
        lines.append(f"{mode_label} · {voltage}")
        lines.append(f"原始 {snapshot.raw_level}% · 估算 {snapshot.target_level}%")
        if snapshot.charging:
            lines.append("正在充电")
    text = "\n".join(lines)
    return text[:TRAY_TOOLTIP_MAX_LENGTH]


def format_menu_summary(snapshot: BatterySnapshot) -> list[str]:
    if not snapshot.connected:
        return [f"Scyrox V6 · {snapshot.error or '未连接'}"]

    mode_label = connection_mode_label(snapshot.mode)
    header = f"Scyrox V6 · {snapshot.level}% ({mode_label})"
    if snapshot.cached:
        return [header, "鼠标休眠，显示缓存电量"]

    detail = (
        f"电压 {snapshot.voltage_mv / 1000:.3f} V · "
        f"原始 {snapshot.raw_level}% · 估算 {snapshot.target_level}%"
    )
    lines = [header, detail]
    if snapshot.charging:
        lines.append("状态：正在充电")
    return lines


def capsule_palette(
    snapshot: BatterySnapshot,
    *,
    light_theme: bool,
) -> dict[str, int]:
    """Return 0xAARRGGBB ARGB colors matching BatteryCapsule.qml semantics."""
    if light_theme:
        fg = 0xFF1F2328
        fg_disabled = 0xFF8C959F
        bg = 0xFFF6F8FA
        pill_bg = 0xEBF3F4F6
        pill_border = 0x331F2328
        positive = 0xFF16A34A
        negative = 0xFFDC2626
    else:
        fg = 0xFFF3F4F6
        fg_disabled = 0xFF7D8590
        bg = 0xFF181A1F
        pill_bg = 0xE620232A
        pill_border = 0x33FFFFFF
        positive = 0xFF22C55E
        negative = 0xFFEF4444

    outline = fg if snapshot.connected else fg_disabled
    if snapshot.charging:
        fill = positive
    elif snapshot.connected and snapshot.level <= 15:
        fill = negative
    else:
        fill = fg

    return {
        "outline": outline,
        "fill": fill,
        "text_unfilled": outline,
        "text_filled": bg,
        "bolt": positive,
        "pill_bg": pill_bg,
        "pill_border": pill_border,
    }


def tray_capsule_palette(
    snapshot: BatterySnapshot,
    *,
    light_theme: bool,
) -> dict[str, int]:
    """Return high-contrast 0xAARRGGBB colors for the compact Windows tray icon.

    Uses an opaque dark interior with deep saturated progress fills and unified
    pure-white digits so numbers never blend into the taskbar background.
    """
    if light_theme:
        normal_outline = 0xFF24292F
        disabled_outline = 0xFF6E7781
        charging_outline = 0xFF15803D
        low_outline = 0xFFDC2626
    else:
        normal_outline = 0xFFE5E7EB
        disabled_outline = 0xFF8B949E
        charging_outline = 0xFF22C55E
        low_outline = 0xFFEF4444

    if not snapshot.connected:
        outline = disabled_outline
        fill = 0xFF14161A
        text = 0xFFC9D1D9
    elif snapshot.charging:
        outline = charging_outline
        fill = 0xFF15803D
        text = 0xFFFFFFFF
    elif snapshot.level <= 15:
        outline = low_outline
        fill = 0xFFB91C1C
        text = 0xFFFFFFFF
    else:
        outline = normal_outline
        fill = 0xFF1D4ED8
        text = 0xFFFFFFFF

    return {
        "interior": 0xFF14161A,
        "outline": outline,
        "fill": fill,
        "text": text,
    }
