# DBus Initiative

**Status:** Proposed / deferred\
**Baseline:** ScreenFlux 0.4.0\
**Target release:** To be decided\
**Scope:** Architecture and integration plan; no implementation scheduled yet.

## 1. Motivation

ScreenFlux currently provides two frontends over a common core: the Profile
Manager and the Quick Switcher. The latter is launched on demand by KDE's
Meta+P shortcut. Subsequent invocations forward navigation requests to the
existing instance through a Qt local socket.

This works and remains the supported approach for 0.4.0. The initiative is
not intended to fix a broken switcher, but to explore a more idiomatic
desktop integration and establish a reusable interface for future clients.

KDE's own display switcher exposes a D-Bus service
(`org.kde.kscreen.osdService`) with a `showActionSelector` method. ScreenFlux
could adopt a similar communication pattern without depending on KDE's
private implementation or replacing KScreen as the display backend.

### Objectives

- Replace the Quick Switcher's custom activation transport with a versioned,
  user-session D-Bus interface, if the proof of concept is successful.
- Preserve the existing Meta+P interaction and safety guarantees.
- Avoid starting a new Python process for each navigation request when the
  service is already running.
- Allow future clients (scripts, desktop integrations or other frontends)
  to query ScreenFlux through a documented API.
- Continue launching on demand, without requiring a permanently running
  daemon.
- Keep the ScreenFlux core independent of Qt and D-Bus.

### Non-goals

- Reimplement KDE Display Configuration or replace `kscreen-doctor`.
- Redesign the Quick Switcher or change its established keyboard semantics.
- Add raw global keyboard capture, elevated privileges or an input-device
  listener.
- Enable unattended display changes or bypass confirmation and rollback.
- Change the profile storage schema merely to introduce D-Bus.
- Remove the existing working activation mechanism before validating its
  replacement.

## 2. Current and proposed architecture

### Current activation flow

```text
KDE global shortcut (Meta+P)
    |
    v
run --quick-switch
    |
    +-- No active session --> Quick Switcher
    |
    +-- Active session ----> QLocalSocket --> QLocalServer
                                                 |
                                                 v
                                           Next profile

Meta release --> selection validation --> shared switch transaction
             --> confirmation / rollback --> exit
```

The current implementation uses an instance lock and a local socket to
coordinate Quick Switcher invocations, with a shared lock preventing
concurrent use of the Profile Manager and Quick Switcher.

### Proposed activation flow

```text
KDE global shortcut (Meta+P)       Future clients
              |                         |
              +------------+------------+
                           v
                    D-Bus session bus
                           |
                   (activate if needed)
                           v
                   ScreenFlux service
                    /             \
         Quick Switcher       Read-only API
                    \             /
                     ScreenFlux Core
                       /         \
              Profile repository  KScreen backend
                                       |
                                 kscreen-doctor
```

The first activation starts the service if necessary and opens the picker.
Further requests reach the same process, without launching another
ScreenFlux Python instance. Local Qt keyboard/focus events continue to
drive the actual interaction and commit decision.

D-Bus is still IPC: it replaces the socket protocol, not the need for
inter-process communication.

## 3. Proposed D-Bus contract

The following names are provisional, subject to confirming the project's
public namespace and the Qt/PyQt proof of concept.

| Item | Proposed value |
| --- | --- |
| Bus | User session bus |
| Well-known service | `io.github.DatApplePy.ScreenFlux1` |
| Object path | `/io/github/DatApplePy/ScreenFlux1` |
| Interface | `io.github.DatApplePy.ScreenFlux1` |

The major interface version is part of the namespace, independently of
the application and profile schema versions.

### Methods

| Method | Proposed signature | Behavior |
| --- | --- | --- |
| `ActivateQuickSwitcher` | `() -> ()` | Open the picker if idle; advance once if a valid selection session is already active. |
| `ListProfiles` | `() -> as` | Return saved profile names; do not mutate display state. |
| `GetCurrentProfile` | `() -> s` | Return the matching saved profile name, or the reserved name `Current` when no saved profile matches. |
| `NextProfile` | `() -> ()` | Optional explicit navigation; valid only within an active selection session. |
| `PreviousProfile` | `() -> ()` | Optional reverse navigation; same restrictions as above. |
| `ApplyProfile` | TBD | Deferred automation API; requires a separate interactive confirmation and lifecycle design. |

A successful method reply acknowledges handling of a request; it does not
mean that a new display configuration was applied or confirmed. No method
should interpret a D-Bus request as a synthetic Meta release.

