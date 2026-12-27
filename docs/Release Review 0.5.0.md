# ScreenFlux v0.5.0 — Release review

**Reviewed:** 2026-12-27\
**Branch:** `feature/profile-management`\
**Baseline:** `cb93fc5` (v0.4.0, main)\
**Status:** Release approved by the owner on 2026-12-27; automated verification complete.
A separate post-refactor Wayland smoke test was not reported.

## Review results

- All six feature phases are implemented.
- 210 automated tests passed with Qt offscreen.
- The three-monitor KScreen fixture exercises exact modes, rotation,
  disabled outputs, optional properties and export/import roundtrips.
- The v0.4 schema-1 migration preserves profile order, settings and optional
  defaults, assigns UUIDs once, and leaves the existing file intact on failure.
- Local storage and exchanged profiles now share snapshot validation.
  Invalid nested fields, duplicate JSON keys and non-finite numbers are
  rejected before entering the frontend; the existing repository is protected.
  Local records retain the optional-field defaults of the v0.4 reader.
- Store writes use unique private temporary files, flush file data and
  atomically replace the store. A fixed sibling temporary file is not clobbered.
- The four existing schema-2 profile records on the owner's machine passed
  read-only validation. No real configuration file or display was changed.
- A wheel was built offline in an isolated temporary directory using the
  declared setuptools backend; version 0.5.0 and packaged modules checked,
  and the wheel's demo CLI executed successfully.
- Final release check: all 210 tests, demo CLI and `git diff --check` passed.

## Manual acceptance

Close the other ScreenFlux frontend before each live launch. Work from
a local session where KDE Display Configuration is available for recovery.
Use disposable test profiles for destructive actions; don't delete or
overwrite valuable saved profiles. For hardware application tests, first
verify Current and keep at least one usable display active.

Optional backup of the existing profile collection, before testing (fish):

```fish
set config_home "$HOME/.config"
if set -q XDG_CONFIG_HOME; and test -n "$XDG_CONFIG_HOME"
    set config_home "$XDG_CONFIG_HOME"
end
set profile_file "$config_home/screenflux/profiles.json"
if test -f "$profile_file"
    cp -an "$profile_file" "$profile_file.backup."(date +%Y%m%d-%H%M%S)
end
```

| Check | Expected result | Status |
| --- | --- | --- |
| Start Profile Manager, Refresh | Current matches KDE; saved previews remain independent | Pending |
| Create disposable profile; rename including case-only change | UUID, configuration, icon, description and order survive; duplicate/Current names rejected | Pending |
| Change/reset icon, edit/clear description | Metadata only changes; fallback works | Pending |
| Reorder via drag-and-drop and Ctrl+Up/Down; restart | Current remains pinned, saved order persists; selection does not apply profiles | Pending |
| Properties and Diff after editing configuration in KDE | Saved values remain fixed; Diff reads fresh state and flags actual changes | Pending |
| Update from Current, reject then confirm | Reject is non-destructive; confirmed update preserves UUID, name, metadata and list position | Pending |
| Export/import same profile; cancel, then import as copy | No display write; duplicate UUID prompts for copy; invalid JSON rejected; copy selected with new UUID | Pending |
| Apply a known-good profile, retain; repeat and reject/timeout | Correct state; rejection or countdown expiry restores previous configuration | Pending |
| Quick Switcher Meta+P once, repeat, reverse and wrap | Correct initial selection, icons and order; only changed selection is applied on release | Pending |
| Quick tap, focus loss, return to starting selection | No display write; no stuck popup | Pending |
| TV disconnected/reconnected | Profiles requiring TV filtered; active matching ignores an absent saved disabled TV; correct initial Quick Switcher marker; relative order preserved | Fix verified offscreen; live retest pending |
| Capture without TV, reconnect/enable TV, apply profile | Apply enabled; Diff shows TV disable; confirm sets active marker; repeat and reject restores TV | Automated; live retest pending |
| Hotplug mid-selection or application | Changed topology rejected; no implicit disable of newly attached output during rollback | Automated; live retest pending |
| Select second equivalent profile (e.g. captured without TV), restart Manager and Quick Switcher | Explicitly selected UUID wins over list order; no display write or countdown | Automated; live retest pending |
| Apply different layout and Keep, then reject/timeout another selection | Last kept UUID persists; rejected selection leaves it unchanged | Automated; live retest pending |
| Delete disposable copy and restart | Only the intended profile is removed | Pending |

The automated tests use demo/fixture data and simulated Qt events.
They do not certify Wayland global shortcut delivery, system theme
behavior, native file dialogs or actual monitor apply/rollback.

## Live regression found and fixed

