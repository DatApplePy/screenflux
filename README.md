# ScreenFlux 0.6.0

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
  active saved profile. An omitted display that is disconnected or currently
  disabled does not prevent recognition of an otherwise matching profile.
  Missing required displays or unexpected
  active displays prevent a match. When multiple saved profiles match, the
  last explicitly applied matching profile takes precedence over list order.
  If no saved profile matches, Current is shown first.
- By default only saved profiles compatible with the connected display topology
  are listed, in their saved Profile Manager order. Settings can reveal
  incompatible profiles as unavailable rows, but they are never included in
  the navigation ring. Extra connected displays do not prevent applicability:
  an omitted active display will be disabled when switching. Other hardware
  capabilities and mode availability are validated on application.
- The Quick Switcher uses the same profile theme icons and fallback as the
  Profile Manager. The Active checkmark stays on the initial profile while the
  native selection highlight moves during navigation. Active display counts
  describe each saved snapshot, not the current hardware state. Settings can
  hide counts or keyboard hints for a compact list. Long names are elided and
  long lists scroll to keep the highlighted row visible.
- Keep Meta held and press P to cycle forward, or Shift+P to cycle backward.
  KDE's global shortcut may launch another process; that process forwards the
  activation to the existing selection session over a user-local socket.
- Release Meta to apply the selected profile, only if different from the starting
  selection. Returning to the starting selection performs no write. Selecting a
  different profile with an equivalent live configuration records its identity
  without a display write or confirmation dialog.
- Confirm a changed display configuration within the configured timeout (15 seconds
  by default), or it is rolled back, just as in the Profile Manager. Confirmation
  can be disabled in Settings; detected application failures still trigger rollback.
  A detected external state change before application
  cancels the switch (including a changed physical topology during selection).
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

### Diagnostics and logging

Choose the minimum log level in **Settings → Diagnostics**. The saved
level applies immediately to the running Profile Manager and is read on
the next Quick Switcher invocation. It does not change confirmation,
rollback, error dialogs or profiles.

| Level | What is included |
|---|---|
| DEBUG | Shortcut navigation/focus, KScreen commands, timings, readback and exception traces, plus all higher levels |
| INFO (default) | Profile modifications, switch results, confirmation and rollback outcomes, plus warnings and errors |
| WARNING | Recoverable operational problems, including failed application attempts that trigger rollback |
| ERROR | Failed operations and rollback failures |

The Profile Manager and Quick Switcher write to stderr and separate
session-local rotating log files (1 MiB rotation threshold, two backups).
The demo manager logs to stderr only; the demo picker has its own file.
If the file cannot be opened, the program continues with stderr diagnostics.
Use the following commands in fish (the runtime directory normally belongs
to the current login session; without XDG_RUNTIME_DIR, ScreenFlux uses
`/tmp/screenflux-<uid>`):

```fish
tail -n 100 "$XDG_RUNTIME_DIR/screenflux-manager.log"
tail -n 100 "$XDG_RUNTIME_DIR/screenflux-quick.log"
tail -n 100 "$XDG_RUNTIME_DIR/screenflux-quick-demo.log"
```

For one-off diagnostics, override the saved level without modifying settings:

```sh
./run --log-level DEBUG
./run --quick-switch --demo --log-level DEBUG
./run --list --log-level DEBUG
./run --diagnose --log-level DEBUG
```

The override remains in effect for the entire invocation, even after saving
Settings. The CLI's normal read-only output stays on stdout; diagnostics go
to stderr. Invalid settings are never overwritten or bypassed for switching:
only diagnostic verbosity falls back to INFO (or the explicit CLI override).
Normal cancellation/rejection is not an error. When application fails,
the UI distinguishes successful restoration from a critical rollback failure.

Logs are local, not uploaded. Debug logs can contain profile names/UUIDs,
connector names, file paths and KScreen command arguments. Review them before
sharing. Raw KScreen output is only requested explicitly with `--diagnose`
(the backend does not automatically dump complete output snapshots into logs).

The previous read-only experiment (`run --shortcut-probe`) is also retained.
Its log is `$XDG_RUNTIME_DIR/screenflux-shortcut-probe.log`.
Live KDE Wayland focus, global shortcuts and IPC behavior require manual
regression testing; simulated unit tests cannot establish them.

## Using profiles

