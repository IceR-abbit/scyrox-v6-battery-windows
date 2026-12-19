"""Native Windows system tray and floating battery capsule for Scyrox V6.

Requires only Python 3.10+ standard library on Windows (no third-party packages).
"""

from __future__ import annotations

import argparse
import ctypes
import sys
import threading
from ctypes import wintypes
from pathlib import Path

WINDOWS_DIR = Path(__file__).resolve().parent
SCRIPTS_DIR = WINDOWS_DIR.parent / "contents" / "scripts"
if str(WINDOWS_DIR) not in sys.path:
    sys.path.insert(0, str(WINDOWS_DIR))
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import scyrox_battery  # noqa: E402
from battery_ui import (  # noqa: E402
    CAPSULE_MODE_FLOATING,
    CAPSULE_MODE_HIDDEN,
    CAPSULE_MODE_TASKBAR,
    DEFAULT_TASKBAR_OFFSET_X,
    BatterySnapshot,
    WindowSettings,
    compute_taskbar_dock_position,
    format_menu_summary,
    format_tray_tooltip,
    load_window_settings,
    save_window_settings,
    snap_taskbar_x,
)
from capsule_renderer import GdiplusRenderer  # noqa: E402
from win_autostart import is_autostart_enabled, set_autostart_enabled  # noqa: E402


# Win32 window messages & constants
WM_NULL = 0x0000
WM_DESTROY = 0x0002
WM_CLOSE = 0x0010
WM_ENDSESSION = 0x0016
WM_SETTINGCHANGE = 0x001A
WM_COMMAND = 0x0111
WM_TIMER = 0x0113
WM_MOUSEMOVE = 0x0200
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
WM_LBUTTONDBLCLK = 0x0203
WM_RBUTTONUP = 0x0205
WM_CAPTURECHANGED = 0x0215
WM_POWERBROADCAST = 0x0218
WM_DEVICECHANGE = 0x0219
WM_MOUSELEAVE = 0x02A3
WM_CONTEXTMENU = 0x007B
WM_DPICHANGED = 0x02E0
WM_APP = 0x8000
WM_APP_TRAY = WM_APP + 1
WM_APP_BATTERY_UPDATED = WM_APP + 2

TME_LEAVE = 0x00000002
MK_SHIFT = 0x0004
MONITOR_DEFAULTTONEAREST = 2
QUNS_BUSY = 2
QUNS_RUNNING_D3D_FULL_SCREEN = 3
QUNS_PRESENTATION_MODE = 4

PBT_APMRESUMESUSPEND = 0x0007
PBT_APMRESUMEAUTOMATIC = 0x0012
DBT_DEVNODES_CHANGED = 0x0007

NIM_ADD = 0x00000000
NIM_MODIFY = 0x00000001
NIM_DELETE = 0x00000002
NIF_MESSAGE = 0x00000001
NIF_ICON = 0x00000002
NIF_TIP = 0x00000004

WS_POPUP = 0x80000000
WS_CHILD = 0x40000000
WS_CLIPSIBLINGS = 0x04000000
WS_EX_TOPMOST = 0x00000008
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_LAYERED = 0x00080000
WS_EX_NOACTIVATE = 0x08000000

GWL_STYLE = -16
GWL_EXSTYLE = -20

SW_HIDE = 0
SW_SHOWNOACTIVATE = 4

SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
HWND_TOP = 0
HWND_TOPMOST = -1
HWND_NOTOPMOST = -2

ULW_ALPHA = 0x00000002
AC_SRC_OVER = 0x00
AC_SRC_ALPHA = 0x01

MF_STRING = 0x00000000
MF_GRAYED = 0x00000001
MF_CHECKED = 0x00000008
MF_SEPARATOR = 0x00000800
TPM_RIGHTBUTTON = 0x0002
TPM_BOTTOMALIGN = 0x0020
TPM_RETURNCMD = 0x0100

SM_CXSMICON = 49
SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79
SPI_GETWORKAREA = 48
IDC_ARROW = 32512
ERROR_ALREADY_EXISTS = 183

# Tooltip control constants
TTS_ALWAYSTIP = 0x01
TTS_NOPREFIX = 0x02
TTF_IDISHWND = 0x0001
TTF_SUBCLASS = 0x0010
TTM_ADDTOOLW = 0x0400 + 50
TTM_UPDATETIPTEXTW = 0x0400 + 57
TTM_SETMAXTIPWIDTH = 0x0400 + 24

# Timers & menu command IDs
TIMER_ID_POLL = 1
TIMER_ID_DEBOUNCE = 2
TIMER_ID_TASKBAR_SYNC = 3

CMD_REFRESH = 1001
CMD_TOGGLE_TASKBAR = 1005
CMD_TOGGLE_TASKBAR_LOCK = 1006
CMD_RESET_TASKBAR_POS = 1007
CMD_TOGGLE_FLOATING = 1002
CMD_TOGGLE_TOPMOST = 1003
CMD_TOGGLE_AUTOSTART = 1004
CMD_EXIT = 1099

SINGLE_INSTANCE_MUTEX = "Local\\ScyroxV6BatteryTrayMutex"

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(
    LRESULT,
    wintypes.HWND,
    wintypes.UINT,
    wintypes.WPARAM,
    wintypes.LPARAM,
)


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class _WNDCLASSEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.UINT),
        ("style", wintypes.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wintypes.HINSTANCE),
        ("hIcon", wintypes.HICON),
        ("hCursor", wintypes.HICON),
        ("hbrBackground", wintypes.HBRUSH),
        ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR),
        ("hIconSm", wintypes.HICON),
    ]


class _NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("hWnd", wintypes.HWND),
        ("uID", wintypes.UINT),
        ("uFlags", wintypes.UINT),
        ("uCallbackMessage", wintypes.UINT),
        ("hIcon", wintypes.HICON),
        ("szTip", wintypes.WCHAR * 128),
        ("dwState", wintypes.DWORD),
        ("dwStateMask", wintypes.DWORD),
        ("szInfo", wintypes.WCHAR * 256),
        ("uTimeoutOrVersion", wintypes.UINT),
        ("szInfoTitle", wintypes.WCHAR * 64),
        ("dwInfoFlags", wintypes.DWORD),
        ("guidItem", _GUID),
        ("hBalloonIcon", wintypes.HICON),
    ]


class _POINT(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


class _SIZE(ctypes.Structure):
    _fields_ = [("cx", wintypes.LONG), ("cy", wintypes.LONG)]


class _RECT(ctypes.Structure):
    _fields_ = [
        ("left", wintypes.LONG),
        ("top", wintypes.LONG),
        ("right", wintypes.LONG),
        ("bottom", wintypes.LONG),
    ]


class _MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("message", wintypes.UINT),
        ("wParam", wintypes.WPARAM),
        ("lParam", wintypes.LPARAM),
        ("time", wintypes.DWORD),
        ("pt", _POINT),
        ("lPrivate", wintypes.DWORD),
    ]


