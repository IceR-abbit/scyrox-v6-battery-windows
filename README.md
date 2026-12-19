# Scyrox V6 Battery (Plasma 6 & Windows)

A compact battery indicator for the Scyrox V6 mouse on **KDE Plasma 6 (Linux)**
and **Windows 10/11**. It reads the mouse's HID battery report directly and
supports both wired and 8K dongle connections.

## Features

- Automatically detects wired (`3554:f5f6`) and wireless (`3554:f5f7`) modes.
- Shows the percentage inside an iPhone-style horizontal battery capsule.
- Uses a green fill and lightning indicator while the mouse is charging, and red at `<= 15%`.
- Uses the voltage curve from Scyrox S-Center for a finer-grained estimate.
- Keeps one smoothed display value across wired and wireless mode changes.
- Keeps showing the last successful level while the wireless mouse is asleep.
- Requires no daemon and no third-party Python packages on either Linux or Windows.
- On Windows: native DPI-aware system tray icon, optional draggable floating battery capsule, Light/Dark taskbar & app theme support, and optional launch at startup.

The display value moves by at most one percentage point every ten seconds. State older
than 30 minutes is discarded. State files are stored under:

- **Linux**: `$XDG_STATE_HOME/scyrox-v6-battery/` (or `~/.local/state/scyrox-v6-battery/` when unset)
- **Windows**: `%LOCALAPPDATA%\scyrox-v6-battery\` (or `$XDG_STATE_HOME/scyrox-v6-battery/` if explicitly set)

## Windows (10 / 11)

### Requirements

- Windows 10 or Windows 11
- Python 3.10 or newer (standard library only, no `pip install` required)
- No extra driver or administrator privileges needed

### Usage

Double-click one of the included silent launchers (no console window):

- `windows\start_tray.vbs` — start in the system tray (uses your saved floating capsule preference)
- `windows\start_floating.vbs` — start in the system tray with the desktop floating capsule visible

Or launch directly from PowerShell / Terminal:

```powershell
pythonw windows\scyrox_tray.py
# Or with the floating capsule enabled:
pythonw windows\scyrox_tray.py --floating
```

### Controls

- **Tray icon left-click**: refresh battery immediately
- **Tray icon double-click**: show / hide the desktop floating battery capsule
- **Tray icon or floating capsule right-click**: view detailed telemetry (connection mode, voltage, raw & estimated level, charging status), refresh, toggle floating capsule, toggle always-on-top, toggle start with Windows, or exit
- **Floating capsule**: drag to move (position is remembered across restarts); click to refresh

### Start with Windows

Toggle **开机自动启动** in the tray context menu, or manage it via PowerShell:

```powershell
.\windows\manage_autostart.ps1 -Enable
.\windows\manage_autostart.ps1 -Status
.\windows\manage_autostart.ps1 -Disable
```

## Linux (KDE Plasma 6)

### Requirements

- KDE Plasma 6
- Python 3.10 or newer
- User read/write access to the Scyrox HID interfaces

### Installation

Clone the repository into Plasma's per-user plasmoid directory:

```bash
git clone https://github.com/mikezom/scyrox-v6-battery-plasmoid.git \
  ~/.local/share/plasma/plasmoids/com.mikezom.scyroxbattery
```

Install the included udev rule as root, then reconnect the mouse or dongle:

```bash
sudo install -Dm644 udev/70-scyrox-v6.rules \
  /etc/udev/rules.d/70-scyrox-v6.rules
sudo udevadm control --reload
```

Add **Scyrox V6 Battery** to a panel from Plasma's widget explorer. Log out and
back in if the widget does not appear immediately.

## Testing

Run the cross-platform protocol, smoothing, and Windows UI/renderer unit tests with:

```bash
python -m unittest discover -s tests -v
```

On Windows, you can also run the headless GDI+ renderer smoke test:

```powershell
python windows\scyrox_tray.py --smoke-test
```

Query the connected mouse directly on Linux or Windows with:

```bash
python contents/scripts/scyrox_battery.py
```

The script emits one JSON object containing the smoothed display level, raw
firmware level, voltage-derived target, charging state, voltage, and connection
mode.

## License

MIT