- **Current** shows the actual configuration from KDE and is neither applicable nor deletable. No profiles are generated.
- **Display Configuration** opens `kcmshell6 kcm_kscreen` asynchronously. ScreenFlux's entire window is disabled while the subprocess runs. Apply changes in KDE, then close it. Current is refreshed automatically; no save dialog appears.
- **Save Current** queries the live configuration again and creates a new named profile. Names are unique regardless of case. To replace a saved snapshot, use **Update from Current** instead.
- Each saved profile has an overflow menu (three dots, right-click or Shift+F10): **Rename** (case-only changes are allowed), **Update from Current** (captures live configuration after confirmation without changing the displays), **Change icon** (curated theme icons or Default), **Edit description** (optional text shown in the tooltip), **Export** (single-profile JSON file), and **Delete profile** (with confirmation). The profile UUID and list position are preserved when editing a profile.
- Drag a saved profile to reorder it, or select it and use Ctrl+Up / Ctrl+Down. Current remains pinned at the top. The saved order is shared with the Quick Switcher. Selection, opening a menu and reordering do not apply a profile; use Enter, double-click or Apply profile to apply.
- The Profile Manager uses a Qt model/view list with theme icons (fallback if unavailable) and a separate active-profile indicator.
- **Layout** previews the selected snapshot's own mode, rotation, scale and position. Mirrored displays are displayed separately and labeled.
- **Properties** shows every recorded output of the selected configuration: only required active displays in a saved profile, and all connected displays (including disabled ones) in Current. The live connection label is separate from the recorded values. Unknown values are displayed as Not recorded; captured unsupported capabilities are distinguished.
- **Diff** compares a saved profile against a fresh Current read when opened or when another saved profile is selected. Refresh also updates the comparison. Differences are grouped by output and classified as Changed, Unavailable / unknown or Informational (e.g. recorded-only properties). Select a row to see its explanation; informational differences can be hidden. Mode comparison uses current mode characteristics rather than assuming mode IDs are persistent. This is a read-only comparison, not a guarantee of applicability; final application still validates the live configuration.
- **Apply profile** changes the active configuration using a single KScreen command and reads it back. If confirmation is enabled, confirm within the configured timeout (default 15 seconds) or ScreenFlux attempts rollback. Detected application failures and readback mismatches trigger rollback regardless of confirmation.
- The demo cannot launch the real configurator. All demo changes are simulated.

## Import and export

Use **Export…** in a saved profile's overflow menu to save one profile as
`<name>.screenflux.json`. Use **Import profile…** below the profile list to
select the file, review its display count, choose its name and confirm.
Import appends the profile to the list and selects it; it never applies
a display configuration. Current cannot be exported or imported.

- An unused UUID is preserved. If the UUID already exists, the dialog
  explicitly offers **Import copy**, which generates a new UUID. Existing
  profiles are never overwritten by import.
- Name conflicts are case-insensitive, and the name must be changed before
  import can proceed. Cancelling leaves storage and selection unchanged.
- The exchange format is independent of the local repository schema:

```json
{
  "format": "screenflux-profile",
  "version": 2,
  "profile": { "...": "complete saved profile record" }
}
```

  Version 2 contains only the required active displays, with their identities,
  exact modes and refresh rates, optional properties and capabilities, plus
  the profile UUID, icon and description. Membership implies activation; no
  per-display enabled flag is written. Version 1 exports are validated and
  converted on import without modifying the source file. The local schema is 3.
  The example above is illustrative, not an importable profile.
- Import rejects invalid or unsupported exchange files, including malformed
  types, duplicate JSON keys, invalid modes, rotations, property values,
  duplicate display keys and invalid active mirror dependencies.
  Limits: 1 MiB per file, 64 displays, bounded numeric values.
  A different hardware topology is allowed; live applicability is checked
  separately by the existing switching workflow.
- Export uses an atomic same-directory temporary file; replacing an existing
  file requires explicit confirmation. New files are published without
  overwriting by using a hard link (a filesystem supporting hard links is
  required for this operation). The local profile repository and application state file are protected
  from export.
- Exchange files are plain JSON, not encrypted. They may include monitor
  identifiers, user-supplied descriptions and local ICC profile paths.
  ICC files themselves are not embedded. Review a file before sharing it.

## Snapshot and apply behavior

The backend merges the text (`-o`) and JSON (`-j`) reads. It compares common topology, activation, geometry, mode IDs and properties before accepting a snapshot, retrying one inconsistent pair. UUIDs come from the text read; full-precision refresh rates come from JSON. Duplicate display modes remain separate. Mode IDs are resolved against current mode characteristics; ambiguous modes without a compatible ID are rejected, rather than silently selecting a different mode.

### Desired activation state

A profile specifies the displays that should be active. A connected display
not recorded in the profile is implicitly disabled; an already inactive
one requires no action. The profile only requires its enabled displays to be
connected, and at least one display must be enabled.

