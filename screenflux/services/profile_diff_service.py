"""Compare snapshots without writing display state or depending on Qt."""
from __future__ import annotations

from dataclasses import fields

from ..errors import DisplayError
from ..models import Output, OutputSettings, Profile
from ..models.comparison import relevant_property, same_value, supports_property
from ..models.display_state import DisplayAction, DisplayState, resolve_display_action
from ..models.mode_selection import has_compatible_mode_id, resolve_mode
from ..models.profile_diff import ChangeKind, PropertyChange


class ProfileDiffService:
    def compare(self, current: Profile, target: Profile, outputs: list[Output]) -> list[PropertyChange]:
        """Describe meaningful changes and limitations, not a complete apply validation.

        The live outputs supply the available modes and capability data from the
        same read that produced Current. No subprocess or file writes occur here.
        """
        changes: list[PropertyChange] = []
        before = {s.key: s for s in current.settings}
        after = {s.key: s for s in target.settings}
        live = {o.key: o for o in outputs if o.connected}

        def emit(key, name, prop, old, new, kind, reason=''):
            changes.append(PropertyChange(key, name, prop, old, new, kind, reason))

        def global_issue(prop, old, new, reason):
            emit('', 'Configuration', prop, old, new, ChangeKind.UNAVAILABLE, reason)

        if len(after) != len(target.settings):
            global_issue('topology', None, 'Duplicate display identifiers', 'The saved profile has duplicate displays.')
        if not any(s.enabled for s in target.settings):
            global_issue('active_displays', sum(s.enabled for s in current.settings), 0,
                         'At least one display must remain enabled.')

        # Follow stored order; show live-only displays afterwards.
        for key in dict.fromkeys([*after, *before]):
            old, new = before.get(key), after.get(key)
            output = live.get(key)
            name = new.name if new else old.name

            def add(prop, a, b, kind, reason=''):
                emit(key, name, prop, a, b, kind, reason)

            action = resolve_display_action(DisplayState.from_output(output), new.enabled if new else None)
            if new is None:
                if action == DisplayAction.DISABLE:
                    add('enabled', True, False, ChangeKind.CHANGED,
                        'The display is not in this profile and will be disabled.')
                else:
                    add('connection', 'Connected', 'Not in profile', ChangeKind.INFORMATIONAL,
                        'This display is not in the profile and is already disabled; no action is required.')
                continue
            if old is None or output is None:
                kind = ChangeKind.UNAVAILABLE if action == DisplayAction.ERROR else ChangeKind.INFORMATIONAL
                add('connection', 'Not connected', 'Required' if new.enabled else 'Saved as disabled',
                    kind, 'Required display is disconnected.' if new.enabled else
                    'This saved disabled display is disconnected; no action is required.')
                continue
            if old.name != new.name:
                add('name', old.name, new.name, ChangeKind.INFORMATIONAL,
                    'The same display identifier is connected through a different connector name.')
            if action in (DisplayAction.ENABLE, DisplayAction.DISABLE):
                add('enabled', old.enabled, new.enabled, ChangeKind.CHANGED,
                    'The display will be enabled.' if new.enabled else
                    'The display will be disabled; its other stored settings are not forced.')

            inactive_reason = 'Settings on a target disabled display are recorded but are not restored.'
            default_kind = ChangeKind.CHANGED if new.enabled else ChangeKind.INFORMATIONAL
            default_reason = '' if new.enabled else inactive_reason

            # Resolve the wanted mode against the actual live mode list. Ignore
            # regenerated runtime IDs, but distinguish duplicate selectable modes.
            if new.enabled:
                try:
                    if new.mode is None:
                        raise DisplayError('No saved mode.')
                    resolved = resolve_mode(new.mode, output)
                except DisplayError as exc:
                    add('mode', old.mode, new.mode, ChangeKind.UNAVAILABLE, str(exc))
                else:
                    if old.mode is None:
                        add('mode', None, new.mode, ChangeKind.UNAVAILABLE,
                            'The current mode is not reported; its change cannot be compared.')
                    else:
                        same_spec = old.mode.same_spec(resolved)
                        distinct_id = (same_spec and old.mode.id != resolved.id and
                                       has_compatible_mode_id(output.modes, old.mode.id, resolved))
                        if not same_spec or distinct_id:
                            add('mode', old.mode, new.mode, ChangeKind.CHANGED,
                                f'Distinct selectable mode (live IDs {old.mode.id} → {resolved.id}).'
                                if distinct_id else '')
                    if resolved.preferred != new.mode.preferred:
                        add('mode_preferred', old.mode.preferred if old.mode else None,
                            new.mode.preferred, ChangeKind.INFORMATIONAL,
                            'The saved preferred flag is unavailable; KScreen resolves an equivalent mode.')
            elif ((old.mode is None) != (new.mode is None) or
                  (old.mode is not None and new.mode is not None and
                   not old.mode.same_spec(new.mode))):
                add('mode', old.mode, new.mode, default_kind, default_reason)

            for prop in ('priority', 'position', 'scale', 'rotation', 'mirror_key'):
                a, b = getattr(old, prop), getattr(new, prop)
                kind, reason = default_kind, default_reason
                if prop == 'mirror_key' and b and new.enabled:
                    source = after.get(b)
                    if b == key or b not in live or source is None or not source.enabled or source.mirror_key:
                        add(prop, a, b, ChangeKind.UNAVAILABLE, 'The saved mirror source is unavailable or invalid.')
                        continue
                if same_value(prop, a, b):
                    continue
                if prop == 'priority' and new.enabled and b == 0:
                    kind, reason = ChangeKind.INFORMATIONAL, 'Priority 0 is not explicitly assigned by the backend.'
                add(prop, a, b, kind, reason)

            for field in fields(OutputSettings):
                prop = field.name
                a, b = getattr(old.properties, prop), getattr(new.properties, prop)
                if b is None:
                    if a is not None:
                        reason = ('Unsupported in the saved snapshot; no value is requested.'
                                  if prop in new.capabilities.unsupported else
                                  'Not recorded in the saved snapshot; no value is requested.')
                        add(prop, a, b, ChangeKind.INFORMATIONAL, reason)
                    continue
                if same_value(prop, b, a):
                    continue
                if not new.enabled:
                    add(prop, a, b, ChangeKind.INFORMATIONAL, inactive_reason)
                elif not relevant_property(prop, new.properties):
                    reason = ('Automatic brightness controls this value.' if prop == 'brightness' else
                              'This setting is only applied when HDR is enabled in the target.')
                    add(prop, a, b, ChangeKind.INFORMATIONAL, reason)
                elif not supports_property(prop, new.properties, output):
                    reason = ('The live display reports this property as unsupported.' if prop in output.capabilities.unsupported
                              else 'The property is not available in the live capability data.')
                    add(prop, a, b, ChangeKind.UNAVAILABLE, reason)
                elif a is None:
                    add(prop, a, b, ChangeKind.UNAVAILABLE,
                        'The current value is not reported; a change cannot be determined from the snapshot.')
                else:
                    add(prop, a, b, ChangeKind.CHANGED)

            if old.custom_modes != new.custom_modes:
                if new.enabled and new.custom_modes not in (None, 'None'):
                    add('custom_modes', old.custom_modes, new.custom_modes, ChangeKind.UNAVAILABLE,
                        'Restore the saved custom modes in KDE Display Configuration first.')
                else:
                    add('custom_modes', old.custom_modes, new.custom_modes, ChangeKind.INFORMATIONAL,
                        'Custom mode definitions are recorded, not recreated or removed.')
            if old.follow_preferred_mode != new.follow_preferred_mode:
                add('follow_preferred_mode', old.follow_preferred_mode, new.follow_preferred_mode,
                    ChangeKind.INFORMATIONAL, 'This recorded setting has no verified CLI setter.')
        return changes
