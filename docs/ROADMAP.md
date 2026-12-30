# ScreenFlux Roadmap — v1.0.0

**Baseline:** v0.4.0\
**Status:** Python v0.6.0 closed; future milestones paused pending C++ migration\
**Last updated:** 2026-12-30

## Vision

ScreenFlux is a lightweight display profile manager and keyboard-driven
profile switcher for KDE Plasma on Wayland. KDE Display Configuration remains
the editor; ScreenFlux captures, organizes, compares and safely restores
display configurations.

Version 1.0.0 should be suitable for everyday use by people who have never
cloned the source repository. Reliability, simplicity and integration matter
more than the number of features.

## Milestones

| Version | Theme | Status |
| --- | --- | --- |
| v0.4.0 | Quick Switcher and shared Core | Committed to main |
| v0.5.0 | Profile Management | Released |
| v0.6.0 | Desktop Experience | Released; final Python baseline for C++ migration |
| v0.7.0 | Hardware Awareness | Paused pending native migration |
| v0.8.0 | D-Bus & Automation | Paused; conditional / experimental |
| v0.9.0 | Release Preparation | Paused pending native migration |
| v1.0.0 | Stable Release | Target |

Versions are planning milestones, not deadlines or promises. Features may
move between releases after testing. Patch releases can fix defects at any
point. In particular, a failed D-Bus experiment must not delay v1.0.0.

Each milestone is complete when its required tasks and acceptance criteria
are met. Optional items may be deferred with a documented decision; a
completed milestone does not require every optional feature.

## Native migration decision (2026-12-30)

The owner approved closing Python development at v0.6.0 with its completed
desktop-experience phases, excluding configurable popup placement. The
tested Python release remains the reference implementation and fallback.
The isolated Qt placement probe, KWin script experiment and LayerShellQt
feasibility notes are preserved on `experiment/wayland-placement`
(commit `e911270`), not included in the release's runtime.

A separate `cpp` branch starts at the v0.6.0 release. C++ is an
experimental replacement, not yet the primary implementation. Preserve
feature parity, profile/exchange formats, safety guarantees and keyboard
workflow before promoting it to the main development direction. The
remaining roadmap versions are provisional until that decision.

## v0.4.0 — Quick Switcher and shared Core

**Baseline commit:** `cb93fc5` (main)

- [x] Profile Manager and read-only Current snapshot.
- [x] Capture and restore per-display settings through KScreen.
- [x] Profile-specific layout previews.
- [x] Shared, Qt-independent profile and switch transaction logic.
- [x] On-demand Quick Switcher with Meta+P cycling.
- [x] Local socket IPC and mutual exclusion between frontends.
- [x] Configuration validation, confirmation and rollback.
- [x] Removal of legacy configuration compatibility.
- [x] Demo mode and 81 passing automated tests at the baseline.
- [x] Initial real-session Meta+P tests by the project owner.

The baseline is committed; this roadmap does not imply a public release or
a completed hardware compatibility matrix.

## v0.5.0 — Profile Management

**Goal:** Make saved profiles easy to organize and understand without
turning ScreenFlux into a separate display configuration editor.

### Required

- [x] **Stable profile identity:** Assign a UUID to every saved profile and
  preserve it through rename, update, reordering and metadata changes.
  Current has no persistent UUID. Upgrade the existing v0.4.0 schema-1
  file once to schema 2 without restoring legacy ScreenSwitch support.
- [x] **Profile list model/view:** Replace the manager's convenience list
  with a QListView, QAbstractListModel and custom QStyledItemDelegate.
  Pin Current; expose a per-profile overflow menu with Rename, Update
  from Current, Change icon, Export and Delete. Separate menu activation
  from profile application and provide keyboard access.
- [x] **Profile icons:** Store optional theme icon names, show them in both
  frontends, and provide a curated picker with a reliable fallback.
- [x] **Rename Profile:** Change only the name of a saved profile; preserve
  its configuration and list position. Reject empty, duplicate or reserved
  names (case-insensitive uniqueness).
- [x] **Profile ordering:** Allow drag-and-drop ordering of saved profiles
  and persist the order. The Quick Switcher uses that same order after
  filtering unavailable profiles. Current remains fixed at the top of
  the Profile Manager and is not persisted.