class _BLENDFUNCTION(ctypes.Structure):
    _fields_ = [
        ("BlendOp", ctypes.c_ubyte),
        ("BlendFlags", ctypes.c_ubyte),
        ("SourceConstantAlpha", ctypes.c_ubyte),
        ("AlphaFormat", ctypes.c_ubyte),
    ]


class _TOOLINFOW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.UINT),
        ("uFlags", wintypes.UINT),
        ("hwnd", wintypes.HWND),
        ("uId", ctypes.c_size_t),
        ("rect", _RECT),
        ("hinst", wintypes.HINSTANCE),
        ("lpszText", wintypes.LPCWSTR),
        ("lParam", ctypes.c_ssize_t),
        ("lpReserved", ctypes.c_void_p),
    ]


class _TRACKMOUSEEVENT(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("hwndTrack", wintypes.HWND),
        ("dwHoverTime", wintypes.DWORD),
    ]


class _MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", _RECT),
        ("rcWork", _RECT),
        ("dwFlags", wintypes.DWORD),
    ]


def _enable_dpi_awareness() -> None:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    try:
        user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        user32.SetProcessDpiAwarenessContext.restype = wintypes.BOOL
        if user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            return
    except AttributeError:
        pass
    try:
        shcore = ctypes.WinDLL("shcore", use_last_error=True)
        shcore.SetProcessDpiAwareness.argtypes = [ctypes.c_int]
        shcore.SetProcessDpiAwareness.restype = ctypes.c_long
        shcore.SetProcessDpiAwareness(2)
        return
    except (AttributeError, OSError):
        pass
    try:
        user32.SetProcessDPIAware()
    except AttributeError:
        pass


def _read_windows_light_theme(value_name: str) -> bool:
    import winreg

    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
            0,
            winreg.KEY_READ,
        ) as key:
            value, _ = winreg.QueryValueEx(key, value_name)
            return int(value) == 1
    except OSError:
        return False


def _query_battery_snapshot() -> BatterySnapshot:
    try:
        return BatterySnapshot.from_result(scyrox_battery.query_battery())
    except scyrox_battery.DeviceNotFoundError:
        return BatterySnapshot(connected=False, error="鼠标未连接")
    except PermissionError:
        return BatterySnapshot(connected=False, error="无权限访问鼠标 HID 接口")
    except (OSError, scyrox_battery.ProtocolError, TimeoutError) as error:
        return BatterySnapshot(connected=False, error=str(error))


