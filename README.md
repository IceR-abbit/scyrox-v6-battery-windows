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
- On Windows: native DPI-aware system tray icon, **taskbar-docked wide battery block** (auto-hides in fullscreen games/videos), optional draggable floating capsule, Light/Dark theme support, and optional launch at startup.

The display value moves by at most one percentage point every ten seconds. State older
than 30 minutes is discarded. State files are stored under:

- **Linux**: `$XDG_STATE_HOME/scyrox-v6-battery/` (or `~/.local/state/scyrox-v6-battery/` when unset)
- **Windows**: `%LOCALAPPDATA%\scyrox-v6-battery\` (or `$XDG_STATE_HOME/scyrox-v6-battery/` if explicitly set)

## Windows (10 / 11)

### Requirements

- Windows 10 or Windows 11
- Python 3.10 or newer (standard library only, no `pip install` required)
- No extra driver or administrator privileges needed

### Installation & Launch

#### Option 1: Create native Windows shortcuts (recommended)

Run the PowerShell script once to generate standard `.lnk` shortcuts in the
**Start Menu** and on the **Desktop** pointing directly to `pythonw.exe` (no
console window and no VBScript required):

```powershell
.\windows\install_shortcuts.ps1
```

Useful options:

```powershell
# Create shortcuts and launch the tray app immediately:
.\windows\install_shortcuts.ps1 -Launch

# Dock the wide battery capsule directly onto the Windows taskbar by default:
.\windows\install_shortcuts.ps1 -Taskbar -Launch

# Launch with the free-floating desktop capsule visible by default:
.\windows\install_shortcuts.ps1 -Floating -Launch

# Create only the Start Menu shortcut (skip Desktop):
.\windows\install_shortcuts.ps1 -NoDesktop

# Remove previously created shortcuts:
.\windows\install_shortcuts.ps1 -Uninstall
```

> If PowerShell blocks script execution due to execution policy, run:
>
> ```powershell
> powershell -ExecutionPolicy Bypass -File .\windows\install_shortcuts.ps1 -Launch
> ```

After creating the shortcuts, you can launch **Scyrox V6 Battery** anytime from
the Start Menu search or the Desktop shortcut without a terminal window.

#### Option 2: Launch directly from terminal

```powershell
# Background launch in the system tray (no console window):
pythonw .\windows\scyrox_tray.py

# Background launch with the wide battery block docked on the Windows taskbar:
pythonw .\windows\scyrox_tray.py --taskbar

# Background launch with the free-floating desktop battery capsule enabled:
pythonw .\windows\scyrox_tray.py --floating

# Custom polling interval (in seconds, default 10):
pythonw .\windows\scyrox_tray.py --interval 15
```

You can also detach cleanly from PowerShell with `Start-Process`:

```powershell
Start-Process pythonw -ArgumentList 'windows\scyrox_tray.py --taskbar'
```

### Controls

- **Tray icon left-click**: refresh battery immediately
- **Tray icon double-click**: toggle the taskbar-docked battery block (or hide active capsule)
- **Tray icon or capsule right-click**: view detailed telemetry (connection mode, voltage, raw & estimated level, charging status), refresh, toggle **嵌入任务栏显示** (taskbar-docked wide block), toggle **显示桌面悬浮胶囊** (free-floating desktop pill), toggle always-on-top, toggle start with Windows, or exit
- **Taskbar-docked capsule**: sits natively beside the system tray with a Windows 11 hover highlight, automatically hides during fullscreen apps/games or when the taskbar auto-hides, is **position-locked by default** (hold `Shift` + drag or uncheck **锁定任务栏位置** in the menu to slide it along the safe area left of the tray with magnetic snapping to the tray/left edge), and clicks to refresh
- **Floating capsule**: drag anywhere on screen (position is remembered across restarts); click to refresh

### Start with Windows

Toggle **开机自动启动** in the tray context menu, or manage startup registration
(`HKCU\Software\Microsoft\Windows\CurrentVersion\Run`, pointing directly to
`pythonw.exe`) via PowerShell:

```powershell
.\windows\manage_autostart.ps1 -Enable
.\windows\manage_autostart.ps1 -Status
.\windows\manage_autostart.ps1 -Disable
```

> If PowerShell blocks script execution, prefix with
> `powershell -ExecutionPolicy Bypass -File .\windows\manage_autostart.ps1 -Enable`.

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
