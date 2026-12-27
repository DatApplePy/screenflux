# Breeze SVG warning — computer-laptop

**Status:** Investigated; deferred, non-blocking for ScreenFlux v0.5.0.\
**Observed:** 2026-12-26, CachyOS / KDE Plasma Wayland.

## Symptom

Qt emits the same two warnings when rendering a laptop theme icon:

```text
qt.svg: Invalid path data; path truncated.
qt.svg: Invalid path data; path truncated.
```

In a fresh ScreenFlux process, the project owner observed a pair of warnings
on each of these first occurrences:

1. Opening **Change icon**.
2. Selecting the **Laptop** (`computer-laptop`) icon.
3. Saving that icon and displaying it in the profile list.

Repeating these interactions in the same process does not emit the warnings
again. A saved laptop icon may also emit warnings when first displayed at
startup.

## Environment

| Package | Observed version |
| --- | --- |
| breeze-icons | 6.33.0-1.1 |
| qt6-svg | 6.12.1-1.1 |
| python-pyqt6 | 6.12.1-2 |

Qt version: 6.12.1; Qt widget style: Breeze.

## Minimal reproduction (independent of ScreenFlux)

Run in a graphical session (fish-compatible):

```fish
python3 -c '
from PyQt6.QtWidgets import QApplication
from PyQt6.QtSvg import QSvgRenderer

app = QApplication([])
renderer = QSvgRenderer(
    "/usr/share/icons/breeze/devices/64/computer-laptop.svg"
)
print("Valid SVG:", renderer.isValid())
'
```

Direct rendering produced two identical warnings for each of:

- `/usr/share/icons/breeze/devices/64/computer-laptop.svg`
- `/usr/share/icons/breeze-dark/devices/64/computer-laptop.svg`

The files are supplied by the Breeze icon package. The warning indicates
that Qt truncated path data; `isValid()` alone does not establish that
every path was rendered correctly. The exact offending SVG path tokens
and whether this is an SVG asset defect or a Qt parser defect have not
been isolated.

## Diagnostic results

- The isolated `QStyle.StandardPixmap.SP_ComputerIcon` fallback test in
  the user's Breeze session produced no warnings.
- Direct decoding of the available Breeze/Breeze Dark variants of
  `video-display`, `computer`, `applications-development`,
  `input-gaming`, and `preferences-desktop-display` produced no warnings.
- Rendering all curated profile icons offscreen with explicit Breeze and
  Breeze Dark theme search paths produced warnings only for
  `computer-laptop`.
- First-use behavior is consistent with Qt caching rasterized icons
  separately for sizes and modes (e.g. Normal and Selected). This is a
  working explanation, not a traced Qt cache implementation.

## Impact and decision

The warnings concern theme icon rendering, not the profile repository,
KScreen commands or the display switching transaction. No functional
failure was observed during the reported interactions.

Keep the laptop icon available, do not suppress Qt SVG warnings, and do
not modify installed icon files. No ScreenFlux workaround is planned at
this stage. The same shared icon resolver can be used by both frontends.

## Possible upstream follow-up

When convenient, file an upstream report against Breeze Icons with the
minimal reproduction, package versions, affected SVG paths and the
expected result (the icon renders without truncated paths or warnings).
If needed, compare the affected SVG with the upstream asset and isolate
the malformed or misinterpreted path to distinguish an asset issue from a
Qt SVG parser issue. No upstream report has been filed as part of this
investigation.
