import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


REPO_ROOT = Path(__file__).parents[1]
SCRIPT_DIRECTORY = REPO_ROOT / "contents" / "scripts"
WINDOWS_DIRECTORY = REPO_ROOT / "windows"
sys.path.insert(0, str(SCRIPT_DIRECTORY))
sys.path.insert(0, str(WINDOWS_DIRECTORY))

import scyrox_battery  # noqa: E402
from battery_ui import (  # noqa: E402
    CAPSULE_MODE_FLOATING,
    CAPSULE_MODE_HIDDEN,
    CAPSULE_MODE_TASKBAR,
    BatterySnapshot,
    TRAY_TOOLTIP_MAX_LENGTH,
    WindowSettings,
    capsule_palette,
    compute_taskbar_dock_position,
    format_menu_summary,
    format_tray_tooltip,
    load_window_settings,
    save_window_settings,
    snap_taskbar_x,
    tray_capsule_palette,
)
from win_autostart import build_autostart_command, resolve_pythonw_executable  # noqa: E402


def _build_valid_response(command: int, payload_bytes: dict[int, int] | None = None) -> bytes:
    buf = bytearray(scyrox_battery.REPORT_LENGTH)
    buf[0] = scyrox_battery.REPORT_ID
    buf[1] = command
    buf[2] = 0
    for index, value in (payload_bytes or {}).items():
        buf[index] = value
    buf[-1] = (scyrox_battery.EXPECTED_CHECKSUM - sum(buf[:-1])) & 0xFF
    return bytes(buf)


class CrossPlatformProtocolTests(unittest.TestCase):
    def test_validate_response_accepts_exact_and_padded_windows_reports(self) -> None:
        valid = _build_valid_response(scyrox_battery.BATTERY_COMMAND, {6: 88, 7: 0})
        self.assertEqual(
            scyrox_battery.validate_response(valid, scyrox_battery.BATTERY_COMMAND),
            valid,
        )

        padded = valid + bytes(48)
        self.assertEqual(
            scyrox_battery.validate_response(
                padded,
                scyrox_battery.BATTERY_COMMAND,
                allow_trailing_zeros=True,
            ),
            valid,
        )
        with self.assertRaises(scyrox_battery.ProtocolError):
            scyrox_battery.validate_response(padded, scyrox_battery.BATTERY_COMMAND)

    def test_validate_response_ignores_unrelated_reports(self) -> None:
        other = _build_valid_response(scyrox_battery.ONLINE_COMMAND)
        self.assertIsNone(
            scyrox_battery.validate_response(other, scyrox_battery.BATTERY_COMMAND)
        )
        self.assertIsNone(
            scyrox_battery.validate_response(b"\x01\x04", scyrox_battery.BATTERY_COMMAND)
        )

    def test_validate_response_rejects_bad_status_and_checksum(self) -> None:
        bad_status = bytearray(_build_valid_response(scyrox_battery.BATTERY_COMMAND))
        bad_status[2] = 1
        bad_status[-1] = (scyrox_battery.EXPECTED_CHECKSUM - sum(bad_status[:-1])) & 0xFF
        with self.assertRaises(scyrox_battery.ProtocolError):
            scyrox_battery.validate_response(bytes(bad_status), scyrox_battery.BATTERY_COMMAND)

        bad_checksum = bytearray(_build_valid_response(scyrox_battery.BATTERY_COMMAND))
        bad_checksum[-1] ^= 0x01
        with self.assertRaises(scyrox_battery.ProtocolError):
            scyrox_battery.validate_response(bytes(bad_checksum), scyrox_battery.BATTERY_COMMAND)

    def test_state_file_path_uses_localappdata_on_windows(self) -> None:
        with mock.patch.object(scyrox_battery.sys, "platform", "win32"):
            with mock.patch.dict(
                os.environ,
                {"LOCALAPPDATA": r"C:\Users\Test\AppData\Local"},
                clear=True,
            ):
                path = scyrox_battery.state_file_path()
                self.assertEqual(
                    path,
                    Path(r"C:\Users\Test\AppData\Local")
                    / "scyrox-v6-battery"
                    / "display.json",
                )

            with mock.patch.dict(
                os.environ,
                {
                    "XDG_STATE_HOME": r"C:\CustomState",
                    "LOCALAPPDATA": r"C:\Users\Test\AppData\Local",
                },
                clear=True,
            ):
                self.assertEqual(
                    scyrox_battery.state_file_path(),
                    Path(r"C:\CustomState") / "scyrox-v6-battery" / "display.json",
                )

    def test_query_battery_falls_back_to_next_device(self) -> None:
        first = scyrox_battery.HidDevice(Path("dev1"), "wired")
        second = scyrox_battery.HidDevice(Path("dev2"), "wireless")
        expected = {"connected": True, "level": 80, "mode": "wireless"}

        def fake_read(device: scyrox_battery.HidDevice) -> dict[str, object]:
            if device == first:
                raise TimeoutError("timed out")
            return expected

        with (
            mock.patch.object(scyrox_battery, "discover_devices", return_value=[first, second]),
            mock.patch.object(scyrox_battery, "read_battery", side_effect=fake_read),
        ):
            self.assertEqual(scyrox_battery.query_battery(), expected)