class ScyroxTrayApp:
    """Native Win32 tray icon + optional layered GDI+ floating battery capsule."""

    def __init__(
        self,
        *,
        poll_interval_seconds: float = 10.0,
        capsule_mode_override: str | None = None,
    ) -> None:
        self._poll_interval_ms = max(2000, int(poll_interval_seconds * 1000))
        self._settings: WindowSettings = load_window_settings()
        if capsule_mode_override is not None:
            self._settings.capsule_mode = capsule_mode_override

        self._user32 = ctypes.WinDLL("user32", use_last_error=True)
        self._gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
        self._shell32 = ctypes.WinDLL("shell32", use_last_error=True)
        self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._configure_win32()

        self._hinstance = self._kernel32.GetModuleHandleW(None)
        self._renderer = GdiplusRenderer()
        self._snapshot = BatterySnapshot()
        self._snapshot_lock = threading.Lock()
        self._query_in_flight = False

        self._tray_hwnd: int = 0
        self._floating_hwnd: int = 0
        self._tooltip_hwnd: int = 0
        self._current_hicon: int = 0
        self._tray_added: bool = False
        self._taskbar_created_msg: int = self._user32.RegisterWindowMessageW(
            "TaskbarCreated"
        )

        # Floating / taskbar capsule interaction state
        self._dragging = False
        self._drag_moved = False
        self._drag_start_cursor = (0, 0)
        self._drag_start_window = (0, 0)
        self._floating_size = (0, 0)
        self._floating_hovered = False
        self._menu_open = False
        self._taskbar_sync_active = False
        self._taskbar_parent_hwnd: int = 0
        self._last_taskbar_pos: tuple[int, int] | None = None
        self._last_taskbar_height: int = 0

        # Keep WNDPROC references alive for the process lifetime
        self._tray_wndproc = WNDPROC(self._handle_tray_message)
        self._floating_wndproc = WNDPROC(self._handle_floating_message)

    def _configure_win32(self) -> None:
        u = self._user32
        g = self._gdi32
        s = self._shell32
        k = self._kernel32

        k.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
        k.GetModuleHandleW.restype = wintypes.HINSTANCE

        k.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
        k.CreateMutexW.restype = wintypes.HANDLE

        k.CloseHandle.argtypes = [wintypes.HANDLE]
        k.CloseHandle.restype = wintypes.BOOL

        u.RegisterClassExW.argtypes = [ctypes.POINTER(_WNDCLASSEXW)]
        u.RegisterClassExW.restype = wintypes.ATOM

        u.CreateWindowExW.argtypes = [
            wintypes.DWORD,
            wintypes.LPCWSTR,
            wintypes.LPCWSTR,
            wintypes.DWORD,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            wintypes.HWND,
            wintypes.HMENU,
            wintypes.HINSTANCE,
            ctypes.c_void_p,
        ]
        u.CreateWindowExW.restype = wintypes.HWND

        u.DefWindowProcW.argtypes = [
            wintypes.HWND,
            wintypes.UINT,
            wintypes.WPARAM,
            wintypes.LPARAM,
        ]
        u.DefWindowProcW.restype = LRESULT

        u.DestroyWindow.argtypes = [wintypes.HWND]
        u.DestroyWindow.restype = wintypes.BOOL

        u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        u.ShowWindow.restype = wintypes.BOOL

        u.SetWindowPos.argtypes = [
            wintypes.HWND,
            wintypes.HWND,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            wintypes.UINT,
        ]
        u.SetWindowPos.restype = wintypes.BOOL

        u.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(_RECT)]
        u.GetWindowRect.restype = wintypes.BOOL

        u.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
        u.FindWindowW.restype = wintypes.HWND

        u.FindWindowExW.argtypes = [
            wintypes.HWND,
            wintypes.HWND,
            wintypes.LPCWSTR,
            wintypes.LPCWSTR,
        ]
        u.FindWindowExW.restype = wintypes.HWND

        u.IsWindowVisible.argtypes = [wintypes.HWND]
        u.IsWindowVisible.restype = wintypes.BOOL

        u.IsWindow.argtypes = [wintypes.HWND]
        u.IsWindow.restype = wintypes.BOOL

        u.SetParent.argtypes = [wintypes.HWND, wintypes.HWND]
        u.SetParent.restype = wintypes.HWND

        u.GetParent.argtypes = [wintypes.HWND]
        u.GetParent.restype = wintypes.HWND

        self._set_window_long_ptr = getattr(u, "SetWindowLongPtrW", u.SetWindowLongW)
        self._set_window_long_ptr.argtypes = [
            wintypes.HWND,
            ctypes.c_int,
            ctypes.c_ssize_t,
        ]
        self._set_window_long_ptr.restype = ctypes.c_ssize_t

        self._get_window_long_ptr = getattr(u, "GetWindowLongPtrW", u.GetWindowLongW)
        self._get_window_long_ptr.argtypes = [wintypes.HWND, ctypes.c_int]
        self._get_window_long_ptr.restype = ctypes.c_ssize_t

        u.TrackMouseEvent.argtypes = [ctypes.POINTER(_TRACKMOUSEEVENT)]
        u.TrackMouseEvent.restype = wintypes.BOOL

        u.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
        u.MonitorFromWindow.restype = wintypes.HMONITOR

        u.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(_MONITORINFO)]
        u.GetMonitorInfoW.restype = wintypes.BOOL

        u.GetCursorPos.argtypes = [ctypes.POINTER(_POINT)]
        u.GetCursorPos.restype = wintypes.BOOL

        u.SetCapture.argtypes = [wintypes.HWND]
        u.SetCapture.restype = wintypes.HWND

        u.ReleaseCapture.argtypes = []
        u.ReleaseCapture.restype = wintypes.BOOL

        u.LoadCursorW.argtypes = [wintypes.HINSTANCE, ctypes.c_void_p]
        u.LoadCursorW.restype = wintypes.HICON

        u.SetTimer.argtypes = [
            wintypes.HWND,
            ctypes.c_size_t,
            wintypes.UINT,
            ctypes.c_void_p,
        ]
        u.SetTimer.restype = ctypes.c_size_t

        u.KillTimer.argtypes = [wintypes.HWND, ctypes.c_size_t]
        u.KillTimer.restype = wintypes.BOOL

        u.GetMessageW.argtypes = [
            ctypes.POINTER(_MSG),
            wintypes.HWND,
            wintypes.UINT,
            wintypes.UINT,
        ]
        u.GetMessageW.restype = wintypes.BOOL

        u.TranslateMessage.argtypes = [ctypes.POINTER(_MSG)]
        u.TranslateMessage.restype = wintypes.BOOL

        u.DispatchMessageW.argtypes = [ctypes.POINTER(_MSG)]
        u.DispatchMessageW.restype = LRESULT

        u.PostMessageW.argtypes = [
            wintypes.HWND,
            wintypes.UINT,
            wintypes.WPARAM,
            wintypes.LPARAM,
        ]
        u.PostMessageW.restype = wintypes.BOOL

        u.SendMessageW.argtypes = [
            wintypes.HWND,
            wintypes.UINT,
            wintypes.WPARAM,
            wintypes.LPARAM,
        ]
        u.SendMessageW.restype = LRESULT

        u.PostQuitMessage.argtypes = [ctypes.c_int]
        u.PostQuitMessage.restype = None

        u.RegisterWindowMessageW.argtypes = [wintypes.LPCWSTR]
        u.RegisterWindowMessageW.restype = wintypes.UINT

        u.GetSystemMetrics.argtypes = [ctypes.c_int]
        u.GetSystemMetrics.restype = ctypes.c_int

        u.SystemParametersInfoW.argtypes = [
            wintypes.UINT,
            wintypes.UINT,
            ctypes.c_void_p,
            wintypes.UINT,
        ]
        u.SystemParametersInfoW.restype = wintypes.BOOL

        u.CreatePopupMenu.argtypes = []
        u.CreatePopupMenu.restype = wintypes.HMENU

        u.AppendMenuW.argtypes = [
            wintypes.HMENU,
            wintypes.UINT,
            ctypes.c_size_t,
            wintypes.LPCWSTR,
        ]
        u.AppendMenuW.restype = wintypes.BOOL

        u.TrackPopupMenu.argtypes = [
            wintypes.HMENU,
            wintypes.UINT,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            wintypes.HWND,
            ctypes.c_void_p,
        ]
        u.TrackPopupMenu.restype = wintypes.BOOL

        u.DestroyMenu.argtypes = [wintypes.HMENU]
        u.DestroyMenu.restype = wintypes.BOOL

        u.SetForegroundWindow.argtypes = [wintypes.HWND]
        u.SetForegroundWindow.restype = wintypes.BOOL

        u.GetDC.argtypes = [wintypes.HWND]
        u.GetDC.restype = wintypes.HDC

        u.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
        u.ReleaseDC.restype = ctypes.c_int

        u.UpdateLayeredWindow.argtypes = [
            wintypes.HWND,
            wintypes.HDC,
            ctypes.POINTER(_POINT),
            ctypes.POINTER(_SIZE),
            wintypes.HDC,
            ctypes.POINTER(_POINT),
            wintypes.COLORREF,
            ctypes.POINTER(_BLENDFUNCTION),
            wintypes.DWORD,
        ]
        u.UpdateLayeredWindow.restype = wintypes.BOOL

        try:
            u.GetDpiForWindow.argtypes = [wintypes.HWND]
            u.GetDpiForWindow.restype = wintypes.UINT
        except AttributeError:
            pass

        g.CreateCompatibleDC.argtypes = [wintypes.HDC]
        g.CreateCompatibleDC.restype = wintypes.HDC

        g.DeleteDC.argtypes = [wintypes.HDC]
        g.DeleteDC.restype = wintypes.BOOL

        g.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
        g.SelectObject.restype = wintypes.HGDIOBJ

        s.Shell_NotifyIconW.argtypes = [
            wintypes.DWORD,
            ctypes.POINTER(_NOTIFYICONDATAW),
        ]
        s.Shell_NotifyIconW.restype = wintypes.BOOL

        try:
            s.SHQueryUserNotificationState.argtypes = [ctypes.POINTER(ctypes.c_int)]
            s.SHQueryUserNotificationState.restype = ctypes.c_long
        except AttributeError:
            pass

    def _window_scale(self, hwnd: int) -> float:
        try:
            dpi = int(self._user32.GetDpiForWindow(hwnd))
            if dpi > 0:
                return dpi / 96.0
        except AttributeError:
            pass
        return 1.0

    def _tray_icon_size(self) -> int:
        small_icon = int(self._user32.GetSystemMetrics(SM_CXSMICON))
        return max(16, min(64, small_icon if small_icon > 0 else 32))

    def _create_windows(self) -> None:
        tray_class = _WNDCLASSEXW()
        tray_class.cbSize = ctypes.sizeof(_WNDCLASSEXW)
        tray_class.lpfnWndProc = self._tray_wndproc
        tray_class.hInstance = self._hinstance
        tray_class.lpszClassName = "ScyroxV6BatteryTrayWindow"
        self._user32.RegisterClassExW(ctypes.byref(tray_class))

        self._tray_hwnd = int(
            self._user32.CreateWindowExW(
                0,
                tray_class.lpszClassName,
                "Scyrox V6 Battery",
                0,
                0,
                0,
                0,
                0,
                None,
                None,
                self._hinstance,
                None,
            )
        )
        if not self._tray_hwnd:
            raise ctypes.WinError(ctypes.get_last_error())

        floating_class = _WNDCLASSEXW()
        floating_class.cbSize = ctypes.sizeof(_WNDCLASSEXW)
        floating_class.lpfnWndProc = self._floating_wndproc
        floating_class.hInstance = self._hinstance
        floating_class.hCursor = self._user32.LoadCursorW(None, ctypes.c_void_p(IDC_ARROW))
        floating_class.lpszClassName = "ScyroxV6BatteryFloatingCapsule"
        self._user32.RegisterClassExW(ctypes.byref(floating_class))

        ex_style = WS_EX_LAYERED | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
        if self._settings.always_on_top:
            ex_style |= WS_EX_TOPMOST

        self._floating_hwnd = int(
            self._user32.CreateWindowExW(
                ex_style,
                floating_class.lpszClassName,
                "Scyrox V6 电量",
                WS_POPUP,
                0,
                0,
                120,
                40,
                None,
                None,
                self._hinstance,
                None,
            )
        )
        if not self._floating_hwnd:
            raise ctypes.WinError(ctypes.get_last_error())

        self._create_floating_tooltip()

    def _create_floating_tooltip(self) -> None:
        self._tooltip_hwnd = int(
            self._user32.CreateWindowExW(
                WS_EX_TOPMOST,
                "tooltips_class32",
                None,
                WS_POPUP | TTS_ALWAYSTIP | TTS_NOPREFIX,
                0,
                0,
                0,
                0,
                self._floating_hwnd,
                None,
                self._hinstance,
                None,
            )
        )
        if not self._tooltip_hwnd:
            return
        self._user32.SendMessageW(self._tooltip_hwnd, TTM_SETMAXTIPWIDTH, 0, 320)
        tool_info = _TOOLINFOW()
        tool_info.cbSize = ctypes.sizeof(_TOOLINFOW)
        tool_info.uFlags = TTF_IDISHWND | TTF_SUBCLASS
        tool_info.hwnd = self._floating_hwnd
        tool_info.uId = self._floating_hwnd
        tool_info.lpszText = format_tray_tooltip(self._snapshot)
        self._user32.SendMessageW(
            self._tooltip_hwnd,
            TTM_ADDTOOLW,
            0,
            ctypes.addressof(tool_info),
        )

    def _update_floating_tooltip(self, text: str) -> None:
        if not self._tooltip_hwnd:
            return
        tool_info = _TOOLINFOW()
        tool_info.cbSize = ctypes.sizeof(_TOOLINFOW)
        tool_info.uFlags = TTF_IDISHWND | TTF_SUBCLASS
        tool_info.hwnd = self._floating_hwnd
        tool_info.uId = self._floating_hwnd
        tool_info.lpszText = text
        self._user32.SendMessageW(
            self._tooltip_hwnd,
            TTM_UPDATETIPTEXTW,
            0,
            ctypes.addressof(tool_info),
        )

    def _update_tray_icon(self, *, force_add: bool = False) -> None:
        with self._snapshot_lock:
            snapshot = self._snapshot

        light_taskbar = _read_windows_light_theme("SystemUsesLightTheme")
        new_hicon = self._renderer.render_tray_icon(
            snapshot,
            size=self._tray_icon_size(),
            light_theme=light_taskbar,
        )

        nid = _NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(_NOTIFYICONDATAW)
        nid.hWnd = self._tray_hwnd
        nid.uID = 1
        nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
        nid.uCallbackMessage = WM_APP_TRAY
        nid.hIcon = new_hicon
        nid.szTip = format_tray_tooltip(snapshot)

        action = NIM_ADD if (force_add or not self._tray_added) else NIM_MODIFY
        ok = self._shell32.Shell_NotifyIconW(action, ctypes.byref(nid))
        if not ok and action == NIM_MODIFY:
            ok = self._shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid))
        if ok:
            self._tray_added = True

        old_hicon = self._current_hicon
        self._current_hicon = new_hicon
        if old_hicon:
            self._renderer.destroy_icon(old_hicon)

    def _remove_tray_icon(self) -> None:
        if self._tray_added and self._tray_hwnd:
            nid = _NOTIFYICONDATAW()
            nid.cbSize = ctypes.sizeof(_NOTIFYICONDATAW)
            nid.hWnd = self._tray_hwnd
            nid.uID = 1
            self._shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(nid))
            self._tray_added = False
        if self._current_hicon:
            self._renderer.destroy_icon(self._current_hicon)
            self._current_hicon = 0

    def _clamp_floating_position(
        self,
        x: int | None,
        y: int | None,
        width: int,
        height: int,
    ) -> tuple[int, int]:
        if x is None or y is None:
            work_area = _RECT()
            if self._user32.SystemParametersInfoW(
                SPI_GETWORKAREA, 0, ctypes.byref(work_area), 0
            ):
                return (
                    int(work_area.right) - width - 18,
                    int(work_area.bottom) - height - 18,
                )
            return 100, 100

        vx = int(self._user32.GetSystemMetrics(SM_XVIRTUALSCREEN))
        vy = int(self._user32.GetSystemMetrics(SM_YVIRTUALSCREEN))
        vw = int(self._user32.GetSystemMetrics(SM_CXVIRTUALSCREEN))
        vh = int(self._user32.GetSystemMetrics(SM_CYVIRTUALSCREEN))
        if vw <= 0 or vh <= 0:
            return x, y
        clamped_x = max(vx, min(x, vx + vw - width))
        clamped_y = max(vy, min(y, vy + vh - height))
        return clamped_x, clamped_y

    def _is_fullscreen_active(self) -> bool:
        try:
            state = ctypes.c_int(0)
            if self._shell32.SHQueryUserNotificationState(ctypes.byref(state)) == 0:
                return state.value == QUNS_RUNNING_D3D_FULL_SCREEN
        except AttributeError:
            pass
        return False

    def _attach_to_taskbar(self, tray_wnd: int) -> bool:
        """Parent the capsule window directly into Shell_TrayWnd so it stays visible
        through Win+D, Alt+Tab, and taskbar clicks."""
        if not self._floating_hwnd or not tray_wnd:
            return False
        if (
            self._taskbar_parent_hwnd == tray_wnd
            and self._user32.IsWindow(tray_wnd)
            and int(self._user32.GetParent(self._floating_hwnd) or 0) == tray_wnd
        ):
            return True

        style = int(self._get_window_long_ptr(self._floating_hwnd, GWL_STYLE))
        new_style = (style & ~WS_POPUP) | WS_CHILD | WS_CLIPSIBLINGS
        self._set_window_long_ptr(self._floating_hwnd, GWL_STYLE, new_style)

        ex_style = int(self._get_window_long_ptr(self._floating_hwnd, GWL_EXSTYLE))
        new_ex_style = (ex_style & ~WS_EX_TOPMOST) | WS_EX_LAYERED | WS_EX_NOACTIVATE
        self._set_window_long_ptr(self._floating_hwnd, GWL_EXSTYLE, new_ex_style)

        self._user32.SetParent(self._floating_hwnd, tray_wnd)
        attached = int(self._user32.GetParent(self._floating_hwnd) or 0) == tray_wnd
        if attached:
            self._taskbar_parent_hwnd = tray_wnd
            self._user32.SetWindowPos(
                self._floating_hwnd,
                ctypes.c_void_p(HWND_TOP),
                0,
                0,
                0,
                0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_FRAMECHANGED,
            )
            return True

        # Fallback: restore popup style if SetParent was rejected
        self._detach_from_taskbar()
        return False

    def _detach_from_taskbar(self) -> None:
        if not self._floating_hwnd:
            self._taskbar_parent_hwnd = 0
            return
        if self._taskbar_parent_hwnd or int(
            self._user32.GetParent(self._floating_hwnd) or 0
        ):
            self._user32.SetParent(self._floating_hwnd, None)
        self._taskbar_parent_hwnd = 0

        style = int(self._get_window_long_ptr(self._floating_hwnd, GWL_STYLE))
        new_style = (style & ~(WS_CHILD | WS_CLIPSIBLINGS)) | WS_POPUP
        self._set_window_long_ptr(self._floating_hwnd, GWL_STYLE, new_style)

        ex_style = int(self._get_window_long_ptr(self._floating_hwnd, GWL_EXSTYLE))
        new_ex_style = ex_style | WS_EX_LAYERED | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
        self._set_window_long_ptr(self._floating_hwnd, GWL_EXSTYLE, new_ex_style)
        self._user32.SetWindowPos(
            self._floating_hwnd,
            None,
            0,
            0,
            0,
            0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_FRAMECHANGED,
        )

    def _get_taskbar_geometry(
        self,
    ) -> tuple[int, tuple[int, int, int, int], tuple[int, int, int, int] | None] | None:
        if self._is_fullscreen_active():
            return None

        tray_wnd = int(self._user32.FindWindowW("Shell_TrayWnd", None) or 0)
        if not tray_wnd or not self._user32.IsWindowVisible(tray_wnd):
            return None

        tb_rect = _RECT()
        if not self._user32.GetWindowRect(tray_wnd, ctypes.byref(tb_rect)):
            return None
        tb_tuple = (
            int(tb_rect.left),
            int(tb_rect.top),
            int(tb_rect.right),
            int(tb_rect.bottom),
        )
        if tb_tuple[2] <= tb_tuple[0] or tb_tuple[3] <= tb_tuple[1]:
            return None

        # Detect auto-hidden taskbar tucked off the edge of its monitor
        monitor = self._user32.MonitorFromWindow(tray_wnd, MONITOR_DEFAULTTONEAREST)
        if monitor:
            mon_info = _MONITORINFO()
            mon_info.cbSize = ctypes.sizeof(_MONITORINFO)
            if self._user32.GetMonitorInfoW(monitor, ctypes.byref(mon_info)):
                m = mon_info.rcMonitor
                if (
                    tb_tuple[1] >= int(m.bottom) - 4
                    or tb_tuple[3] <= int(m.top) + 4
                    or tb_tuple[0] >= int(m.right) - 4
                    or tb_tuple[2] <= int(m.left) + 4
                ):
                    return None

        notify_tuple: tuple[int, int, int, int] | None = None
        notify_wnd = int(
            self._user32.FindWindowExW(tray_wnd, None, "TrayNotifyWnd", None) or 0
        )
        if notify_wnd:
            nr = _RECT()
            if self._user32.GetWindowRect(notify_wnd, ctypes.byref(nr)):
                if int(nr.right) > int(nr.left) and int(nr.bottom) > int(nr.top):
                    notify_tuple = (
                        int(nr.left),
                        int(nr.top),
                        int(nr.right),
                        int(nr.bottom),
                    )

        return tray_wnd, tb_tuple, notify_tuple

    def _sync_taskbar_timer(self) -> None:
        if not self._tray_hwnd:
            return
        should_run = self._settings.dock_to_taskbar
        if should_run and not self._taskbar_sync_active:
            self._user32.SetTimer(self._tray_hwnd, TIMER_ID_TASKBAR_SYNC, 500, None)
            self._taskbar_sync_active = True
        elif not should_run and self._taskbar_sync_active:
            self._user32.KillTimer(self._tray_hwnd, TIMER_ID_TASKBAR_SYNC)
            self._taskbar_sync_active = False

    def _sync_taskbar_dock_state(self) -> None:
        if (
            not self._floating_hwnd
            or not self._settings.dock_to_taskbar
            or self._dragging
            or self._menu_open
        ):
            return

        geometry = self._get_taskbar_geometry()
        if geometry is None:
            if self._user32.IsWindowVisible(self._floating_hwnd):
                self._user32.ShowWindow(self._floating_hwnd, SW_HIDE)
            return

        tray_wnd, tb_rect, notify_rect = geometry
        if self._taskbar_parent_hwnd != tray_wnd:
            self._update_floating_capsule()
            return

        tb_height = tb_rect[3] - tb_rect[1]
        width, height = self._floating_size
        if width <= 0 or height <= 0 or tb_height != self._last_taskbar_height:
            self._update_floating_capsule()
            return

        screen_x, screen_y = compute_taskbar_dock_position(
            tb_rect,
            notify_rect,
            width,
            height,
            self._settings.taskbar_offset_x,
        )
        attached = self._taskbar_parent_hwnd == tray_wnd
        pos_x = screen_x - tb_rect[0] if attached else screen_x
        pos_y = screen_y - tb_rect[1] if attached else screen_y
        z_target = ctypes.c_void_p(HWND_TOP if attached else HWND_TOPMOST)

        was_visible = bool(self._user32.IsWindowVisible(self._floating_hwnd))
        if not was_visible or self._last_taskbar_pos != (pos_x, pos_y):
            self._last_taskbar_pos = (pos_x, pos_y)
            self._user32.SetWindowPos(
                self._floating_hwnd,
                z_target,
                pos_x,
                pos_y,
                0,
                0,
                SWP_NOSIZE | SWP_NOACTIVATE,
            )
            if not was_visible:
                self._user32.ShowWindow(self._floating_hwnd, SW_SHOWNOACTIVATE)
        else:
            # Keep child capsule above DesktopWindowContentBridge inside Shell_TrayWnd.
            self._user32.SetWindowPos(
                self._floating_hwnd,
                z_target,
                0,
                0,
                0,
                0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
            )

    def _update_floating_capsule(self) -> None:
        if not self._floating_hwnd:
            return
        self._sync_taskbar_timer()

        mode = self._settings.capsule_mode
        if mode == CAPSULE_MODE_HIDDEN:
            self._floating_hovered = False
            self._detach_from_taskbar()
            self._user32.ShowWindow(self._floating_hwnd, SW_HIDE)
            return

        with self._snapshot_lock:
            snapshot = self._snapshot

        scale = self._window_scale(self._floating_hwnd)
        if mode == CAPSULE_MODE_TASKBAR:
            geometry = self._get_taskbar_geometry()
            if geometry is None:
                self._user32.ShowWindow(self._floating_hwnd, SW_HIDE)
                return
            tray_wnd, tb_rect, notify_rect = geometry
            attached = self._attach_to_taskbar(tray_wnd)
            tb_height = tb_rect[3] - tb_rect[1]
            self._last_taskbar_height = tb_height
            light_taskbar = _read_windows_light_theme("SystemUsesLightTheme")
            hbitmap, width, height = self._renderer.render_floating_capsule(
                snapshot,
                scale=scale,
                light_theme=light_taskbar,
                taskbar_style=True,
                hovered=self._floating_hovered,
                max_height=max(20, tb_height - 4),
            )
            self._floating_size = (width, height)
            screen_x, screen_y = compute_taskbar_dock_position(
                tb_rect,
                notify_rect,
                width,
                height,
                self._settings.taskbar_offset_x,
            )
            pos_x = screen_x - tb_rect[0] if attached else screen_x
            pos_y = screen_y - tb_rect[1] if attached else screen_y
            self._last_taskbar_pos = (pos_x, pos_y)
        else:
            self._detach_from_taskbar()
            light_apps = _read_windows_light_theme("AppsUseLightTheme")
            hbitmap, width, height = self._renderer.render_floating_capsule(
                snapshot,
                scale=scale,
                light_theme=light_apps,
                taskbar_style=False,
            )
            self._floating_size = (width, height)
            pos_x, pos_y = self._clamp_floating_position(
                self._settings.floating_x,
                self._settings.floating_y,
                width,
                height,
            )
            self._settings.floating_x = pos_x
            self._settings.floating_y = pos_y

        screen_dc = self._user32.GetDC(None)
        mem_dc = self._gdi32.CreateCompatibleDC(screen_dc)
        old_obj = self._gdi32.SelectObject(mem_dc, hbitmap)
        try:
            dst_pt = _POINT(pos_x, pos_y)
            src_pt = _POINT(0, 0)
            size = _SIZE(width, height)
            blend = _BLENDFUNCTION(AC_SRC_OVER, 0, 255, AC_SRC_ALPHA)
            self._user32.UpdateLayeredWindow(
                self._floating_hwnd,
                screen_dc,
                ctypes.byref(dst_pt),
                ctypes.byref(size),
                mem_dc,
                ctypes.byref(src_pt),
                0,
                ctypes.byref(blend),
                ULW_ALPHA,
            )
        finally:
            self._gdi32.SelectObject(mem_dc, old_obj)
            self._gdi32.DeleteDC(mem_dc)
            self._user32.ReleaseDC(None, screen_dc)
            self._renderer.destroy_bitmap(hbitmap)

        self._apply_floating_topmost()
        self._user32.ShowWindow(self._floating_hwnd, SW_SHOWNOACTIVATE)
        self._update_floating_tooltip(format_tray_tooltip(snapshot))

    def _apply_floating_topmost(self) -> None:
        if not self._floating_hwnd:
            return
        if self._taskbar_parent_hwnd:
            self._user32.SetWindowPos(
                self._floating_hwnd,
                ctypes.c_void_p(HWND_TOP),
                0,
                0,
                0,
                0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
            )
            return
        should_topmost = (
            True if self._settings.dock_to_taskbar else self._settings.always_on_top
        )
        insert_after = (
            ctypes.c_void_p(HWND_TOPMOST)
            if should_topmost
            else ctypes.c_void_p(HWND_NOTOPMOST)
        )
        self._user32.SetWindowPos(
            self._floating_hwnd,
            insert_after,
            0,
            0,
            0,
            0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
        )

    def _trigger_refresh(self) -> None:
        with self._snapshot_lock:
            if self._query_in_flight:
                return
            self._query_in_flight = True

        def worker() -> None:
            snapshot = _query_battery_snapshot()
            with self._snapshot_lock:
                self._snapshot = snapshot
                self._query_in_flight = False
            if self._tray_hwnd:
                self._user32.PostMessageW(
                    self._tray_hwnd,
                    WM_APP_BATTERY_UPDATED,
                    0,
                    0,
                )

        threading.Thread(target=worker, daemon=True).start()

    def _schedule_debounced_refresh(self) -> None:
        if self._tray_hwnd:
            self._user32.SetTimer(self._tray_hwnd, TIMER_ID_DEBOUNCE, 1500, None)

    def _show_context_menu(self, owner_hwnd: int) -> None:
        with self._snapshot_lock:
            snapshot = self._snapshot

        menu = self._user32.CreatePopupMenu()
        if not menu:
            return
        self._menu_open = True
        try:
            for line in format_menu_summary(snapshot):
                self._user32.AppendMenuW(menu, MF_STRING | MF_GRAYED, 0, line)
            self._user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
            self._user32.AppendMenuW(menu, MF_STRING, CMD_REFRESH, "立即刷新")

            taskbar_flags = MF_STRING | (
                MF_CHECKED if self._settings.dock_to_taskbar else 0
            )
            self._user32.AppendMenuW(
                menu,
                taskbar_flags,
                CMD_TOGGLE_TASKBAR,
                "嵌入任务栏显示",
            )

            lock_flags = MF_STRING | (
                MF_CHECKED if self._settings.lock_taskbar_position else 0
            )
            if not self._settings.dock_to_taskbar:
                lock_flags |= MF_GRAYED
            self._user32.AppendMenuW(
                menu,
                lock_flags,
                CMD_TOGGLE_TASKBAR_LOCK,
                "锁定任务栏位置（按住 Shift 可临时拖动）",
            )

            reset_flags = MF_STRING | (
                0 if self._settings.dock_to_taskbar else MF_GRAYED
            )
            self._user32.AppendMenuW(
                menu,
                reset_flags,
                CMD_RESET_TASKBAR_POS,
                "吸附回托盘左侧默认位置",
            )

            floating_flags = MF_STRING | (
                MF_CHECKED if self._settings.show_floating else 0
            )
            self._user32.AppendMenuW(
                menu,
                floating_flags,
                CMD_TOGGLE_FLOATING,
                "显示桌面悬浮胶囊",
            )

            topmost_flags = MF_STRING | (
                MF_CHECKED if self._settings.always_on_top else 0
            )
            if not self._settings.show_floating:
                topmost_flags |= MF_GRAYED
            self._user32.AppendMenuW(
                menu,
                topmost_flags,
                CMD_TOGGLE_TOPMOST,
                "悬浮胶囊置顶",
            )

            autostart_flags = MF_STRING | (
                MF_CHECKED if is_autostart_enabled() else 0
            )
            self._user32.AppendMenuW(
                menu,
                autostart_flags,
                CMD_TOGGLE_AUTOSTART,
                "开机自动启动",
            )

            self._user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
            self._user32.AppendMenuW(menu, MF_STRING, CMD_EXIT, "退出")

            cursor = _POINT()
            self._user32.GetCursorPos(ctypes.byref(cursor))
            self._user32.SetForegroundWindow(owner_hwnd)
            selected = int(
                self._user32.TrackPopupMenu(
                    menu,
                    TPM_RIGHTBUTTON | TPM_BOTTOMALIGN | TPM_RETURNCMD,
                    cursor.x,
                    cursor.y,
                    0,
                    owner_hwnd,
                    None,
                )
            )
            self._user32.PostMessageW(owner_hwnd, WM_NULL, 0, 0)
            if selected:
                self._handle_command(selected)
        finally:
            self._menu_open = False
            self._user32.DestroyMenu(menu)

    def _handle_command(self, command_id: int) -> None:
        if command_id == CMD_REFRESH:
            self._trigger_refresh()
        elif command_id == CMD_TOGGLE_TASKBAR:
            self._settings.dock_to_taskbar = not self._settings.dock_to_taskbar
            save_window_settings(self._settings)
            self._update_floating_capsule()
        elif command_id == CMD_TOGGLE_TASKBAR_LOCK:
            self._settings.lock_taskbar_position = (
                not self._settings.lock_taskbar_position
            )
            save_window_settings(self._settings)
        elif command_id == CMD_RESET_TASKBAR_POS:
            self._settings.taskbar_offset_x = DEFAULT_TASKBAR_OFFSET_X
            save_window_settings(self._settings)
            self._update_floating_capsule()
        elif command_id == CMD_TOGGLE_FLOATING:
            self._settings.show_floating = not self._settings.show_floating
            save_window_settings(self._settings)
            self._update_floating_capsule()
        elif command_id == CMD_TOGGLE_TOPMOST:
            self._settings.always_on_top = not self._settings.always_on_top
            save_window_settings(self._settings)
            self._apply_floating_topmost()
        elif command_id == CMD_TOGGLE_AUTOSTART:
            desired = not is_autostart_enabled()
            set_autostart_enabled(desired, Path(__file__))
        elif command_id == CMD_EXIT:
            self._shutdown()

    def _shutdown(self) -> None:
        if self._tray_hwnd:
            self._user32.KillTimer(self._tray_hwnd, TIMER_ID_POLL)
            self._user32.KillTimer(self._tray_hwnd, TIMER_ID_DEBOUNCE)
            self._user32.KillTimer(self._tray_hwnd, TIMER_ID_TASKBAR_SYNC)
            self._taskbar_sync_active = False
        self._remove_tray_icon()
        self._detach_from_taskbar()
        if self._floating_hwnd:
            self._user32.DestroyWindow(self._floating_hwnd)
            self._floating_hwnd = 0
        if self._tray_hwnd:
            self._user32.DestroyWindow(self._tray_hwnd)
            self._tray_hwnd = 0
        self._user32.PostQuitMessage(0)

    def _handle_tray_message(
        self,
        hwnd: int,
        msg: int,
        wparam: int,
        lparam: int,
    ) -> int:
        if msg == self._taskbar_created_msg:
            self._update_tray_icon(force_add=True)
            self._update_floating_capsule()
            return 0
        if msg == WM_APP_TRAY:
            event = lparam & 0xFFFF
            if event == WM_LBUTTONUP:
                self._trigger_refresh()
            elif event == WM_LBUTTONDBLCLK:
                if self._settings.capsule_mode == CAPSULE_MODE_HIDDEN:
                    self._handle_command(CMD_TOGGLE_TASKBAR)
                else:
                    self._settings.capsule_mode = CAPSULE_MODE_HIDDEN
                    save_window_settings(self._settings)
                    self._update_floating_capsule()
            elif event in (WM_RBUTTONUP, WM_CONTEXTMENU):
                self._show_context_menu(hwnd)
            return 0
        if msg == WM_APP_BATTERY_UPDATED:
            self._update_tray_icon()
            self._update_floating_capsule()
            return 0
        if msg == WM_TIMER:
            if wparam == TIMER_ID_POLL:
                self._trigger_refresh()
            elif wparam == TIMER_ID_DEBOUNCE:
                self._user32.KillTimer(hwnd, TIMER_ID_DEBOUNCE)
                self._trigger_refresh()
            elif wparam == TIMER_ID_TASKBAR_SYNC:
                self._sync_taskbar_dock_state()
            return 0
        if msg == WM_SETTINGCHANGE:
            self._update_tray_icon()
            self._update_floating_capsule()
            return 0
        if msg == WM_POWERBROADCAST and wparam in (
            PBT_APMRESUMEAUTOMATIC,
            PBT_APMRESUMESUSPEND,
        ):
            self._schedule_debounced_refresh()
            return 0
        if msg == WM_DEVICECHANGE and wparam == DBT_DEVNODES_CHANGED:
            self._schedule_debounced_refresh()
            return 0
        if msg == WM_COMMAND:
            self._handle_command(wparam & 0xFFFF)
            return 0
        if msg == WM_CLOSE:
            self._shutdown()
            return 0
        if msg == WM_ENDSESSION and wparam:
            self._remove_tray_icon()
            return 0
        if msg == WM_DESTROY:
            self._remove_tray_icon()
            return 0
        return int(self._user32.DefWindowProcW(hwnd, msg, wparam, lparam))

    def _handle_floating_message(
        self,
        hwnd: int,
        msg: int,
        wparam: int,
        lparam: int,
    ) -> int:
        if msg == WM_LBUTTONDOWN:
            if (
                self._settings.dock_to_taskbar
                and self._settings.lock_taskbar_position
                and not (wparam & MK_SHIFT)
            ):
                self._dragging = False
                self._drag_moved = False
                return 0
            cursor = _POINT()
            rect = _RECT()
            self._user32.GetCursorPos(ctypes.byref(cursor))
            self._user32.GetWindowRect(hwnd, ctypes.byref(rect))
            self._dragging = True
            self._drag_moved = False
            self._drag_start_cursor = (int(cursor.x), int(cursor.y))
            self._drag_start_window = (int(rect.left), int(rect.top))
            self._user32.SetCapture(hwnd)
            return 0
        if msg == WM_MOUSEMOVE:
            if self._settings.dock_to_taskbar and not self._floating_hovered:
                self._floating_hovered = True
                tme = _TRACKMOUSEEVENT(
                    ctypes.sizeof(_TRACKMOUSEEVENT),
                    TME_LEAVE,
                    hwnd,
                    0,
                )
                self._user32.TrackMouseEvent(ctypes.byref(tme))
                self._update_floating_capsule()

            if self._dragging:
                cursor = _POINT()
                self._user32.GetCursorPos(ctypes.byref(cursor))
                dx = int(cursor.x) - self._drag_start_cursor[0]
                dy = int(cursor.y) - self._drag_start_cursor[1]
                if abs(dx) > 4 or (not self._settings.dock_to_taskbar and abs(dy) > 4):
                    self._drag_moved = True
                if self._drag_moved:
                    if self._settings.dock_to_taskbar:
                        geometry = self._get_taskbar_geometry()
                        if geometry is not None:
                            tray_wnd, tb_rect, notify_rect = geometry
                            width = self._floating_size[0]
                            new_screen_x = snap_taskbar_x(
                                self._drag_start_window[0] + dx,
                                tb_rect,
                                notify_rect,
                                width,
                            )
                            new_screen_y = self._drag_start_window[1]
                            anchor_edge = (
                                notify_rect[0]
                                if notify_rect is not None and notify_rect[0] > tb_rect[0]
                                else tb_rect[2]
                            )
                            self._settings.taskbar_offset_x = new_screen_x - (
                                anchor_edge - width
                            )
                            attached = self._taskbar_parent_hwnd == tray_wnd
                            rel_x = new_screen_x - tb_rect[0] if attached else new_screen_x
                            rel_y = new_screen_y - tb_rect[1] if attached else new_screen_y
                            self._last_taskbar_pos = (rel_x, rel_y)
                            self._user32.SetWindowPos(
                                hwnd,
                                ctypes.c_void_p(HWND_TOP if attached else HWND_TOPMOST),
                                rel_x,
                                rel_y,
                                0,
                                0,
                                SWP_NOSIZE | SWP_NOACTIVATE,
                            )
                    else:
                        new_x = self._drag_start_window[0] + dx
                        new_y = self._drag_start_window[1] + dy
                        self._settings.floating_x = new_x
                        self._settings.floating_y = new_y
                        self._user32.SetWindowPos(
                            hwnd,
                            None,
                            new_x,
                            new_y,
                            0,
                            0,
                            SWP_NOSIZE | SWP_NOACTIVATE,
                        )
            return 0
        if msg == WM_MOUSELEAVE:
            if self._floating_hovered:
                self._floating_hovered = False
                if self._settings.dock_to_taskbar:
                    self._update_floating_capsule()
            return 0
        if msg == WM_LBUTTONUP:
            if self._dragging:
                self._dragging = False
                self._user32.ReleaseCapture()
                if self._drag_moved:
                    save_window_settings(self._settings)
                else:
                    self._trigger_refresh()
            elif self._settings.dock_to_taskbar and self._settings.lock_taskbar_position:
                self._trigger_refresh()
            return 0
        if msg == WM_CAPTURECHANGED:
            self._dragging = False
            return 0
        if msg in (WM_RBUTTONUP, WM_CONTEXTMENU):
            self._show_context_menu(self._tray_hwnd or hwnd)
            return 0
        if msg == WM_DPICHANGED:
            self._update_floating_capsule()
            return 0
        return int(self._user32.DefWindowProcW(hwnd, msg, wparam, lparam))

    def run(self) -> int:
        mutex = self._kernel32.CreateMutexW(None, False, SINGLE_INSTANCE_MUTEX)
        if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
            if mutex:
                self._kernel32.CloseHandle(mutex)
            return 0

        try:
            self._create_windows()
            self._update_tray_icon(force_add=True)
            self._update_floating_capsule()
            self._user32.SetTimer(
                self._tray_hwnd,
                TIMER_ID_POLL,
                self._poll_interval_ms,
                None,
            )
            self._trigger_refresh()

            message = _MSG()
            while self._user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
                self._user32.TranslateMessage(ctypes.byref(message))
                self._user32.DispatchMessageW(ctypes.byref(message))
            return 0
        finally:
            self._detach_from_taskbar()
            self._remove_tray_icon()
            self._renderer.close()
            if mutex:
                self._kernel32.CloseHandle(mutex)


