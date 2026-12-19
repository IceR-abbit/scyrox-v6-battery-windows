#!/usr/bin/python

import errno
import json
import math
import os
import select
import struct
import sys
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
    input_report_length: int = REPORT_LENGTH
    output_report_length: int = REPORT_LENGTH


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


def discover_linux_devices() -> list[HidDevice]:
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
            devices.append(
                HidDevice(Path("/dev") / hidraw_path.name, PRODUCT_MODES[product_id])
            )
    return sorted(devices, key=lambda device: device.mode != "wired")


def _windows_hid_api():
    import ctypes
    from ctypes import wintypes

    class GUID(ctypes.Structure):
        _fields_ = [
            ("Data1", wintypes.DWORD),
            ("Data2", wintypes.WORD),
            ("Data3", wintypes.WORD),
            ("Data4", ctypes.c_ubyte * 8),
        ]

    class SP_DEVICE_INTERFACE_DATA(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("InterfaceClassGuid", GUID),
            ("Flags", wintypes.DWORD),
            ("Reserved", ctypes.c_size_t),
        ]

    class HIDD_ATTRIBUTES(ctypes.Structure):
        _fields_ = [
            ("Size", wintypes.ULONG),
            ("VendorID", wintypes.USHORT),
            ("ProductID", wintypes.USHORT),
            ("VersionNumber", wintypes.USHORT),
        ]

    class HIDP_CAPS(ctypes.Structure):
        _fields_ = [
            ("Usage", wintypes.USHORT),
            ("UsagePage", wintypes.USHORT),
            ("InputReportByteLength", wintypes.USHORT),
            ("OutputReportByteLength", wintypes.USHORT),
            ("FeatureReportByteLength", wintypes.USHORT),
            ("Reserved", wintypes.USHORT * 17),
            ("NumberLinkCollectionNodes", wintypes.USHORT),
            ("NumberInputButtonCaps", wintypes.USHORT),
            ("NumberInputValueCaps", wintypes.USHORT),
            ("NumberInputDataIndices", wintypes.USHORT),
            ("NumberOutputButtonCaps", wintypes.USHORT),
            ("NumberOutputValueCaps", wintypes.USHORT),
            ("NumberOutputDataIndices", wintypes.USHORT),
            ("NumberFeatureButtonCaps", wintypes.USHORT),
            ("NumberFeatureValueCaps", wintypes.USHORT),
            ("NumberFeatureDataIndices", wintypes.USHORT),
        ]

    class HIDP_VALUE_CAPS(ctypes.Structure):
        _fields_ = [
            ("UsagePage", wintypes.USHORT),
            ("ReportID", ctypes.c_ubyte),
            ("IsAlias", ctypes.c_ubyte),
            ("BitField", wintypes.USHORT),
            ("LinkCollection", wintypes.USHORT),
            ("LinkUsage", wintypes.USHORT),
            ("LinkUsagePage", wintypes.USHORT),
            ("IsRange", ctypes.c_ubyte),
            ("IsStringRange", ctypes.c_ubyte),
            ("IsDesignatorRange", ctypes.c_ubyte),
            ("IsAbsolute", ctypes.c_ubyte),
            ("HasNull", ctypes.c_ubyte),
            ("Reserved", ctypes.c_ubyte),
            ("BitSize", wintypes.USHORT),
            ("ReportCount", wintypes.USHORT),
            ("Reserved2", wintypes.USHORT * 5),
            ("UnitsExp", wintypes.ULONG),
            ("Units", wintypes.ULONG),
            ("LogicalMin", wintypes.LONG),
            ("LogicalMax", wintypes.LONG),
            ("PhysicalMin", wintypes.LONG),
            ("PhysicalMax", wintypes.LONG),
            ("UnionTail", wintypes.USHORT * 8),
        ]

    class OVERLAPPED(ctypes.Structure):
        _fields_ = [
            ("Internal", ctypes.c_size_t),
            ("InternalHigh", ctypes.c_size_t),
            ("Offset", wintypes.DWORD),
            ("OffsetHigh", wintypes.DWORD),
            ("hEvent", wintypes.HANDLE),
        ]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    setupapi = ctypes.WinDLL("setupapi", use_last_error=True)
    hid = ctypes.WinDLL("hid", use_last_error=True)

    kernel32.CreateFileW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    ]
    kernel32.CreateFileW.restype = wintypes.HANDLE

    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    kernel32.CreateEventW.argtypes = [
        ctypes.c_void_p,
        wintypes.BOOL,
        wintypes.BOOL,
        wintypes.LPCWSTR,
    ]
    kernel32.CreateEventW.restype = wintypes.HANDLE

    kernel32.ResetEvent.argtypes = [wintypes.HANDLE]
    kernel32.ResetEvent.restype = wintypes.BOOL

    kernel32.ReadFile.argtypes = [
        wintypes.HANDLE,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
        ctypes.POINTER(OVERLAPPED),
    ]
    kernel32.ReadFile.restype = wintypes.BOOL

    kernel32.WriteFile.argtypes = [
        wintypes.HANDLE,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
        ctypes.POINTER(OVERLAPPED),
    ]
    kernel32.WriteFile.restype = wintypes.BOOL

    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.WaitForSingleObject.restype = wintypes.DWORD

    kernel32.GetOverlappedResult.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(OVERLAPPED),
        ctypes.POINTER(wintypes.DWORD),
        wintypes.BOOL,
    ]
    kernel32.GetOverlappedResult.restype = wintypes.BOOL

    kernel32.CancelIoEx.argtypes = [wintypes.HANDLE, ctypes.POINTER(OVERLAPPED)]
    kernel32.CancelIoEx.restype = wintypes.BOOL

    setupapi.SetupDiGetClassDevsW.argtypes = [
        ctypes.POINTER(GUID),
        wintypes.LPCWSTR,
        wintypes.HWND,
        wintypes.DWORD,
    ]
    setupapi.SetupDiGetClassDevsW.restype = ctypes.c_void_p

    setupapi.SetupDiEnumDeviceInterfaces.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(GUID),
        wintypes.DWORD,
        ctypes.POINTER(SP_DEVICE_INTERFACE_DATA),
    ]
    setupapi.SetupDiEnumDeviceInterfaces.restype = wintypes.BOOL

    setupapi.SetupDiGetDeviceInterfaceDetailW.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(SP_DEVICE_INTERFACE_DATA),
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
        ctypes.c_void_p,
    ]
    setupapi.SetupDiGetDeviceInterfaceDetailW.restype = wintypes.BOOL

    setupapi.SetupDiDestroyDeviceInfoList.argtypes = [ctypes.c_void_p]
    setupapi.SetupDiDestroyDeviceInfoList.restype = wintypes.BOOL

    hid.HidD_GetHidGuid.argtypes = [ctypes.POINTER(GUID)]
    hid.HidD_GetHidGuid.restype = None

    hid.HidD_GetAttributes.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(HIDD_ATTRIBUTES),
    ]
    hid.HidD_GetAttributes.restype = ctypes.c_ubyte

    hid.HidD_GetPreparsedData.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    hid.HidD_GetPreparsedData.restype = ctypes.c_ubyte

    hid.HidD_FreePreparsedData.argtypes = [ctypes.c_void_p]
    hid.HidD_FreePreparsedData.restype = ctypes.c_ubyte

    hid.HidP_GetCaps.argtypes = [ctypes.c_void_p, ctypes.POINTER(HIDP_CAPS)]
    hid.HidP_GetCaps.restype = ctypes.c_long

    hid.HidP_GetValueCaps.argtypes = [
        ctypes.c_int,
        ctypes.POINTER(HIDP_VALUE_CAPS),
        ctypes.POINTER(wintypes.USHORT),
        ctypes.c_void_p,
    ]
    hid.HidP_GetValueCaps.restype = ctypes.c_long

    hid.HidD_FlushQueue.argtypes = [wintypes.HANDLE]
    hid.HidD_FlushQueue.restype = ctypes.c_ubyte

    hid.HidD_SetOutputReport.argtypes = [
        wintypes.HANDLE,
        ctypes.c_void_p,
        wintypes.ULONG,
    ]
    hid.HidD_SetOutputReport.restype = ctypes.c_ubyte

    return {
        "ctypes": ctypes,
        "wintypes": wintypes,
        "GUID": GUID,
        "SP_DEVICE_INTERFACE_DATA": SP_DEVICE_INTERFACE_DATA,
        "HIDD_ATTRIBUTES": HIDD_ATTRIBUTES,
        "HIDP_CAPS": HIDP_CAPS,
        "HIDP_VALUE_CAPS": HIDP_VALUE_CAPS,
        "OVERLAPPED": OVERLAPPED,
        "kernel32": kernel32,
        "setupapi": setupapi,
        "hid": hid,
    }


