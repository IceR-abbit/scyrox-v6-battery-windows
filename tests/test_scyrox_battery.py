import json
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT_DIRECTORY = Path(__file__).parents[1] / "contents" / "scripts"
sys.path.insert(0, str(SCRIPT_DIRECTORY))

from scyrox_battery import (
    CachedReading,
    DisplayState,
    HidDevice,
    cached_battery_result,
    save_battery_state,
    smooth_level,
    voltage_to_level,
)


class VoltageToLevelTests(unittest.TestCase):
    def test_wireless_voltage_matches_official_curve(self) -> None:
        self.assertEqual(voltage_to_level(4055, False), 89)

    def test_wired_voltage_matches_official_curve(self) -> None:
        self.assertEqual(voltage_to_level(4080, True), 95)

    def test_full_charge_is_capped_while_charging(self) -> None:
        self.assertEqual(voltage_to_level(4120, True), 99)
        self.assertEqual(voltage_to_level(4120, False), 100)


class SmoothLevelTests(unittest.TestCase):
    ADDRESS = "5e986d"

    def test_mode_switch_does_not_change_level_immediately(self) -> None:
        previous = DisplayState(self.ADDRESS, 95, 1000.0)
        current = smooth_level(89, 1001.0, previous, self.ADDRESS)
        self.assertEqual(current.level, 95)

    def test_level_moves_at_most_once_per_ten_seconds(self) -> None:
        previous = DisplayState(self.ADDRESS, 95, 1000.0)
        current = smooth_level(89, 1030.0, previous, self.ADDRESS)
        self.assertEqual(current.level, 92)
        self.assertEqual(current.stepped_at, 1030.0)

    def test_level_stops_at_target(self) -> None:
        previous = DisplayState(self.ADDRESS, 95, 1000.0)
        current = smooth_level(89, 1100.0, previous, self.ADDRESS)
        self.assertEqual(current.level, 89)

    def test_stale_state_resets_to_target(self) -> None:
        previous = DisplayState(self.ADDRESS, 95, 1000.0)
        current = smooth_level(89, 3001.0, previous, self.ADDRESS)
        self.assertEqual(current.level, 89)
        self.assertEqual(current.stepped_at, 3001.0)


class CachedBatteryResultTests(unittest.TestCase):
    ADDRESS = "5e986d"
    DEVICE = HidDevice(Path("/dev/hidraw0"), "wireless")

    def test_legacy_state_keeps_displaying_last_level(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "display.json"
            path.write_text(
                json.dumps(
                    {
                        "address": self.ADDRESS,
                        "level": 92,
                        "stepped_at": 1000.0,
                    }
                ),
                encoding="utf-8",
            )
            result = cached_battery_result(self.DEVICE, path, self.ADDRESS)

        self.assertEqual(result["connected"], True)
        self.assertEqual(result["cached"], True)
        self.assertEqual(result["level"], 92)
        self.assertEqual(result["raw_level"], 92)
        self.assertEqual(result["charging"], False)

    def test_extended_state_preserves_last_successful_reading(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "display.json"
            display_state = DisplayState(self.ADDRESS, 88, 1000.0)
            reading = CachedReading(85, 87, 4048, 1001.0)
            save_battery_state(path, display_state, reading)
            result = cached_battery_result(self.DEVICE, path, self.ADDRESS)

        self.assertEqual(result["level"], 88)
        self.assertEqual(result["raw_level"], 85)
        self.assertEqual(result["target_level"], 87)
        self.assertEqual(result["voltage_mv"], 4048)
        self.assertEqual(result["sampled_at"], 1001.0)

    def test_missing_cache_remains_disconnected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "display.json"
            result = cached_battery_result(self.DEVICE, path, self.ADDRESS)

        self.assertEqual(result, {"connected": False, "mode": "wireless"})


if __name__ == "__main__":
    unittest.main()
