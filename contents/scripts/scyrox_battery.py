#!/usr/bin/python

import json
import math
import os
import select
import time
from dataclasses import dataclass
from pathlib import Path


VENDOR_ID = 0x3554
PRODUCT_MODES = {
    0xF5F6: "wired",
    0xF5F7: "wireless",
}
REPORT_ID = 8
ONLINE_COMMAND = 3
BATTERY_COMMAND = 4
REPORT_LENGTH = 17
RESPONSE_TIMEOUT_SECONDS = 1.0
EXPECTED_CHECKSUM = 0x55
VOLTAGE_THRESHOLDS_MV = (
    3050,
    3420,
    3480,
    3540,
    3600,
    3660,
    3720,
    3760,
    3800,
    3840,
    3880,
    3920,
    3940,
    3960,
    3980,
    4000,
    4020,
    4040,
    4060,
    4080,
    4110,
)
SMOOTH_STEP_SECONDS = 10
STATE_RESET_SECONDS = 1800


class DeviceNotFoundError(Exception):
    pass


class ProtocolError(Exception):
    pass


@dataclass(frozen=True)
class HidDevice:
    path: Path
    mode: str


@dataclass(frozen=True)
class DisplayState:
    address: str
    level: int
    stepped_at: float


@dataclass(frozen=True)
class CachedReading:
    raw_level: int
    target_level: int
    voltage_mv: int
    sampled_at: float


def parse_properties(path: Path) -> dict[str, str]:
    properties: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        key, separator, value = line.partition("=")
        if separator:
            properties[key] = value
    return properties


def parse_hid_id(value: str) -> tuple[int, int]:
    fields = value.split(":")
    if len(fields) != 3:
        raise ProtocolError(f"invalid HID_ID: {value}")
    return int(fields[1], 16), int(fields[2], 16)


def supports_battery_report(descriptor: bytes) -> bool:
    report_declaration = bytes((0x85, REPORT_ID))
    report_size = bytes((0x95, 0x10))
    return report_declaration in descriptor and report_size in descriptor


def discover_devices() -> list[HidDevice]:
    devices: list[HidDevice] = []
    for hidraw_path in Path("/sys/class/hidraw").glob("hidraw*"):
        device_path = hidraw_path / "device"
        properties = parse_properties(device_path / "uevent")
        hid_id = properties.get("HID_ID")
        if hid_id is None:
            continue
        vendor_id, product_id = parse_hid_id(hid_id)
        if vendor_id != VENDOR_ID or product_id not in PRODUCT_MODES:
            continue
        descriptor = (device_path / "report_descriptor").read_bytes()
        if supports_battery_report(descriptor):
            devices.append(HidDevice(Path("/dev") / hidraw_path.name, PRODUCT_MODES[product_id]))
    return sorted(devices, key=lambda device: device.mode != "wired")


def make_report(command: int) -> bytes:
    payload = bytearray(REPORT_LENGTH - 1)
    payload[0] = command
    payload[-1] = (EXPECTED_CHECKSUM - sum(payload[:-1]) - REPORT_ID) & 0xFF
    return bytes((REPORT_ID,)) + payload


def voltage_to_level(voltage_mv: int, charging: bool) -> int:
    if voltage_mv >= VOLTAGE_THRESHOLDS_MV[-1]:
        return 99 if charging else 100

    for index, upper_bound in enumerate(VOLTAGE_THRESHOLDS_MV):
        if voltage_mv >= upper_bound:
            continue
        if index == 0:
            return 1
        lower_bound = VOLTAGE_THRESHOLDS_MV[index - 1]
        segment_size = (upper_bound - lower_bound) / 5
        interpolated = (
            (voltage_mv - lower_bound) / segment_size + (index - 1) * 5
        )
        level = math.floor(interpolated + 0.5)
        if level in (0, 15):
            level += 1
        return max(0, min(100, level))

    raise AssertionError("voltage threshold lookup must return a level")


def state_file_path() -> Path:
    configured_state_home = os.environ.get("XDG_STATE_HOME")
    state_home = (
        Path(configured_state_home)
        if configured_state_home
        else Path.home() / ".local" / "state"
    )
    return state_home / "scyrox-v6-battery" / "display.json"


def load_display_state(path: Path, address: str) -> DisplayState | None:
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        state = DisplayState(
            address=str(data["address"]),
            level=int(data["level"]),
            stepped_at=float(data["stepped_at"]),
        )
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError):
        return None
    if state.address != address or not 0 <= state.level <= 100:
        return None
    return state


def load_cached_reading(path: Path) -> CachedReading | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        reading = CachedReading(
            raw_level=int(data["raw_level"]),
            target_level=int(data["target_level"]),
            voltage_mv=int(data["voltage_mv"]),
            sampled_at=float(data["sampled_at"]),
        )
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError):
        return None
    if not 0 <= reading.raw_level <= 100:
        return None
    if not 0 <= reading.target_level <= 100:
        return None
    if reading.voltage_mv < 0:
        return None
    return reading


