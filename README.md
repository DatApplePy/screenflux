# ScreenSwitch 0.3.0

A KDE Plasma Wayland display profile manager and switcher. KDE Display Configuration remains the editor; ScreenSwitch saves and reapplies snapshots with `kscreen-doctor`. No root access, no changes to KDE files.

## Run on CachyOS / Arch

Prerequisites: KDE Plasma 6, `kscreen`, `kcmshell6`, and Python with Qt bindings (`python-pyqt6`).

```fish
./run --demo      # safe simulated three-monitor setup
./run --list      # query real outputs without changing them
./run --diagnose  # inspect both KScreen CLI outputs
./run            # real application
```

## Set Meta+P

1. Open System Settings → Keyboard → Shortcuts.
2. Clear the existing **Switch Display** / **Display Configuration** Meta+P shortcut.
3. Add a command shortcut using the absolute path to the project's `run` executable.
4. Assign Meta+P. The application does not modify global KDE shortcuts.

## Using profiles

- **Current** shows the actual configuration from KDE and is neither applicable nor deletable. No profiles are generated.
- **Display Configuration** opens `kcmshell6 kcm_kscreen` asynchronously. ScreenSwitch's entire window is disabled while the subprocess runs. Apply changes in KDE, then close it. Current is refreshed automatically; no save dialog appears.
- **Save Current** queries the live configuration again and saves it under a name.
- **Delete profile** removes only user-created profiles after confirmation.
- Select a saved profile to preview its own mode, rotation, scale and position. Mirrored displays are displayed separately and labeled.
- **Apply profile** changes the active configuration using a single KScreen command and reads it back. Confirm within 15 seconds or ScreenSwitch attempts rollback. Rejection, timeout or a detected mismatch also triggers rollback.
- The demo cannot launch the real configurator. All demo changes are simulated.

## Snapshot and apply behavior

The backend merges the text (`-o`) and JSON (`-j`) reads. It compares common topology, activation, geometry, mode IDs and properties before accepting a snapshot, retrying one inconsistent pair. UUIDs come from the text read; full-precision refresh rates come from JSON. Duplicate display modes remain separate. Mode IDs are resolved against current mode characteristics; ambiguous modes without a compatible ID are rejected, rather than silently selecting a different mode.

Each connected output is captured, including disabled ones. The saved fields include activation, priority, mode, position, scale, rotation, mirror source UUID, and supported optional properties:

- Overscan, VRR policy, RGB range, HDR, WCG
- SDR and HDR ICC profile paths and color profile sources
- Color power preference, brightness, dimming, DDC/CI, max BPC
- EDR policy, sharpness, automatic brightness/rotation, adaptive backlight modulation
- SDR brightness and gamut, HDR brightness overrides when reported

Missing/unsupported values are represented by `null`, distinct from false, zero or automatic; the captured supported/unsupported capability lists retain the available capability information. Brightness and other percentage fields are limited by the CLI's integer-percent setters. Auto-brightness controls brightness when enabled. ICC paths refer to existing files; profiles do not copy those files.

The application restores active output settings and the enabled/disabled states. Inactive outputs' other properties and priorities are recorded but are not forced while disabled, since KDE may retain or recompute them on enable. Custom mode definitions and followPreferredMode are recorded, not recreated or changed; configure them in KDE if needed. The CLI may hide HDR-only values when HDR is off, so rollback cannot guarantee restoration of hidden values if those were changed while enabling HDR. Hardware capability and priority behavior require live testing, especially HDR/mirroring. A failed readback is treated as an application error.

## Storage

Profiles live in `${XDG_CONFIG_HOME:-$HOME/.config}/screenswitch/profiles.json` with `schema_version: 1`. No migration of old saved profiles is provided. An old preferences-only file with an empty profiles list is accepted and replaced on the next explicit save. Nonempty old, corrupt or unknown-schema files are protected; if needed, rename that file manually before starting ScreenSwitch. Writes use temporary files and atomic replacement.

## Development

```sh
python3 -m unittest discover -s tests -v
QT_QPA_PLATFORM=offscreen python3 -m screenswitch --demo --list
```

```text
screenswitch/
├── app.py                       # composition root and CLI
├── models/                      # Output, DisplayMode, OutputCapabilities,
│                                # OutputSettings, Setting, Profile
├── backends/
│   ├── kscreen_parser.py         # text + JSON parsing and consistency checking
│   ├── kscreen_command.py        # mode resolution, CLI encoding and readback
│   ├── kscreen.py                # subprocess adapter
│   └── demo.py                   # simulated displays
├── services/                    # capture, apply/rollback orchestration, preview
├── repositories/                # versioned JSON persistence
└── gui/                         # Qt window, preview, confirm, configurator launcher
```

Tests include a 105-mode fixture based on the provided real text and JSON dumps, simulated display changes, profile persistence, and GUI workflow.

## Limitations

Two independent CLI reads cannot provide an atomic external snapshot, even with consistency checks. Other applications and hotplug events can still change state during application. Rollback requires the process, compositor and relevant hardware to remain available. No external watchdog is installed. Do not remove the KDE Display Configuration tool.