- [x] **Update Profile:** Explicitly replace a selected saved profile with
  a fresh Current snapshot after confirmation. Preserve its name, order and
  any metadata. Keep Save Current for creating profiles; clarify existing
  overwrite behavior so there is no accidental replacement. Save Current
  creates only new profiles; Update from Current is the replacement path.
- [x] **Profile properties:** Read-only per-output details from the saved
  snapshot, including connected/disabled displays, mode, refresh rate,
  priority, rotation, scale, geometry and supported optional properties.
  Unknown or unsupported values must not be presented as false or zero.
- [x] **Profile Diff:** Compare a fresh Current snapshot with the selected
  profile. Group changes by display, distinguish changed settings from
  unknown/unavailable values, and explain settings that are recorded but
  cannot currently be applied.
- [x] **Import/export:** Export a saved profile to versioned JSON and
  validate imported files before adding anything to storage. Import never
  applies a display configuration. Resolve name conflicts explicitly and
  leave the repository unchanged on failed validation.

### Optional

- [x] Profile description metadata and editing UI.
- [x] Use hover details or a compact summary where useful rather than
  crowding the existing list.

### Acceptance criteria

- Existing valid v0.4.0 profiles are upgraded atomically to schema 2;
  UUIDs survive restarts. No support for pre-v0.4.0 legacy files. Older
  releases cannot read schema 2, so back up before upgrading.
- Saved order survives restart and is honored by both frontends.
- Rename, reorder, update and import are non-destructive on failure.
- The preview and properties always represent the selected profile, not
  the live configuration.
- The diff reflects meaningful configuration changes, not volatile mode
  IDs or unsupported properties; it performs no display writes.
- All existing and new tests pass, including persistence and GUI workflows.

### Implementation phases

- [x] Phase 1 — Core and data model: persistent UUIDs, schema upgrade,
  case-insensitive names, create/rename/update/reorder/metadata/delete,
  atomic persistence, unit tests (93 passing). At this stage the existing UI
  created profiles only; the update action was added in Phase 3.
- [x] Phase 2 — Profile list model/view, selection and drag-and-drop:
  pinned Current, theme icons with fallback, active-profile indicator,
  reordered UUIDs persisted through Core, keyboard reordering, overflow
  menu with existing Delete action, selection retained on model refresh,
  offscreen render and 105 passing automated tests. Live Wayland drag and
  desktop theme verification remain part of the manual release checks.
- [x] Phase 3 — Per-profile actions, icon picker and metadata editing:
  UUID-targeted rename with inline Core validation, explicit fresh Current
  replacement, curated theme icon picker with default/reset and unknown-name
  preservation, description editing, and 116 passing automated tests.
  Import/export is still Phase 5, Quick Switcher icons are Phase 6.
- [x] Phase 4 — Read-only Properties and Profile Diff: three-tab manager
  view, per-output recorded properties with explicit unknown/unsupported
  values, semantic Qt-independent comparison with a fresh Current read,
  grouped differences and reasons, informational filter, offscreen render
  and 136 passing automated tests. The diff is read-only and not a substitute
  for final application validation; real hardware testing remains outstanding.
- [x] Phase 5 — Validated single-profile import/export: independent version-1
  JSON exchange envelope, complete snapshots, strict offline validation and
  size limits, explicit case-insensitive name collision handling, preserved
  UUID or explicitly imported copy, non-destructive import, atomic export
  with overwrite confirmation and repository protection. Real KScreen
  fixture roundtrip, offscreen GUI render and 156 passing automated tests.
  Real Wayland file-dialog testing remains outstanding.
- [x] Phase 6 — Quick Switcher icon and ordering integration: shared theme
  icon resolver and fallback, demo profile icons, compact 24px icons,
  existing initial-selection marker and keyboard lifecycle preserved.
  Regression tests verify repository order after restart and compatibility
  filtering, initial selection, cycling and missing-icon fallback. Offscreen
  render and 159 passing automated tests. Live Meta+P testing remains
  outstanding. Known non-blocking theme warning documented in
  [Breeze SVG warning](Breeze%20SVG%20Warning.md).