The owner found that unplugging a TV saved as disabled caused the Profile
Matcher to reject otherwise matching profiles, so the Quick Switcher always
started on Current despite correctly filtering applicable profiles.
The matcher now uses the same activation rules as applicability and application.
The owner subsequently approved declarative activation semantics:
all saved active outputs must be connected; any omitted connected output is
implicitly disabled. Missing saved disabled outputs are allowed. The shared
nine-case decision table is implemented in `models/display_state.py`.
Diff shows an omitted active output as a change and an omitted inactive output
or absent saved disabled output as informational. The Demo and KScreen backends
apply the same rules without changing profile storage.

Strict topology validation is retained for the original Quick Switcher snapshot
and at the backend transaction boundary. Readback compares the live topology
before and after the command. Rollback restores outputs originally captured,
including an implicitly disabled output, and refuses to disable any display
newly attached after capture. Tests cover both frontends, all nine transitions,
ordering, no-op selection, priority restoration and hotplug safety.
The owner confirmed the subsequent equivalent-profile workflow in the live session.
Individual hotplug regression cases were not separately reported.

## Equivalent profiles and active identity

The owner observed that the Development profile and a profile captured with the
TV unplugged both match the same live state. Repository order was the only
tie-breaker. The new separate, atomically written `state.json` remembers the
UUID of the last explicitly accepted profile. Both frontends use the same
transaction: a physically equivalent selection updates the preference without
writing display state or opening a countdown; a real display change updates it
only after Keep. Revert, failed apply, stale selection and returning to the
initial Quick Switcher row do not change it.

The preference never overrides actual matching. If it is not a match, repository
order remains the fallback. Rename and reorder preserve the UUID, delete clears
it. Invalid state falls back safely; persistence errors are reported without
rolling back accepted display changes. Demo state is in-memory only, export
protects the state file, and the profile/exchange formats are unchanged.
The owner reported that the equivalent-profile workflow worked in the live session
before the final refactoring.

## Pre-release refactoring

After the owner confirmed the equivalent-profile workflow in the live session,
a targeted review removed duplication without adding release features:

- `storage.py` centralizes strict JSON decoding and atomic private-file
  publication for profiles, application state and exports. Local stores still
  create their directories; exports still require an existing parent and use
  exclusive publication unless replacement was confirmed.
- `models/display_constraints.py`, `models/mode_selection.py` and the shared
  comparison helpers keep validation and Diff independent of the concrete
  KScreen command builder. Existing physical-mode, preferred-flag and runtime
  ID checks, HDR applicability and comparison tolerances are preserved.
- `prepare_switch()` is the sole application-level preparation path; obsolete
  test-only preparation shortcuts were removed. Both result/error paths share
  rollback handling. Refresh reuses the already computed active profile.
- No UI redesign, new features, schema changes or version bump. A broader Qt
  layout/actions split is deferred until the desktop-experience work actually
  requires it.
- Seven added focused tests cover file publication, strict decoding, comparison
  rules and the single-match refresh path. All 210 tests pass; the rebuilt
  0.5.0 wheel contains the new modules and its extracted demo CLI runs offline.
  The owner's prior live confirmation predates this refactor; a separate
  post-refactor live smoke test was not reported.

## Known limitations and deferred issues

- [Breeze SVG warning](Breeze%20SVG%20Warning.md): non-blocking theme
  rendering warning, deliberately not suppressed.
- KDE Display Configuration's previously observed `kcmshell6` process
  lifetime problem after a changed configuration is accepted with OK:
  external upstream issue, not fixed by ScreenFlux. If the process remains
  alive, the manager intentionally stays disabled until it exits. Use
  Apply/Keep and then close as a workaround where needed.
- The Dell DP-1 brightness slider temporarily vanished even though
  DDC/CI was allowed and direct `ddcutil getvcp 10` returned 65.
  `systemctl --user restart plasma-powerdevil.service` restored it
  (owner confirmed). Reproduced the reported capability state in a
  fixture regression: Diff marks brightness unavailable and the backend
  rejects applying a brightness request without issuing a command.
  The cause of the upstream transient failure is not established.
- Hardware-aware compatibility explanations and automatic hotplug
  tracking remain v0.7.0 scope. There is no automatic monitor remapping.
- Export files are unencrypted; review display identifiers and ICC paths
  before sharing. Creating a new export file requires hard-link support.

## Release gate

- [x] Feature scope complete.
- [x] Review and automated regression tests.
- [x] Offline build and demo CLI smoke test.
- [x] Version metadata, README and roadmap updated.
- [x] Owner explicitly authorizes the v0.5.0 release.
- [x] Final automated regression suite and working-tree diff check.

Release procedure: commit the reviewed feature branch, fast-forward `main`,
and create the annotated `v0.5.0` tag. The remaining manual checklist is retained
for transparency; approval does not imply that every unreported hardware test
was performed. No live hardware results are inferred from simulated tests.