| Live state / Saved state | Required (present) | Omitted |
| --- | --- | --- |
| Active | No-op | Disable |
| Inactive | Enable | No-op |
| Disconnected | Error | No-op |

This decision table is shared by applicability, active-profile matching,
Diff, command generation and readback. Diff reports an omitted active output
as a pending disable; omitted inactive or disconnected outputs need no action
and produce no difference. Matching still compares active display properties.
Current and rollback snapshots retain explicit enabled/disabled states and the
full connected topology; they are not saved profiles.

A topology change during Quick Switcher selection or between capturing the
transaction and applying it cancels the switch. Readback checks the actual
pre-apply connected set, not the profile's saved set. Rollback restores the
captured configuration, but refuses to disable newly connected outputs that
were absent from the backup. A previously disabled display may be unplugged
without preventing rollback.

### Recorded configuration

Current captures each connected output, including disabled ones. Saving or updating a profile projects that snapshot onto its active outputs only. The saved fields include priority, mode, position, scale, rotation, mirror source UUID, and supported optional properties:

- Overscan, VRR policy, RGB range, HDR, WCG
- SDR and HDR ICC profile paths and color profile sources
- Color power preference, brightness, dimming, DDC/CI, max BPC
- EDR policy, sharpness, automatic brightness/rotation, adaptive backlight modulation
- SDR brightness and gamut, HDR brightness overrides when reported

Missing/unsupported values are represented by `null`, distinct from false, zero or automatic; the captured supported/unsupported capability lists retain the available capability information. Brightness and other percentage fields are limited by the CLI's integer-percent setters. Auto-brightness controls brightness when enabled. ICC paths refer to existing files; profiles do not copy those files.

The application restores active output settings and disables connected outputs omitted from a saved profile. Inactive outputs' properties and priorities are not persisted in profiles or forced while disabled, since KDE may retain or recompute them on enable. Full transient rollback snapshots still capture those properties. Custom mode definitions and followPreferredMode are recorded, not recreated or changed; configure them in KDE if needed. The CLI may hide HDR-only values when HDR is off, so rollback cannot guarantee restoration of hidden values if those were changed while enabling HDR. Hardware capability and priority behavior require live testing, especially HDR/mirroring. A failed readback is treated as an application error.

## Storage

Profiles live in `${XDG_CONFIG_HOME:-$HOME/.config}/screenflux/profiles.json`. If the file does not exist, ScreenFlux starts without saved profiles. Version 0.6.0 uses `schema_version: 3`, with a persistent UUID, optional icon and description per saved profile. Current remains virtual and has no saved ID. Profile order is the order of the JSON array.

Valid schema-1 and schema-2 stores are upgraded atomically on first load. Schema 1 receives UUIDs; existing schema-2 UUIDs, names, order, metadata and active settings are preserved. Disabled records and the explicit enabled flag are removed from the stored profiles. The original file is copied byte-for-byte to `profiles.json.pre-v3.bak` before replacement. An existing differing backup blocks migration until it is moved aside. The existing ScreenFlux path is unchanged; unversioned configurations and the former ScreenSwitch path are not supported. Invalid files (including conflicting case-insensitive profile names, malformed nested display fields, duplicate JSON keys or non-finite numbers) are not overwritten. Local and exported profiles share intrinsic data validation. Older releases cannot read schema 3; retain the backup if a downgrade is needed. Writes use uniquely named private temporary files, flush the file data, and atomically replace the store. A failed write does not update the in-memory collection.

### Last applied profile

The adjacent `state.json` stores only `last_applied_profile_id` (a saved UUID or
`null`). It is separate from the profile repository and never exported with a
profile. Both frontends update it after a successful commit (Keep or automatic commit
with confirmation disabled), or an explicitly selected profile whose
configuration already matches the live state. Reverted,
failed and cancelled selections do not update it. Selecting an equivalent
profile does not perform a display write or show a confirmation countdown.

The matcher prefers this UUID only if the corresponding saved profile still
matches the actual display configuration. Otherwise it falls back to the first
matching saved profile, or Current if none matches. Renaming and reordering do
not affect the preference; deleting its profile clears it. Simply creating,
updating or importing a profile does not make it the last applied profile.

The file is created lazily and written atomically with private permissions.
Missing, invalid or unknown state does not prevent display matching or profile
management; a stale UUID that no longer exists in the repository is cleared; an invalid state is reported and repaired on the next successful
explicit apply. A failed state write is reported without reverting an accepted
display configuration. The in-memory preference remains usable until exit and
a subsequent explicit apply can retry the write. Demo mode stores the preference
only in memory. The state file format is independent of the profile schema and exchange format.