- [x] Phase 7 — Regression verification, live testing and release review:
  automated review complete (210 tests), shared local/import snapshot
  validation, atomic private temp files, PowerDevil capability regression,
  version 0.5.0 offline wheel and demo CLI smoke test. Owner found a
  disabled-output hotplug matching regression; fixed active recognition
  and Quick Switcher initial selection. Shared desired-activation decision table
  now treats omitted connected displays as implicitly disabled across
  applicability, matching, Diff and application, while preserving transaction
  topology/rollback checks. Equivalent profiles now prefer the last explicitly
  accepted matching UUID via separate atomic application state; both frontends
  share the selection transaction and avoid display writes for equivalent
  configurations. Owner confirmed the equivalent-profile workflow live. Targeted
  pre-release refactoring consolidated atomic storage, domain comparison rules
  and transaction preparation; rebuilt wheel and final automated suite passed.
  Owner authorized the v0.5.0 release on 2026-12-27. A separate post-refactor
  live smoke test was not reported; the remaining manual checks and limitations
  are recorded in [Release Review 0.5.0](Release%20Review%200.5.0.md).

## v0.6.0 — Desktop Experience

**Goal:** Refine the user experience while keeping the established
keyboard workflow and on-demand process lifecycle.

### Required

- [x] Visually distinguish the active profile from the highlighted profile
  in the Quick Switcher.
- [x] Add a compact display count and other genuinely useful profile
  metadata to the picker; preserve a simple list and fast navigation.
- [x] Improve theme palette integration, text fitting and accessible labels;
  validate light/dark palettes, large fonts and fractional/HiDPI scale factors
  with offscreen GUI tests.
- [ ] Verify actual Breeze light/dark themes, mixed per-output Wayland scaling
  and keyboard accessibility manually (remaining hardware matrix deferred;
  owner approved release scope without claiming full coverage).
- [x] Add a separate versioned user settings store (`settings.json`), with
  validated defaults, atomic writes and protection against invalid existing files.
- [x] Add a settings UI (modal editor, Save/Cancel/Restore Defaults, and error handling).
- [x] Make user confirmation optional, enabled by default, with a configurable
  timeout of 5–30 seconds (default 15). Keep verification and automatic rollback
  on detected application failures mandatory, independent of confirmation.
- [x] Improve error messages and make logging levels configurable: shared
  stderr/file logging, bounded rotation, runtime level changes, per-invocation
  override, backend and transaction diagnostics, consistent rollback failures.
- [x] Verify logging from the real KDE session and the Settings UI manually.
- [x] Separate active-only saved profiles from full Current and rollback
  snapshots; migrate local schema 1/2 to 3 with an original-file backup and
  support importing exchange version 1 into version 2.
- [x] Verify profile migration, matching, switching and rollback on real hardware.
### Deferred from v0.6.0 (owner decision)

- Configurable popup placement (primary, active or cursor display): preserve
  compositor-controlled placement. Native Qt requests failed real-session
  tests; one-shot KWin movement succeeded; LayerShellQt attached-property
  configuration succeeded offscreen. The next actual placement experiment
  belongs to native migration. Research remains on
  `experiment/wayland-placement`.

### Optional

- [x] User-selectable profile icons (already implemented in v0.5.0).
- [ ] Error notifications where available without a permanent background
  service.
- [x] Configurable visibility of incompatible profiles; they must never
  become selectable solely because they are visible.

### Implementation order

1. Settings model and repository.
2. Settings UI.
3. Configurable, optional confirmation.
4. Quick Switcher presentation.
5. KDE theme, HiDPI and fractional scaling.
6. Logging and error handling.
   - Inserted refactor: active-only profiles and full transient snapshots.
7. Wayland placement research (archived; excluded from release).
8. Integration tests, review and release. See
   [Release Review 0.6.0](Release%20Review%200.6.0.md).

Future automation may extend the confirmation preference to On / Manual Only /
Off. Until automation exists, use a boolean and avoid speculative automation
interfaces.

### Acceptance criteria

- Preserve Meta+P activation, cycling and commit-on-Meta-release behavior;
  do not introduce a second interaction mode by default.
- Quick taps, focus loss and repeated activations do not produce unintended
  profile application or a stuck picker.
- A valid default configuration works with no settings file.
- User settings survive restart; invalid settings are handled explicitly
  without overwriting settings or profile data.
- Disabling confirmation bypasses the dialog and its timeout, but never
  bypasses verification or rollback on a detected failure. Explain that
  undetected visibility issues cannot trigger timed rollback without confirmation.
- Real Wayland tests complement automated GUI tests.

