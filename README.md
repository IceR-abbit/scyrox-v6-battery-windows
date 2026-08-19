# Scyrox V6 Battery for Plasma 6

A compact KDE Plasma 6 panel widget for the Scyrox V6 mouse. It reads the
mouse's HID battery report directly and supports both wired and 8K dongle
connections.

## Features

- Automatically detects wired (`3554:f5f6`) and wireless (`3554:f5f7`) modes.
- Shows the percentage inside an iPhone-style horizontal battery capsule.
- Uses a green fill and lightning indicator while the mouse is charging.
- Uses the voltage curve from Scyrox S-Center for a finer-grained estimate.
- Keeps one smoothed display value across wired and wireless mode changes.
- Keeps showing the last successful level while the wireless mouse is asleep.
- Requires no daemon and no third-party Python packages.

The display value moves by at most one percentage point every ten seconds. The
state is stored under `$XDG_STATE_HOME/scyrox-v6-battery/`, or
`~/.local/state/scyrox-v6-battery/` when `XDG_STATE_HOME` is unset. State older
than 30 minutes is discarded.

## Requirements

- KDE Plasma 6
- Python 3.10 or newer
- User read/write access to the Scyrox HID interfaces

## Installation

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

Run the protocol and smoothing unit tests with:

```bash
python -m unittest discover -s tests -v
```

Query the connected mouse directly with:

```bash
python contents/scripts/scyrox_battery.py
```

The script emits one JSON object containing the smoothed display level, raw
firmware level, voltage-derived target, charging state, voltage, and connection
mode.

## License

MIT