class WindowsUiTests(unittest.TestCase):
    def test_tooltip_and_menu_formatting(self) -> None:
        live = BatterySnapshot.from_result(
            {
                "connected": True,
                "charging": True,
                "cached": False,
                "level": 95,
                "raw_level": 94,
                "target_level": 95,
                "voltage_mv": 4080,
                "mode": "wired",
            }
        )
        tooltip = format_tray_tooltip(live)
        self.assertIn("Scyrox V6 · 95%", tooltip)
        self.assertIn("有线连接 · 4.080 V", tooltip)
        self.assertIn("正在充电", tooltip)
        self.assertLessEqual(len(tooltip), TRAY_TOOLTIP_MAX_LENGTH)

        menu_lines = format_menu_summary(live)
        self.assertEqual(len(menu_lines), 3)
        self.assertIn("有线连接", menu_lines[0])

        cached = BatterySnapshot.from_result(
            {
                "connected": True,
                "cached": True,
                "level": 88,
                "mode": "wireless",
            }
        )
        self.assertIn("休眠", format_tray_tooltip(cached))

        long_error = BatterySnapshot(connected=False, error="E" * 200)
        self.assertEqual(len(format_tray_tooltip(long_error)), TRAY_TOOLTIP_MAX_LENGTH)

    def test_capsule_palette_semantics(self) -> None:
        charging = BatterySnapshot(connected=True, charging=True, level=50)
        low = BatterySnapshot(connected=True, charging=False, level=15)
        normal = BatterySnapshot(connected=True, charging=False, level=75)
        offline = BatterySnapshot(connected=False)

        self.assertEqual(capsule_palette(charging, light_theme=False)["fill"], 0xFF166534)
        self.assertEqual(capsule_palette(charging, light_theme=False)["outline"], 0xFF22C55E)
        self.assertEqual(capsule_palette(low, light_theme=False)["fill"], 0xFF991B1B)
        self.assertEqual(capsule_palette(normal, light_theme=False)["fill"], 0xFF3B4454)
        self.assertEqual(capsule_palette(offline, light_theme=True)["outline"], 0xFF6E7781)

        for snapshot in (charging, low, normal, offline):
            for light_theme in (False, True):
                self.assertEqual(
                    capsule_palette(snapshot, light_theme=light_theme),
                    tray_capsule_palette(snapshot, light_theme=light_theme),
                )

    def test_window_settings_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "windows_settings.json"
            original = WindowSettings(
                capsule_mode=CAPSULE_MODE_TASKBAR,
                always_on_top=False,
                floating_x=320,
                floating_y=480,
                taskbar_offset_x=-24,
            )
            save_window_settings(original, path)
            loaded = load_window_settings(path)
            self.assertEqual(loaded, original)
            self.assertTrue(loaded.dock_to_taskbar)
            self.assertFalse(loaded.show_floating)

            # Backward-compatible load of legacy show_floating JSON
            path.write_text('{"show_floating":true,"always_on_top":true}', encoding="utf-8")
            legacy = load_window_settings(path)
            self.assertEqual(legacy.capsule_mode, CAPSULE_MODE_FLOATING)
            self.assertTrue(legacy.show_floating)

            path.write_text("{corrupt", encoding="utf-8")
            self.assertEqual(load_window_settings(path), WindowSettings())
            self.assertEqual(load_window_settings(path).capsule_mode, CAPSULE_MODE_HIDDEN)

    def test_compute_taskbar_dock_position(self) -> None:
        tb_rect = (0, 1032, 1920, 1080)  # 48px tall Windows 11 taskbar
        notify_rect = (1680, 1032, 1920, 1080)
        x, y = compute_taskbar_dock_position(tb_rect, notify_rect, 100, 36, offset_x=-8)
        self.assertEqual(x, 1572)
        self.assertEqual(y, 1038)

        # Clamps safely inside taskbar when offset pushes far left
        clamped_x, _ = compute_taskbar_dock_position(
            tb_rect, notify_rect, 100, 36, offset_x=-5000
        )
        self.assertEqual(clamped_x, 8)

        # Refuses to overlap TrayNotifyWnd on the right
        right_clamped, _ = compute_taskbar_dock_position(
            tb_rect, notify_rect, 100, 36, offset_x=500
        )
        self.assertEqual(right_clamped, 1576)

        # Magnetically snaps near tray-left anchor (1572) and taskbar-left anchor (12)
        self.assertEqual(snap_taskbar_x(1560, tb_rect, notify_rect, 100), 1572)
        self.assertEqual(snap_taskbar_x(28, tb_rect, notify_rect, 100), 12)
        self.assertEqual(snap_taskbar_x(900, tb_rect, notify_rect, 100), 900)