def run_smoke_test() -> int:
    """Verify GDI+ icon & floating capsule rendering without opening UI windows."""
    renderer = GdiplusRenderer()
    samples = [
        BatterySnapshot(True, False, False, 89, 88, 89, 4055, "wireless", ""),
        BatterySnapshot(True, True, False, 95, 95, 95, 4080, "wired", ""),
        BatterySnapshot(True, False, False, 12, 12, 12, 3560, "wireless", ""),
        BatterySnapshot(True, False, True, 88, 85, 87, 4048, "wireless", ""),
        BatterySnapshot(False, False, False, 0, 0, 0, 0, "", "鼠标未连接"),
    ]
    try:
        for light_theme in (False, True):
            for snapshot in samples:
                hicon = renderer.render_tray_icon(
                    snapshot, size=32, light_theme=light_theme
                )
                assert hicon != 0, "render_tray_icon returned null handle"
                renderer.destroy_icon(hicon)

                hbitmap, width, height = renderer.render_floating_capsule(
                    snapshot, scale=1.25, light_theme=light_theme
                )
                assert hbitmap != 0 and width > 0 and height > 0
                renderer.destroy_bitmap(hbitmap)

                for hovered in (False, True):
                    tb_bitmap, tb_w, tb_h = renderer.render_floating_capsule(
                        snapshot,
                        scale=1.25,
                        light_theme=light_theme,
                        taskbar_style=True,
                        hovered=hovered,
                        max_height=44,
                    )
                    assert tb_bitmap != 0 and tb_w > 0 and tb_h > 0
                    renderer.destroy_bitmap(tb_bitmap)
    finally:
        renderer.close()
    print("smoke-test ok")
    return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Scyrox V6 Battery Windows system tray & taskbar capsule"
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=10.0,
        help="Polling interval in seconds (default: 10)",
    )
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument(
        "--taskbar",
        action="store_true",
        help="Dock the wide battery capsule directly onto the Windows taskbar",
    )
    mode_group.add_argument(
        "--floating",
        action="store_true",
        help="Show the free-floating desktop battery capsule on startup",
    )
    mode_group.add_argument(
        "--no-floating",
        "--tray-only",
        dest="tray_only",
        action="store_true",
        help="Start in tray-only mode",
    )
    parser.add_argument(
        "--smoke-test",
        action="store_true",
        help="Verify GDI+ rendering and exit immediately",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    if sys.platform != "win32":
        print("scyrox_tray.py only runs on Windows.", file=sys.stderr)
        return 1

    args = parse_args(argv)
    _enable_dpi_awareness()
    if args.smoke_test:
        return run_smoke_test()

    capsule_mode_override: str | None = None
    if args.taskbar:
        capsule_mode_override = CAPSULE_MODE_TASKBAR
    elif args.floating:
        capsule_mode_override = CAPSULE_MODE_FLOATING
    elif args.tray_only:
        capsule_mode_override = CAPSULE_MODE_HIDDEN

    app = ScyroxTrayApp(
        poll_interval_seconds=args.interval,
        capsule_mode_override=capsule_mode_override,
    )
    return app.run()


if __name__ == "__main__":
    raise SystemExit(main())