## v0.7.0 — Hardware Awareness

**Goal:** Explain whether a profile can be applied and handle changing
hardware topology without risking display availability.

### Required

- [ ] Replace or augment boolean compatibility checks with structured
  results (missing display, unavailable mode/refresh rate, unsupported
  setting, invalid priority or replication dependency).
- [ ] Show compatibility reasons in the Profile Manager and use the same
  validation logic for Quick Switcher filtering and final application.
- [ ] Investigate compositor/backend notifications or bounded polling to
  refresh Current and compatibility while the manager is open.
- [ ] Debounce hotplug changes and suspend automatic refresh during
  Display Configuration and switch/rollback transactions.
- [ ] Revalidate against fresh hardware state immediately before applying.
- [ ] Improve coverage for disabled outputs, mirroring, priorities,
  portrait orientation, mixed refresh rates, HDR and VRR.

### Optional / research

- [ ] Evaluate stable hardware identity across connector changes. Prefer
  explicit user mapping if two displays cannot be distinguished
  unambiguously.
- [ ] Evaluate profiles that tolerate additional disconnected/connected
  displays only after defining the desired behavior and safety rules.

### Acceptance criteria

- A missing display or unsupported mode has an understandable explanation.
- Topology changes do not silently remap displays or trigger automatic
  profile application.
- Hotplug during selection or confirmation is safely handled and stale
  plans cannot be committed.
- No mandatory resident process is required for hardware awareness.
- Any unsupported hardware scenario is documented rather than claimed as
  supported.

## v0.8.0 — D-Bus & Automation

**Goal:** Evaluate desktop-native activation and external integrations
without destabilizing the working local socket IPC.

**Detailed plan:** [DBus Initiative](DBus%20Initiative.md)

### Conditional milestones

- [ ] Build an isolated, simulated D-Bus proof of concept.
- [ ] Validate on-demand service activation, name ownership, focus,
  keyboard event delivery and process lifetime on Plasma Wayland.
- [ ] Compare cold/warm launch latency and navigation reliability with
  the existing socket implementation.
- [ ] Integrate a D-Bus adapter only if the experiment provides a clear
  benefit; reuse the shared Core and frontend lock.
- [ ] Document and version the read-only interface if published.
- [ ] Evaluate optional session service packaging and uninstall behavior.

### CLI and automation candidates

These may be useful independently of D-Bus; exact CLI syntax is provisional.

- [ ] List saved profiles and report the current matching profile.
- [ ] Export/import validated profiles from the command line.
- [ ] Support interactive profile application through the shared
  confirmation and rollback workflow, if feasible.
- [ ] Research launching games or applications with a temporary display
  profile and subsequently restoring the previous configuration.

Unattended mutation and game-launcher automation require a separate
approved safety and lifecycle design. They are not release prerequisites.

### Decision gate

- [ ] Record measured results and select D-Bus, the existing socket path,
  or an explicitly supported alternative.

D-Bus is **not required** for v1.0.0. If the experiment fails or is deferred,
keep the functioning implementation and move on to release preparation.
No system-bus service, elevated privileges or unrestricted apply API.

## v0.9.0 — Release Preparation

**Goal:** Make ScreenFlux reliable, easy to install, and ready for public
distribution.

### Reliability and recovery

- [ ] Audit every profile application/rejection/error path, including
  readback mismatches, timeouts, concurrent requests and partial rollback
  failures.
- [ ] Design and evaluate a separate crash-recovery mechanism or watchdog
  able to attempt rollback if the UI process terminates unexpectedly
  during an unresolved transaction.
- [ ] Define transaction ownership, durable recovery data and cleanup
  across process failure; prevent stale recovery from overwriting newer
  display changes.
- [ ] Validate any recovery mechanism with simulated failures before real
  display testing. Document limitations when the compositor or hardware
  is unavailable.
- [ ] Provide actionable error messages and recovery instructions.

### Diagnostics and quality

- [ ] Provide exportable diagnostics covering application version, session,
  KDE/KScreen/Qt versions, hardware/configuration, backend failures and
  transaction results.
- [ ] Redact or allow review of personal paths, display identifiers and
  sensitive log content before sharing.
- [ ] Set up repeatable CI with automated tests and a suitable linting and
  type-checking baseline (e.g. Ruff and Mypy/Pyright).