def _windows_collection_supports_battery(api, preparsed_data, caps) -> tuple[bool, bool]:
    """Return (supported, exact_report_id_match) for a Windows HID top-level collection."""
    if (
        caps.InputReportByteLength < REPORT_LENGTH
        or caps.OutputReportByteLength < REPORT_LENGTH
    ):
        return False, False

    ctypes = api["ctypes"]
    wintypes = api["wintypes"]
    hid = api["hid"]
    HIDP_VALUE_CAPS = api["HIDP_VALUE_CAPS"]
    HIDP_STATUS_SUCCESS = 0x00110000

    def has_report_id(report_type: int, count: int) -> bool:
        if count == 0:
            return False
        length = wintypes.USHORT(count)
        value_caps = (HIDP_VALUE_CAPS * count)()
        status = hid.HidP_GetValueCaps(
            report_type,
            value_caps,
            ctypes.byref(length),
            preparsed_data,
        )
        if status != HIDP_STATUS_SUCCESS:
            return False
        for index in range(length.value):
            if value_caps[index].ReportID == REPORT_ID:
                return True
        return False

    has_input = has_report_id(0, caps.NumberInputValueCaps)
    has_output = has_report_id(1, caps.NumberOutputValueCaps)
    if has_input and has_output:
        return True, True
    if has_input or has_output:
        return True, True

    if (
        caps.UsagePage >= 0xFF00
        and caps.InputReportByteLength == REPORT_LENGTH
        and caps.OutputReportByteLength == REPORT_LENGTH
    ):
        return True, False
    return False, False


