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


CAPSULE_MODE_HIDDEN = "hidden"
CAPSULE_MODE_FLOATING = "floating"
CAPSULE_MODE_TASKBAR = "taskbar"
VALID_CAPSULE_MODES = (
    CAPSULE_MODE_HIDDEN,
    CAPSULE_MODE_FLOATING,
    CAPSULE_MODE_TASKBAR,
)


DEFAULT_TASKBAR_OFFSET_X = -8
TASKBAR_LEFT_MARGIN = 12
TASKBAR_SNAP_DISTANCE = 24


@dataclass
class WindowSettings:
    capsule_mode: str = CAPSULE_MODE_HIDDEN
    always_on_top: bool = True
    floating_x: int | None = None
    floating_y: int | None = None
    taskbar_offset_x: int = DEFAULT_TASKBAR_OFFSET_X
    lock_taskbar_position: bool = True

    @property
    def show_floating(self) -> bool:
        return self.capsule_mode == CAPSULE_MODE_FLOATING

    @show_floating.setter
    def show_floating(self, value: bool) -> None:
        if value:
            self.capsule_mode = CAPSULE_MODE_FLOATING
        elif self.capsule_mode == CAPSULE_MODE_FLOATING:
            self.capsule_mode = CAPSULE_MODE_HIDDEN

    @property
    def dock_to_taskbar(self) -> bool:
        return self.capsule_mode == CAPSULE_MODE_TASKBAR

    @dock_to_taskbar.setter
    def dock_to_taskbar(self, value: bool) -> None:
        if value:
            self.capsule_mode = CAPSULE_MODE_TASKBAR
        elif self.capsule_mode == CAPSULE_MODE_TASKBAR:
            self.capsule_mode = CAPSULE_MODE_HIDDEN


def taskbar_horizontal_bounds(
    taskbar_rect: tuple[int, int, int, int],
    notify_rect: tuple[int, int, int, int] | None,
    widget_width: int,
) -> tuple[int, int]:
    """Return safe (min_x, max_x) on the taskbar without overlapping TrayNotifyWnd."""
    tb_left, _, tb_right, _ = taskbar_rect
    min_x = tb_left + 8
    if notify_rect is not None and notify_rect[0] - widget_width - 4 >= min_x:
        max_x = notify_rect[0] - widget_width - 4
    else:
        max_x = max(min_x, tb_right - widget_width - 4)
    return min_x, max_x


def snap_taskbar_x(
    candidate_x: int,
    taskbar_rect: tuple[int, int, int, int],
    notify_rect: tuple[int, int, int, int] | None,
    widget_width: int,
    *,
    snap_distance: int = TASKBAR_SNAP_DISTANCE,
) -> int:
    """Clamp and magnetically snap X to natural taskbar dock slots."""
    tb_left, _, tb_right, _ = taskbar_rect
    min_x, max_x = taskbar_horizontal_bounds(taskbar_rect, notify_rect, widget_width)
    clamped = max(min_x, min(candidate_x, max_x))

    right_anchor = (
        notify_rect[0] - widget_width + DEFAULT_TASKBAR_OFFSET_X
        if notify_rect is not None and notify_rect[0] > tb_left
        else tb_right - widget_width + DEFAULT_TASKBAR_OFFSET_X
    )
    right_anchor = max(min_x, min(right_anchor, max_x))
    left_anchor = max(min_x, min(tb_left + TASKBAR_LEFT_MARGIN, max_x))

    for anchor in (right_anchor, left_anchor):
        if abs(clamped - anchor) <= snap_distance:
            return anchor
    return clamped


def compute_taskbar_dock_position(
    taskbar_rect: tuple[int, int, int, int],
    notify_rect: tuple[int, int, int, int] | None,
    widget_width: int,
    widget_height: int,
    offset_x: int = DEFAULT_TASKBAR_OFFSET_X,
) -> tuple[int, int]:
    """Compute screen (x, y) to dock a horizontal widget onto the Windows taskbar."""
    tb_left, tb_top, tb_right, tb_bottom = taskbar_rect
    tb_height = max(1, tb_bottom - tb_top)
    y = tb_top + (tb_height - widget_height) // 2

    if notify_rect is not None and notify_rect[0] > tb_left:
        anchor_x = notify_rect[0] - widget_width + offset_x
    else:
        anchor_x = tb_right - widget_width + offset_x

    min_x, max_x = taskbar_horizontal_bounds(taskbar_rect, notify_rect, widget_width)
    x = max(min_x, min(anchor_x, max_x))
    return x, y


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
        taskbar_offset_x = data.get("taskbar_offset_x", -8)
        raw_mode = data.get("capsule_mode")
        if isinstance(raw_mode, str) and raw_mode in VALID_CAPSULE_MODES:
            capsule_mode = raw_mode
        elif bool(data.get("show_floating", False)):
            capsule_mode = CAPSULE_MODE_FLOATING
        else:
            capsule_mode = CAPSULE_MODE_HIDDEN
        return WindowSettings(
            capsule_mode=capsule_mode,
            always_on_top=bool(data.get("always_on_top", True)),
            floating_x=int(floating_x) if isinstance(floating_x, (int, float)) else None,
            floating_y=int(floating_y) if isinstance(floating_y, (int, float)) else None,
            taskbar_offset_x=(
                int(taskbar_offset_x)
                if isinstance(taskbar_offset_x, (int, float))
                else DEFAULT_TASKBAR_OFFSET_X
            ),
            lock_taskbar_position=bool(data.get("lock_taskbar_position", True)),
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
                "capsule_mode": settings.capsule_mode,
                "show_floating": settings.show_floating,
                "always_on_top": settings.always_on_top,
                "floating_x": settings.floating_x,
                "floating_y": settings.floating_y,
                "taskbar_offset_x": settings.taskbar_offset_x,
                "lock_taskbar_position": settings.lock_taskbar_position,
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
    """Return unified high-contrast 0xAARRGGBB colors for tray & floating capsules.

    Uses an opaque dark battery interior with deep saturated progress fills and
    unified pure-white digits so numbers remain sharp on every background.
    """
    if light_theme:
        normal_outline = 0xFF24292F
        disabled_outline = 0xFF6E7781
        charging_outline = 0xFF15803D
        low_outline = 0xFFDC2626
        pill_bg = 0xEBF3F4F6
        pill_border = 0x331F2328
    else:
        normal_outline = 0xFFE5E7EB
        disabled_outline = 0xFF8B949E
        charging_outline = 0xFF22C55E
        low_outline = 0xFFEF4444
        pill_bg = 0xE61C1F26
        pill_border = 0x33FFFFFF

    if not snapshot.connected:
        outline = disabled_outline
        fill = 0xFF101216
        text = 0xFFC9D1D9
    elif snapshot.charging:
        outline = charging_outline
        fill = 0xFF166534
        text = 0xFFFFFFFF
    elif snapshot.level <= 15:
        outline = low_outline
        fill = 0xFF991B1B
        text = 0xFFFFFFFF
    else:
        outline = normal_outline
        fill = 0xFF3B4454
        text = 0xFFFFFFFF

    return {
        "interior": 0xFF101216,
        "outline": outline,
        "fill": fill,
        "text": text,
        "text_unfilled": text,
        "text_filled": text,
        "bolt": charging_outline,
        "pill_bg": pill_bg,
        "pill_border": pill_border,
    }


def tray_capsule_palette(
    snapshot: BatterySnapshot,
    *,
    light_theme: bool,
) -> dict[str, int]:
    """Return the shared high-contrast palette used by the Windows tray icon."""
    return capsule_palette(snapshot, light_theme=light_theme)