def save_battery_state(
    path: Path,
    display_state: DisplayState,
    reading: CachedReading,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_suffix(".tmp")
    temporary_path.write_text(
        json.dumps(
            {
                "address": display_state.address,
                "level": display_state.level,
                "stepped_at": display_state.stepped_at,
                "raw_level": reading.raw_level,
                "target_level": reading.target_level,
                "voltage_mv": reading.voltage_mv,
                "sampled_at": reading.sampled_at,
            },
            separators=(",", ":"),
        ),
        encoding="utf-8",
    )
    os.replace(temporary_path, path)


def smooth_level(
    target_level: int,
    now: float,
    previous_state: DisplayState | None,
    address: str,
) -> DisplayState:
    if previous_state is None:
        return DisplayState(address, target_level, now)

    elapsed = now - previous_state.stepped_at
    if elapsed < 0 or elapsed > STATE_RESET_SECONDS:
        return DisplayState(address, target_level, now)

    step_count = math.floor(elapsed / SMOOTH_STEP_SECONDS)
    if step_count == 0 or previous_state.level == target_level:
        return previous_state

    difference = target_level - previous_state.level
    adjustment = min(abs(difference), step_count)
    direction = 1 if difference > 0 else -1
    return DisplayState(
        address,
        previous_state.level + direction * adjustment,
        previous_state.stepped_at + step_count * SMOOTH_STEP_SECONDS,
    )


def device_address(online_response: bytes) -> str:
    return "".join(f"{value:02x}" for value in online_response[7:10])


def cached_battery_result(
    device: HidDevice,
    path: Path,
    address: str,
) -> dict[str, object]:
    display_state = load_display_state(path, address)
    if display_state is None:
        return {"connected": False, "mode": device.mode}

    reading = load_cached_reading(path)
    raw_level = reading.raw_level if reading is not None else display_state.level
    target_level = (
        reading.target_level if reading is not None else display_state.level
    )
    voltage_mv = reading.voltage_mv if reading is not None else 0
    sampled_at = reading.sampled_at if reading is not None else display_state.stepped_at
    return {
        "connected": True,
        "cached": True,
        "mode": device.mode,
        "level": display_state.level,
        "raw_level": raw_level,
        "target_level": target_level,
        "charging": False,
        "voltage_mv": voltage_mv,
        "sampled_at": sampled_at,
    }


def read_response(file_descriptor: int, command: int) -> bytes:
    deadline = time.monotonic() + RESPONSE_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        readable, _, _ = select.select(
            (file_descriptor,), (), (), deadline - time.monotonic()
        )
        if not readable:
            break
        response = os.read(file_descriptor, 64)
        if len(response) < 2 or response[0] != REPORT_ID or response[1] != command:
            continue
        if len(response) != REPORT_LENGTH:
            raise ProtocolError(f"unexpected report length: {len(response)}")
        if response[2] != 0:
            raise ProtocolError(f"device returned status {response[2]}")
        if sum(response) & 0xFF != EXPECTED_CHECKSUM:
            raise ProtocolError("invalid response checksum")
        return response
    raise TimeoutError(f"command {command} timed out")


def transact(file_descriptor: int, command: int) -> bytes:
    os.write(file_descriptor, make_report(command))
    return read_response(file_descriptor, command)


def read_battery(device: HidDevice) -> dict[str, object]:
    file_descriptor = os.open(device.path, os.O_RDWR | os.O_NONBLOCK)
    try:
        online_response = transact(file_descriptor, ONLINE_COMMAND)
        if online_response[6] != 1:
            return cached_battery_result(
                device,
                state_file_path(),
                device_address(online_response),
            )
        battery_response = transact(file_descriptor, BATTERY_COMMAND)
    finally:
        os.close(file_descriptor)

    raw_level = battery_response[6]
    if not 0 <= raw_level <= 100:
        raise ProtocolError(f"invalid battery level: {raw_level}")
    charging = battery_response[7] == 1
    voltage_mv = (battery_response[8] << 8) | battery_response[9]
    target_level = (
        voltage_to_level(voltage_mv, charging) if voltage_mv > 0 else raw_level
    )
    address = device_address(online_response)
    path = state_file_path()
    sampled_at = time.time()
    display_state = smooth_level(
        target_level,
        sampled_at,
        load_display_state(path, address),
        address,
    )
    save_battery_state(
        path,
        display_state,
        CachedReading(raw_level, target_level, voltage_mv, sampled_at),
    )
    return {
        "connected": True,
        "cached": False,
        "mode": device.mode,
        "level": display_state.level,
        "raw_level": raw_level,
        "target_level": target_level,
        "charging": charging,
        "voltage_mv": voltage_mv,
        "sampled_at": sampled_at,
    }


def query_battery() -> dict[str, object]:
    devices = discover_devices()
    if not devices:
        raise DeviceNotFoundError("Scyrox V6 not found")
    return read_battery(devices[0])


def print_result(result: dict[str, object]) -> None:
    print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))


def main() -> int:
    try:
        print_result(query_battery())
        return 0
    except DeviceNotFoundError as error:
        print_result({"connected": False, "error": str(error)})
        return 2
    except PermissionError as error:
        print_result({"connected": False, "error": f"permission denied: {error.filename}"})
        return 3
    except (OSError, ProtocolError, TimeoutError) as error:
        print_result({"connected": False, "error": str(error)})
        return 4


if __name__ == "__main__":
    raise SystemExit(main())