def discover_windows_devices() -> list[HidDevice]:
    api = _windows_hid_api()
    ctypes = api["ctypes"]
    wintypes = api["wintypes"]
    kernel32 = api["kernel32"]
    setupapi = api["setupapi"]
    hid = api["hid"]

    DIGCF_PRESENT = 0x00000002
    DIGCF_DEVICEINTERFACE = 0x00000010
    FILE_SHARE_READ = 0x00000001
    FILE_SHARE_WRITE = 0x00000002
    OPEN_EXISTING = 3
    HIDP_STATUS_SUCCESS = 0x00110000
    INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
    DETAIL_CB_SIZE = 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 6

    hid_guid = api["GUID"]()
    hid.HidD_GetHidGuid(ctypes.byref(hid_guid))

    device_info = setupapi.SetupDiGetClassDevsW(
        ctypes.byref(hid_guid),
        None,
        None,
        DIGCF_PRESENT | DIGCF_DEVICEINTERFACE,
    )
    if not device_info or device_info == INVALID_HANDLE_VALUE:
        return []

    candidates: list[tuple[bool, bool, HidDevice]] = []
    try:
        index = 0
        interface_data = api["SP_DEVICE_INTERFACE_DATA"]()
        interface_data.cbSize = ctypes.sizeof(interface_data)
        while setupapi.SetupDiEnumDeviceInterfaces(
            device_info,
            None,
            ctypes.byref(hid_guid),
            index,
            ctypes.byref(interface_data),
        ):
            index += 1
            required_size = wintypes.DWORD(0)
            setupapi.SetupDiGetDeviceInterfaceDetailW(
                device_info,
                ctypes.byref(interface_data),
                None,
                0,
                ctypes.byref(required_size),
                None,
            )
            if required_size.value <= 4:
                continue

            detail_buffer = ctypes.create_string_buffer(required_size.value)
            struct.pack_into("<I", detail_buffer, 0, DETAIL_CB_SIZE)
            if not setupapi.SetupDiGetDeviceInterfaceDetailW(
                device_info,
                ctypes.byref(interface_data),
                detail_buffer,
                required_size.value,
                None,
                None,
            ):
                continue

            device_path = ctypes.wstring_at(ctypes.addressof(detail_buffer) + 4)
            if f"vid_{VENDOR_ID:04x}" not in device_path.lower():
                continue
            handle = kernel32.CreateFileW(
                device_path,
                0,
                FILE_SHARE_READ | FILE_SHARE_WRITE,
                None,
                OPEN_EXISTING,
                0,
                None,
            )
            if handle == INVALID_HANDLE_VALUE:
                continue
            try:
                attributes = api["HIDD_ATTRIBUTES"]()
                attributes.Size = ctypes.sizeof(attributes)
                if not hid.HidD_GetAttributes(handle, ctypes.byref(attributes)):
                    continue
                if (
                    attributes.VendorID != VENDOR_ID
                    or attributes.ProductID not in PRODUCT_MODES
                ):
                    continue

                preparsed_data = ctypes.c_void_p()
                if not hid.HidD_GetPreparsedData(handle, ctypes.byref(preparsed_data)):
                    continue
                try:
                    caps = api["HIDP_CAPS"]()
                    if hid.HidP_GetCaps(preparsed_data, ctypes.byref(caps)) != HIDP_STATUS_SUCCESS:
                        continue
                    supported, exact_match = _windows_collection_supports_battery(
                        api, preparsed_data, caps
                    )
                    if not supported:
                        continue
                    device = HidDevice(
                        Path(device_path),
                        PRODUCT_MODES[attributes.ProductID],
                        input_report_length=int(caps.InputReportByteLength),
                        output_report_length=int(caps.OutputReportByteLength),
                    )
                    candidates.append((device.mode != "wired", not exact_match, device))
                finally:
                    hid.HidD_FreePreparsedData(preparsed_data)
            finally:
                kernel32.CloseHandle(handle)
    finally:
        setupapi.SetupDiDestroyDeviceInfoList(device_info)

    candidates.sort(key=lambda item: (item[0], item[1]))
    return [item[2] for item in candidates]


