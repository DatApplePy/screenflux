from __future__ import annotations

from copy import deepcopy

from ..errors import DisplayError

from ..models import DisplayConfiguration, DisplaySnapshot, Output, Profile, Setting
from ..models.display_state import activation_plan


def capture_snapshot(outputs: list[Output], *, name: str = 'Current') -> DisplaySnapshot:
    """Snapshot the KDE configuration; no layout or priority is synthesized."""
    ids = {o.runtime_id: o.key for o in outputs if o.connected and o.runtime_id}
    settings = []
    for o in outputs:
        if not o.connected:
            continue
        if o.enabled and o.mirror and o.mirror not in ids:
            raise DisplayError(f'Unknown mirror source for {o.name}.')
        settings.append(Setting(
            key=o.key, name=o.name, enabled=o.enabled, priority=o.priority,
            mode=o.mode, position=o.position, scale=o.scale, rotation=o.rotation,
            mirror_key=ids.get(o.mirror, ''), properties=o.settings,
            custom_modes=o.custom_modes, follow_preferred_mode=o.follow_preferred_mode,
            capabilities=o.capabilities,
        ))
    return DisplaySnapshot(settings, name)


def active_settings(snapshot: DisplayConfiguration) -> list[Setting]:
    """Copy only desired active records; do not mutate the source snapshot."""
    return deepcopy([s for s in snapshot.settings if s.enabled])


def capture(name: str, outputs: list[Output]) -> Profile:
    """Capture a saved-profile candidate with only the enabled displays."""
    return Profile(name, active_settings(capture_snapshot(outputs)))


def can_apply(profile: DisplayConfiguration | None, outputs: list[Output]) -> bool:
    if not isinstance(profile, Profile):
        return False
    try:
        activation_plan(profile, outputs)
    except DisplayError:
        return False
    return True
