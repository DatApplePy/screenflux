# ScreenFlux v0.6.0 — Desktop Experience

**Reviewed:** 2026-12-30\
**Branch:** `feature/desktop-experience`\
**Baseline:** `037ec75` (v0.5.0)\
**Status:** Owner approved release with completed phases; Python feature development paused.

## Release contents

- Separate, validated user settings and a modal settings editor.
- Optional profile-switch confirmation with a configurable 5–30 second timeout
  (15 seconds by default). Readback verification and rollback on detected
  failures remain mandatory.
- Quick Switcher presentation improvements: active versus highlighted
  profile, display counts, keyboard hints and optional visibility of
  unavailable profiles (which remain non-selectable).
- Theme integration, text fitting, large-font and HiDPI layout improvements.
- Shared logging, bounded log rotation, configurable levels, clearer failure
  messages and rollback diagnostics.
- Active-only saved profiles, separate full transient Current/rollback
  snapshots, simpler activation and diff semantics.
- Profile schema 3 and profile exchange format 2, preserving existing
  profile UUIDs, order, metadata and active settings during migration.
  Legacy exports are validated and converted on import.

## Upgrade and downgrade

On the first load of a valid schema-1 or schema-2 profile store, ScreenFlux
validates the old records, keeps a byte-for-byte recovery copy named
`profiles.json.pre-v3.bak`, and atomically writes schema 3. Disabled display
records and redundant enabled fields are no longer persisted. The
`settings.json` and `state.json` formats remain independent.

Older releases cannot read schema-3 stores or version-2 profile exports.
Retain the migration backup if a downgrade is required. Restore the
appropriate backup only while all ScreenFlux instances are closed;
subsequent edits made in schema 3 are not present in the old backup.

## Verification

- 286 automated tests passed at Qt scale factors 1, 1.25, 1.5 and 2
  (four independent runs; 1,144 test executions).
- Source-tree demo CLI smoke test passed.
- A wheel was built offline with the declared setuptools backend in an
  isolated temporary directory. Version 0.6.0, packaged snapshot/core modules,
  and absence of the experimental placement probe were verified. The
  extracted wheel's demo CLI ran successfully.
- `git diff --check` passed.
- The owner accepted phased manual testing, including settings and confirmation,
  GUI fixes, logging, and the active-only profile refactor. The owner reported
  successful profile migration/operation and approved closing this release.
- The automation uses simulated Qt events, fixture data and the demo backend.
  It does not certify every live Breeze theme, mixed-output fractional scaling,
  HDR/mirroring configuration, global shortcut or hardware failure scenario.
  A separate full post-release-candidate live Wayland regression was not run
  during this final packaging step. The owner accepted the completed scope.
- No user's real profiles, system settings or display configuration were
  modified during release packaging.

## Deferred work and transition

Configurable popup placement is deliberately excluded. ScreenFlux retains
the existing compositor-controlled placement and Meta+P lifecycle.
The archived branch `experiment/wayland-placement` (commit `e911270`)
contains the Qt placement probe, tests, KWin one-shot script and research
notes. It records negative native Qt placement results, successful initial
KWin output movement and offscreen LayerShellQt feasibility; no experimental
runtime code or new dependency is included in v0.6.0.

The owner chose to pause Python feature work after v0.6.0 and explore a
native implementation on the separate `cpp` branch, based on the exact
release commit. Promotion of C++ to the primary implementation is
conditional on successful migration, feature parity and verification.
Future feature milestones remain provisional until that decision.

The Python release remains the known-working fallback and reference for
the native port. Preserve its storage/exchange contracts and the
confirmation, validation, matching, IPC and rollback semantics.