def discover_devices() -> list[HidDevice]:
    if sys.platform == "win32":
        return discover_windows_devices()
    return discover_linux_devices()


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
    if configured_state_home:
        state_home = Path(configured_state_home)
    elif sys.platform == "win32":
        configured_local_app_data = os.environ.get("LOCALAPPDATA")
        state_home = (
            Path(configured_local_app_data)
            if configured_local_app_data
            else Path.home() / "AppData" / "Local"
        )
    else:
        state_home = Path.home() / ".local" / "state"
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
    temporary_path = path.with_suffix(f".{os.getpid()}.tmp")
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


def validate_response(
    response: bytes,
    command: int,
    *,
    allow_trailing_zeros: bool = False,
) -> bytes | None:
    if len(response) < 2 or response[0] != REPORT_ID or response[1] != command:
        return None
    if (
        allow_trailing_zeros
        and len(response) > REPORT_LENGTH
        and all(byte == 0 for byte in response[REPORT_LENGTH:])
    ):
        response = response[:REPORT_LENGTH]
    if len(response) != REPORT_LENGTH:
        raise ProtocolError(f"unexpected report length: {len(response)}")
    if response[2] != 0:
        raise ProtocolError(f"device returned status {response[2]}")
    if sum(response) & 0xFF != EXPECTED_CHECKSUM:
        raise ProtocolError("invalid response checksum")
    return response