Read-only queries should report storage or backend errors rather than
silently returning an empty list or a misleading current profile. They
must use fresh snapshots where relevant and must not interfere with an
ongoing display transaction.

### Errors and signals

Define explicit errors for busy transactions, invalid selection state,
missing profiles and backend failures. Repeated shortcut activations during
confirmation should be harmless and must not start another transaction.

Potential future signals: selection opened/closed, profile selection
changed, and switch transaction finished (confirmed, cancelled, failed or
rolled back). Signals are optional beyond the initial migration and are
only delivered while the service exists; clients must not assume a
persistent event stream from an on-demand service.

The exact wire signatures, error names and reply behavior must be tested
using PyQt6.QtDBus before publishing the interface as stable.

## 4. Implementation design

### Keep the core isolated

Reuse the existing components rather than implementing a second switching
pipeline:

- `core/profile_manager.py`
- `core/quick_selection.py`
- `core/switch_transaction.py`
- `gui/quick_switcher.py`
- `backends/kscreen.py`
- `integrations/instance_lock.py`

Add a Qt D-Bus adapter under `screenflux/integrations/`, composed from the
application entry point. The adapter owns the bus connection, exported
objects and request routing. It invokes existing core and GUI operations
on the Qt event loop. Business rules, profile matching, validation,
confirmation and rollback remain in the existing layers.

Investigate `QDBusConnection.sessionBus()`, service/object registration
and `QDBusAbstractAdaptor` (or an equivalent explicitly exported QObject
interface supported by PyQt6). Export only the intended methods/signals.

### Lifecycle and concurrency

1. An activation request reaches the service through the session bus.
2. If necessary, the bus starts the registered service executable.
3. The service registers its well-known name and exported object.
4. The first accepted activation acquires the shared interaction lock and
   opens the Quick Switcher; subsequent valid activations cycle selection.
5. Meta release commits only an intentionally changed selection;
   focus loss or an invalid/missing release cancels it.
6. Keep the process and lock alive throughout application, confirmation
   and any required rollback.
7. Release the interaction lock at the end of the session. Exit immediately
   or after a short experimentally chosen idle grace period.

D-Bus name ownership prevents duplicate owners of the service name, but
does not by itself prevent concurrent Profile Manager operations. Retain
the shared lock across both frontends. An idle service must not monopolize
that lock. Define a single owner for each selection/transaction even
during the migration when both activation transports exist.

Handle registration and startup failures explicitly. An alternative
socket launch may only be attempted if the original activation has
definitively not been accepted; retrying an ambiguous request could cycle
twice or start an unintended session.

Do not stop the service while a transaction is unresolved or rely on an
idle timer as a substitute for the existing confirmation timeout.

### KDE and Wayland integration

Keep keyboard shortcut ownership with KDE. For the proof of concept, use
an explicit command shortcut calling the proposed D-Bus method, for example:

```fish
busctl --user call io.github.DatApplePy.ScreenFlux1 \
    /io/github/DatApplePy/ScreenFlux1 \
    io.github.DatApplePy.ScreenFlux1 ActivateQuickSwitcher
```

This is an illustrative future command, not a working 0.4.0 command.
KDE's existing shortcut should only be changed manually for testing.

Investigate D-Bus activation using a session service file and an installed
service entry point. A systemd user unit is an optional packaging approach,
not an initial requirement. Confirm the activation environment contains
the correct Wayland/Qt/session variables. Do not edit KDE's packaged
service or shortcut files.

D-Bus method calls do not carry the full physical keyboard state or
guarantee Wayland focus. Measure actual activation timing, focus,
Meta release delivery and fast-tap behavior on Plasma. In particular,
D-Bus alone cannot distinguish held-P repetition from distinct shortcut
presses or guarantee that a released modifier is observed.

### Safety and trust

- Scope the service to the current user's session bus; require no root
  privileges, system-bus registration or network listener.
- Do not treat same-user session-bus access as a security boundary.
- Validate method arguments and use known profile names rather than
  accepting arbitrary shell commands or raw KScreen arguments.
- Do not provide a public mutating API until its user-consent and
  transaction semantics are explicitly designed.
- Preserve topology/mode checks, stale-state detection, readback and the
  existing 15-second confirmation/rollback mechanism.
- Retain the existing limitation that process/compositor failure can
  prevent rollback; D-Bus does not provide an external rollback watchdog.

## 5. Delivery milestones