- [ ] Maintain a manual Wayland regression checklist and record supported
  environments, including multi-monitor, three-output, hotplug,
  mixed-scale, portrait, HDR/VRR and mirroring scenarios as available.
- [ ] Define and document the supported profile/settings schema and future
  migration policy before declaring it stable.

### Distribution and documentation

- [ ] Select and add a license; verify distribution terms for dependencies.
- [ ] Create an original application icon and desktop entry.
- [ ] Provide an installable command and document dependencies; remove
  the need for repository-specific absolute executable paths.
- [ ] Prepare an Arch Linux PKGBUILD; test installation, upgrade and
  uninstall on a clean environment before submitting to the AUR.
- [ ] Choose a public repository and issue reporting workflow.
- [ ] Add a changelog, contribution guidelines and issue templates.
- [ ] Document setup, Meta+P shortcut assignment, demos, supported hardware,
  known limitations and troubleshooting.
- [ ] Run a release candidate and fix release-blocking defects.

### Optional

- [ ] Publish an additional development package (e.g. `screenflux-git`).
- [ ] English/Hungarian localization and a structure for additional
  translations.
- [ ] Additional Linux distribution packaging after Arch support is stable.

### Acceptance criteria

- Installation is reproducible and does not modify packaged KDE files.
- Automated checks pass and documented live-session smoke tests pass.
- A failed profile apply has a clear recovery path.
- Crash-recovery results and remaining limitations are explicitly reviewed;
  unacceptable display-loss risks block release.
- Diagnostic output is useful for reporting issues and safe to review.
- A clean install can create, switch and remove profiles without source
  checkout or developer setup.

## v1.0.0 — Stable Release

**Goal:** Publish a dependable, documented release, not an arbitrary number
of features.

### Release checklist

- [ ] Profile management and the Quick Switcher are stable.
- [ ] Compatibility and configuration changes are understandable.
- [ ] Confirmation, rollback, failure handling and crash-recovery risks
  meet the documented release criteria.
- [ ] Supported environments and known limitations are documented.
- [ ] Profile/settings formats and any public API are versioned and
  documented.
- [ ] All release-blocking defects are resolved.
- [ ] Tests, CI and manual regression checks pass.
- [ ] Install, upgrade and uninstall procedures are verified.
- [ ] License, release notes and public distribution artifacts are ready.
- [ ] Create the release commit and annotated tag; publish release and
  package with the project owner's approval.

The 1.0 release must not depend on a permanent daemon, an unproven D-Bus
implementation, automatic hardware remapping or unattended switching.

## Engineering principles and non-goals

- KDE Display Configuration remains the editor; do not build a competing
  full display configurator or write KDE's configuration files directly.
- Keep the Core independent of Qt and transport-specific concerns.
- Use one validation and switch transaction path for all frontends.
- Prefer on-demand processes and avoid unnecessary dependencies.
- Never silently apply an invalid configuration or overwrite an
  incompatible/corrupt profile file.
- Keep Current virtual and never persist or delete it as a saved profile.
- No automatically generated profiles, mandatory background daemon,
  root permissions, arbitrary shell execution or speculative plugin system.
- Focus on KDE Plasma Wayland; additional platforms are outside the 1.0
  scope unless explicitly approved.
- A profile may record a setting that KScreen cannot restore. Distinguish
  recorded, supported, applicable and verified values.
- Test regressions with the demo backend before touching real displays.

## Development workflow

Keep `main` stable. Start each feature from the current stable main
commit; use short-lived branches such as:

- `feature/profile-management` or smaller `feature/profile-rename` branches
- `fix/<description>`
- `refactor/<description>`
- `experiment/dbus-poc`
- `docs/<description>`

For each feature:

1. Agree on a small implementation plan and acceptance criteria.
2. Implement core behavior, tests and frontend integration.
3. Run automated tests and relevant manual demo/Wayland tests.
4. Update documentation and this roadmap with actual results.
5. Review and merge into main after verification.

Use Conventional Commits for new feature work and annotated tags for
verified version milestones. Preserve the existing historical commit
messages. Commit and tag actions remain explicit release decisions.

## Next step

Complete the owner’s real Wayland acceptance checks in
[Release Review 0.5.0](Release%20Review%200.5.0.md). The automated checks
and version preparation are complete; review the final diff before any
commit, merge or release tag.