### Settings

Open **Settings** in the Profile Manager to edit user preferences. The separate
`settings.json` file in the same configuration directory has schema version 1;
missing files use defaults. **Save** persists changes, **Cancel** discards them,
and **Restore Defaults** changes the draft until saved.

- **Require confirmation after applying a profile** is on by default. Both
  frontends use the saved preference and a confirmation timeout of 5–30 seconds
  (default 15). The countdown uses elapsed monotonic time.
- Disabling confirmation commits a successfully applied and verified change
  immediately. Rollback on detected application/verification failures is still
  mandatory. There is no timed rollback if the software cannot detect an
  unusable display despite successful verification.
- Invalid settings files are protected from overwrite. A profile switch is
  refused until the settings are corrected or moved; a missing file restores
  the default confirmation policy.
- **Quick Switcher** preferences control display counts, keyboard hints and
  whether incompatible profiles are visible (disabled and skipped during cycling).
  They are read when opening a new picker session. Invalid settings prevent
  the picker from opening.
- Demo settings are kept in memory and never modify the live configuration.
  The Quick Switcher demo starts with default settings.

## Internal architecture

The Profile Manager and Quick Switcher share `core/switch_transaction.py` and
`ProfileManager.prepare_switch()`. The activation decision table, display value
constraints, mode resolution and property comparison live in `models/` and are
used by both backend application and read-only comparison/validation. Shared
strict JSON decoding and atomic private-file publication live in `storage.py`;
profile, application-state and exchange formats retain their individual
validation and overwrite policies.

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
│                                # OutputSettings, Setting, Profile, DisplaySnapshot
├── backends/
│   ├── kscreen_parser.py         # text + JSON parsing and consistency checking
│   ├── kscreen_command.py        # mode resolution, CLI encoding and readback
│   ├── kscreen.py                # subprocess adapter
│   └── demo.py                   # simulated displays
├── services/                    # capture, apply/rollback, preview, diff, exchange
├── repositories/                # versioned JSON persistence
└── gui/                         # manager, quick switcher, preview, confirmation
    ├── profiles/               # list model, item delegate and list view
    ├── dialogs/                # profile editing dialogs
    └── panels/                 # read-only Properties and Diff
```

Tests include a 105-mode fixture based on the provided real text and JSON dumps, simulated display changes, profile persistence, semantic profile differences, validated profile exchange, and GUI workflow.

### Theme and scaling checks

ScreenFlux uses the system Qt style, palette, font and theme icons rather
than its own light/dark theme. The preview uses matching palette foreground
and background roles, with a 5% tint of AlternateBase toward white or black
whichever better distinguishes secondary displays from Base. Long headings,
small preview labels and each display's details line are elided without
altering the saved profile. Full headings and preview details remain available
in tooltips and accessibility descriptions.

Widget and icon dimensions are logical Qt pixels. Qt handles device-pixel
scaling; ScreenFlux does not multiply widget sizes or saved display geometry
by the device pixel ratio.

The offscreen GUI tests cover 10, 16 and 22 point fonts, light and dark
palettes, long profile names, and label fitting. Run the full suite at
different scale factors in separate processes, for example:

```sh
QT_QPA_PLATFORM=offscreen QT_SCALE_FACTOR=1.25 python3 -m unittest discover -s tests
```

Offscreen tests do not replace manual checks in a real KDE Wayland session:
check Breeze Light/Dark, fractional and mixed-output scaling, keyboard focus,
the icon picker, preview and confirmation dialog. In v0.6.0 the Quick Switcher
retains compositor-controlled placement. Configurable placement research is
deferred to the native C++ migration; the experiments are archived on the
`experiment/wayland-placement` branch.

## Limitations

For the v0.6.0 release verification and migration notes, see
[Release Review 0.6.0](docs/Release%20Review%200.6.0.md). The Python line is
paused at this release while the separate `cpp` branch explores a native
implementation.

The Breeze `computer-laptop` icon may produce two Qt SVG warnings on first
rendering in certain sizes or states. This is a known theme-rendering issue;
see [Breeze SVG warning](docs/Breeze%20SVG%20Warning.md) for reproduction.
No icon or Qt warning is suppressed.

Two independent CLI reads cannot provide an atomic external snapshot, even with consistency checks. Other applications and hotplug events can still change state during application. Rollback requires the process, compositor and relevant hardware to remain available. No external watchdog is installed. Do not remove the KDE Display Configuration tool.