| Stage | Deliverable | Exit condition |
| --- | --- | --- |
| A — Proof of concept | Isolated demo D-Bus service with activation, logging and a read-only query | Qt bindings, name ownership, activation and live Wayland focus verified. |
| B — Adapter | Route D-Bus activation to the existing Quick Switcher; share its selection and transaction logic | All existing regression tests pass; no parallel sessions or duplicate commits. |
| C — User testing | Opt-in D-Bus shortcut, isolated demo mode, real Plasma tests and timing comparison | Reliable behavior at least comparable to the current socket path. |
| D — Packaging | Optional session activation files, documented install/uninstall and troubleshooting | On-demand startup and clean exit verified; no changes to packaged KDE files. |
| E — API stabilization | Document and version the read-only interface; review whether to retire socket transport | Compatibility and migration decision based on measured results. |
| F — Future automation | Evaluate interactive external profile application and lifecycle signals | Separate design approval and safety tests before exposing mutation. |

Stages A–C are experimental. Retain the 0.4.0 socket implementation as the
default until the replacement passes the acceptance criteria. No release
number or migration deadline is assigned in this proposal.

## 6. Verification plan

### Automated tests

- Preserve the full existing core, backend, persistence and GUI test suite.
- Run integration tests in an isolated session bus (e.g. `dbus-run-session`)
  using simulated displays and temporary profile storage.
- Test first and subsequent activation, single ownership, invalid calls,
  disconnected clients and failed service startup.
- Check requests while the manager is open, while another selection is
  active and while a confirmation/rollback is pending.
- Verify no write when returning to the starting profile, on cancellation
  or on read-only API calls.
- Exercise shutdown, idle lifecycle, reacquisition of the shared lock and
  repeated cycles.
- Ensure the demo uses a separate bus name, lock and storage from the
  real service.

### Live Plasma Wayland tests

| Scenario | Expected result |
| --- | --- |
| First Meta+P, then release on original profile | No display write; picker closes. |
| Repeated Meta+P with Meta held | One step per accepted activation; wrap around correctly. |
| Meta+Shift+P where delivered | Reverse navigation remains available. |
| P held continuously | Observe KDE's activation repeat behavior; no assumed semantics. |
| Release Meta on a different profile | Exactly one validated apply, followed by confirmation. |
| Very fast tap or release before focus | No unintended apply or stuck picker. |
| Escape if delivered, or focus loss | Cancel without applying. |
| Reject or let confirmation expire | Rollback attempted and result reported. |
| Disconnect/reconnect display during selection | Revalidate; cancel an invalid/stale switch. |
| Profile Manager already open | No competing display transaction. |
| Idle service, then open manager | Manager can obtain shared lock. |
| Repeated activation during confirmation | No second transaction. |

Compare cold and warm activation latency, navigation latency, dropped or
duplicated requests, idle memory/process lifetime and focus/release
behavior against the existing local-socket implementation. Use logs and
`busctl --user monitor` for debugging. Do not set performance targets
until a baseline has been measured.

### Acceptance criteria

- The existing Meta+P workflow remains intact, including safe cancellation,
  confirmation and rollback.
- No concurrent mutations or duplicated transactions through either
  frontend or activation transport.
- On-demand launch and exit work without a mandatory persistent daemon.
- The profile format and current display backend remain unchanged.
- The service interface is explicitly scoped, documented and tested.
- The D-Bus path offers a demonstrable integration or maintenance benefit;
  otherwise retain the current working IPC implementation.

## 7. Open decisions

- Final service/interface namespace and public API naming.
- PyQt6.QtDBus export strategy and packaging dependencies.
- Whether an idle grace period improves the experience enough to justify
  keeping the process alive briefly.
- How activation behaves when an existing picker is losing focus or
  receiving keyboard events simultaneously with a bus request.
- Whether the socket path is ultimately removed or retained as an explicit
  compatibility option.
- Whether external automation warrants a separate interactive apply API.

## References

- [D-Bus specification](https://dbus.freedesktop.org/doc/dbus-specification.html)
  — bus names, messages, activation and security model.
- [Qt 6 QDBusConnection](https://doc.qt.io/qt-6/qdbusconnection.html)
  — session-bus connection and service/object registration.
- [Qt 6 QDBusAbstractAdaptor](https://doc.qt.io/qt-6/qdbusabstractadaptor.html)
  — interface export mechanism to investigate.
- Installed KDE shortcut definition:
  `/usr/share/kglobalaccel/org.kde.kscreen.desktop` — local precedent
  for D-Bus-based activation; not evidence of KDE's internal key handling.