def read_response(file_descriptor: int, command: int) -> bytes:
    deadline = time.monotonic() + RESPONSE_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        readable, _, _ = select.select(
            (file_descriptor,), (), (), deadline - time.monotonic()
        )
        if not readable:
            break
        response = os.read(file_descriptor, 64)
        validated = validate_response(response, command)
        if validated is not None:
            return validated
    raise TimeoutError(f"command {command} timed out")


def transact(file_descriptor: int, command: int) -> bytes:
    os.write(file_descriptor, make_report(command))
    return read_response(file_descriptor, command)


def _windows_write_report(api, handle, report: bytes, output_length: int) -> None:
    ctypes = api["ctypes"]
    wintypes = api["wintypes"]
    kernel32 = api["kernel32"]
    hid = api["hid"]

    ERROR_IO_PENDING = 997
    ERROR_INVALID_FUNCTION = 1
    ERROR_NOT_SUPPORTED = 50
    ERROR_INVALID_PARAMETER = 87
    WAIT_OBJECT_0 = 0

    padded_length = max(len(report), output_length)
    payload = report.ljust(padded_length, b"\x00")
    write_buffer = ctypes.create_string_buffer(payload, padded_length)
    bytes_written = wintypes.DWORD(0)

    event = kernel32.CreateEventW(None, True, False, None)
    if not event:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        overlapped = api["OVERLAPPED"]()
        overlapped.hEvent = event
        ok = kernel32.WriteFile(
            handle,
            write_buffer,
            padded_length,
            ctypes.byref(bytes_written),
            ctypes.byref(overlapped),
        )
        if ok:
            return
        error_code = ctypes.get_last_error()
        if error_code == ERROR_IO_PENDING:
            timeout_ms = max(1, int(RESPONSE_TIMEOUT_SECONDS * 1000))
            wait_result = kernel32.WaitForSingleObject(event, timeout_ms)
            if wait_result == WAIT_OBJECT_0:
                if not kernel32.GetOverlappedResult(
                    handle,
                    ctypes.byref(overlapped),
                    ctypes.byref(bytes_written),
                    False,
                ):
                    raise ctypes.WinError(ctypes.get_last_error())
                return
            kernel32.CancelIoEx(handle, ctypes.byref(overlapped))
            kernel32.GetOverlappedResult(
                handle,
                ctypes.byref(overlapped),
                ctypes.byref(bytes_written),
                True,
            )
            raise TimeoutError("HID write timed out")
        if error_code in (
            ERROR_INVALID_FUNCTION,
            ERROR_NOT_SUPPORTED,
            ERROR_INVALID_PARAMETER,
        ):
            if hid.HidD_SetOutputReport(handle, write_buffer, padded_length):
                return
        raise ctypes.WinError(error_code)
    finally:
        kernel32.CloseHandle(event)


