# ScreenFlux 0.4.0

A KDE Plasma Wayland display profile manager and switcher. KDE Display Configuration remains the editor; ScreenFlux saves and reapplies snapshots with `kscreen-doctor`. No root access, no changes to KDE files.

## Run on CachyOS / Arch

Prerequisites: KDE Plasma 6, `kscreen`, `kcmshell6`, and Python with Qt bindings (`python-pyqt6`).

```fish
./run --demo      # safe simulated three-monitor setup
./run --list      # query real outputs without changing them
./run --diagnose  # inspect both KScreen CLI outputs
./run            # Profile Manager
./run --quick-switch        # keyboard-driven profile picker
./run --quick-switch --demo # simulated picker, no real display or profile changes
```

## Set Meta+P

1. Open System Settings → Keyboard → Shortcuts.
2. Clear the existing **Switch Display** / **Display Configuration** Meta+P shortcut.
3. Add a command shortcut using the absolute path to the project's `run` executable followed by `--quick-switch`.
4. Assign Meta+P. The application does not modify global KDE shortcuts.

## Quick Switcher

- Hold Meta and press P to open the profile list, initially highlighting the
  active saved profile. If no saved profile matches, Current is shown first.
- Only saved profiles compatible with the connected display topology are listed.
  Other hardware capabilities and mode availability are validated on application.
- Keep Meta held and press P to cycle forward, or Shift+P to cycle backward.
  KDE's global shortcut may launch another process; that process forwards the
  activation to the existing selection session over a user-local socket.
- Release Meta to apply the selected profile, only if different from the starting
  selection. Returning to the starting selection performs no write.
- Confirm the new configuration within 15 seconds or it is rolled back, just as
  in the Profile Manager. A detected external state change before application
  cancels the switch.
- Escape (if delivered by KDE) and focus loss cancel the selection. KDE's
  Meta+Esc shortcut may instead open another application, which also cancels
  via focus loss. No shortcut assignments are changed automatically.
- If Meta is already released at window activation, or a release event is missed,
  the selection is cancelled rather than applying a profile. No fixed timeout
  limits a normally focused selection while Meta remains held.
- The Profile Manager and Quick Switcher are mutually exclusive for their entire
  lifetime, including the KDE configurator and confirmation/rollback. Close the
  manager before using the Quick Switcher. Concurrent shortcuts during a
  confirmation are ignored.

The current implementation starts on demand and exits when the interaction
finishes; there is no resident service to install. Very fast or repeated
shortcuts before activation may be ignored. Local Qt auto-repeat is ignored;
global shortcut invocations delivered by KDE cannot distinguish held-P repeat
from a new press and each accepted invocation advances the list.

For safe live testing, temporarily bind Meta+P to `run --quick-switch --demo`
with the absolute executable path. The four demo profiles are simulated, and
neither real displays nor saved profiles are touched. Invoking the switcher
from a terminal without Meta held closes it on activation.

The log can be inspected with:

```fish
tail -n 100 "$XDG_RUNTIME_DIR/screenflux-quick.log"
tail -n 100 "$XDG_RUNTIME_DIR/screenflux-quick-demo.log"
```

The previous read-only experiment (`run --shortcut-probe`) is also retained.
Its log is `$XDG_RUNTIME_DIR/screenflux-shortcut-probe.log`.
The actual 0.4.0 popup, KDE focus and IPC behavior still require live Wayland
testing; simulated unit tests cannot establish them.

## Using profiles

- **Current** shows the actual configuration from KDE and is neither applicable nor deletable. No profiles are generated.
- **Display Configuration** opens `kcmshell6 kcm_kscreen` asynchronously. ScreenFlux's entire window is disabled while the subprocess runs. Apply changes in KDE, then close it. Current is refreshed automatically; no save dialog appears.
- **Save Current** queries the live configuration again and saves it under a name.
- **Delete profile** removes only user-created profiles after confirmation.
- Select a saved profile to preview its own mode, rotation, scale and position. Mirrored displays are displayed separately and labeled.
- **Apply profile** changes the active configuration using a single KScreen command and reads it back. Confirm within 15 seconds or ScreenFlux attempts rollback. Rejection, timeout or a detected mismatch also triggers rollback.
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

Profiles live in `${XDG_CONFIG_HOME:-$HOME/.config}/screenflux/profiles.json` with `schema_version: 1`. If the file does not exist, ScreenFlux starts without saved profiles. Only the current schema is supported; corrupt files and files with a missing or unsupported schema version are not overwritten. If needed, back up and rename an incompatible file manually before starting ScreenFlux. Writes use temporary files and atomic replacement.

## Development

```sh
python3 -m unittest discover -s tests -v
QT_QPA_PLATFORM=offscreen python3 -m screenflux --demo --list
```

```text
screenflux/
├── app.py                       # composition root and CLI
├── core/                        # Qt-free profile orchestration and matching
│   ├── profile_manager.py
│   ├── profile_matcher.py
│   ├── quick_selection.py       # single-use selection state machine
│   └── switch_transaction.py     # apply, confirm, rollback
├── integrations/               # shared lock and Quick Switcher IPC launcher
├── shortcut_probe.py            # isolated keyboard/focus experiment
├── models/                      # Output, DisplayMode, OutputCapabilities,
│                                # OutputSettings, Setting, Profile
├── backends/
│   ├── kscreen_parser.py         # text + JSON parsing and consistency checking
│   ├── kscreen_command.py        # mode resolution, CLI encoding and readback
│   ├── kscreen.py                # subprocess adapter
│   └── demo.py                   # simulated displays
├── services/                    # capture, apply/rollback orchestration, preview
├── repositories/                # versioned JSON persistence
└── gui/                         # manager, quick switcher, preview, confirmation
```

Tests include a 105-mode fixture based on the provided real text and JSON dumps, simulated display changes, profile persistence, and GUI workflow.

## Limitations

Two independent CLI reads cannot provide an atomic external snapshot, even with consistency checks. Other applications and hotplug events can still change state during application. Rollback requires the process, compositor and relevant hardware to remain available. No external watchdog is installed. Do not remove the KDE Display Configuration tool.