class WindowsAutostartTests(unittest.TestCase):
    def test_resolve_pythonw_and_command_quoting(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory) / "Python 311"
            folder.mkdir()
            python_exe = folder / "python.exe"
            pythonw_exe = folder / "pythonw.exe"
            python_exe.write_text("", encoding="utf-8")
            pythonw_exe.write_text("", encoding="utf-8")

            resolved = resolve_pythonw_executable(python_exe)
            self.assertEqual(resolved, pythonw_exe)

            script = folder / "scyrox_tray.py"
            command = build_autostart_command(script, executable=python_exe)
            self.assertEqual(command, f'"{pythonw_exe}" "{script.resolve()}"')


class WindowsIconAssetTests(unittest.TestCase):
    def test_bundled_ico_contains_expected_multi_resolution_frames(self) -> None:
        import struct

        ico_path = WINDOWS_DIRECTORY / "assets" / "scyrox_battery.ico"
        self.assertTrue(ico_path.is_file(), "scyrox_battery.ico must exist")
        data = ico_path.read_bytes()
        reserved, icon_type, count = struct.unpack_from("<HHH", data, 0)
        self.assertEqual(reserved, 0)
        self.assertEqual(icon_type, 1)
        self.assertGreaterEqual(count, 5)

        sizes: list[int] = []
        for idx in range(count):
            width, height, _, _, _, bpp, byte_size, offset = struct.unpack_from(
                "<BBBBHHII", data, 6 + idx * 16
            )
            dim = 256 if width == 0 else width
            self.assertEqual(width, height)
            self.assertEqual(bpp, 32)
            self.assertGreater(byte_size, 0)
            self.assertLessEqual(offset + byte_size, len(data))
            sizes.append(dim)

        for required in (16, 32, 48, 256):
            self.assertIn(required, sizes)


@unittest.skipUnless(sys.platform == "win32", "GDI+ renderer tests require Windows")
class WindowsRendererTests(unittest.TestCase):
    def test_gdiplus_renders_tray_and_floating_capsule(self) -> None:
        from capsule_renderer import GdiplusRenderer

        renderer = GdiplusRenderer()
        try:
            for light_theme in (False, True):
                for snapshot in (
                    BatterySnapshot(True, False, False, 89, 88, 89, 4055, "wireless", ""),
                    BatterySnapshot(True, True, False, 100, 100, 100, 4120, "wired", ""),
                    BatterySnapshot(True, False, False, 10, 10, 10, 3550, "wireless", ""),
                    BatterySnapshot(False, False, False, 0, 0, 0, 0, "", "鼠标未连接"),
                ):
                    hicon = renderer.render_tray_icon(
                        snapshot, size=32, light_theme=light_theme
                    )
                    self.assertNotEqual(hicon, 0)
                    renderer.destroy_icon(hicon)

                    hbitmap, width, height = renderer.render_floating_capsule(
                        snapshot, scale=1.5, light_theme=light_theme
                    )
                    self.assertNotEqual(hbitmap, 0)
                    self.assertGreater(width, 40)
                    self.assertGreater(height, 20)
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
                        self.assertNotEqual(tb_bitmap, 0)
                        self.assertGreater(tb_w, 40)
                        self.assertLessEqual(tb_h, 46)
                        renderer.destroy_bitmap(tb_bitmap)
        finally:
            renderer.close()


if __name__ == "__main__":
    unittest.main()