def _windows_read_response(
    api,
    handle,
    command: int,
    input_length: int,
) -> bytes:
    ctypes = api["ctypes"]
    wintypes = api["wintypes"]
    kernel32 = api["kernel32"]

    ERROR_IO_PENDING = 997
    WAIT_OBJECT_0 = 0

    read_length = max(REPORT_LENGTH, input_length)
    read_buffer = ctypes.create_string_buffer(read_length)
    bytes_read = wintypes.DWORD(0)
    event = kernel32.CreateEventW(None, True, False, None)
    if not event:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        deadline = time.monotonic() + RESPONSE_TIMEOUT_SECONDS
        while time.monotonic() < deadline:
            kernel32.ResetEvent(event)
            overlapped = api["OVERLAPPED"]()
            overlapped.hEvent = event
            bytes_read.value = 0
            ok = kernel32.ReadFile(
                handle,
                read_buffer,
                read_length,
                ctypes.byref(bytes_read),
                ctypes.byref(overlapped),
            )
            if not ok:
                error_code = ctypes.get_last_error()
                if error_code != ERROR_IO_PENDING:
                    raise ctypes.WinError(error_code)
                remaining_ms = max(1, int((deadline - time.monotonic()) * 1000))
                wait_result = kernel32.WaitForSingleObject(event, remaining_ms)
                if wait_result != WAIT_OBJECT_0:
                    kernel32.CancelIoEx(handle, ctypes.byref(overlapped))
                    kernel32.GetOverlappedResult(
                        handle,
                        ctypes.byref(overlapped),
                        ctypes.byref(bytes_read),
                        True,
                    )
                    break
                if not kernel32.GetOverlappedResult(
                    handle,
                    ctypes.byref(overlapped),
                    ctypes.byref(bytes_read),
                    False,
                ):
                    raise ctypes.WinError(ctypes.get_last_error())

            response = read_buffer.raw[: bytes_read.value]
            validated = validate_response(
                response,
                command,
                allow_trailing_zeros=True,
            )
            if validated is not None:
                return validated
    finally:
        kernel32.CloseHandle(event)

    raise TimeoutError(f"command {command} timed out")


def _transact_windows(api, handle, device: HidDevice, command: int) -> bytes:
    _windows_write_report(
        api,
        handle,
        make_report(command),
        device.output_report_length,
    )
    return _windows_read_response(
        api,
        handle,
        command,
        device.input_report_length,
    )


def _exchange_reports_linux(device: HidDevice) -> tuple[bytes, bytes | None]:
    file_descriptor = os.open(device.path, os.O_RDWR | os.O_NONBLOCK)
    try:
        online_response = transact(file_descriptor, ONLINE_COMMAND)
        if online_response[6] != 1:
            return online_response, None
        battery_response = transact(file_descriptor, BATTERY_COMMAND)
        return online_response, battery_response
    finally:
        os.close(file_descriptor)


def _exchange_reports_windows(device: HidDevice) -> tuple[bytes, bytes | None]:
    api = _windows_hid_api()
    ctypes = api["ctypes"]
    kernel32 = api["kernel32"]
    hid = api["hid"]

    GENERIC_READ = 0x80000000
    GENERIC_WRITE = 0x40000000
    FILE_SHARE_READ = 0x00000001
    FILE_SHARE_WRITE = 0x00000002
    OPEN_EXISTING = 3
    FILE_FLAG_OVERLAPPED = 0x40000000
    ERROR_ACCESS_DENIED = 5
    INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

    device_path = str(device.path)
    handle = kernel32.CreateFileW(
        device_path,
        GENERIC_READ | GENERIC_WRITE,
        FILE_SHARE_READ | FILE_SHARE_WRITE,
        None,
        OPEN_EXISTING,
        FILE_FLAG_OVERLAPPED,
        None,
    )
    if handle == INVALID_HANDLE_VALUE:
        error_code = ctypes.get_last_error()
        if error_code == ERROR_ACCESS_DENIED:
            raise PermissionError(errno.EACCES, "Access is denied", device_path)
        raise ctypes.WinError(error_code)

    try:
        hid.HidD_FlushQueue(handle)
        online_response = _transact_windows(api, handle, device, ONLINE_COMMAND)
        if online_response[6] != 1:
            return online_response, None
        battery_response = _transact_windows(api, handle, device, BATTERY_COMMAND)
        return online_response, battery_response
    finally:
        kernel32.CloseHandle(handle)


def read_battery(device: HidDevice) -> dict[str, object]:
    if sys.platform == "win32":
        online_response, battery_response = _exchange_reports_windows(device)
    else:
        online_response, battery_response = _exchange_reports_linux(device)

    if battery_response is None:
        return cached_battery_result(
            device,
            state_file_path(),
            device_address(online_response),
        )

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

    first_error: Exception | None = None
    for device in devices:
        try:
            return read_battery(device)
        except (OSError, ProtocolError, TimeoutError) as error:
            if first_error is None:
                first_error = error
    assert first_error is not None
    raise first_error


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
