from __future__ import annotations

from ..errors import DisplayError
from ..models import Output, Profile, ProfileType, Setting


def capture(name: str, outputs: list[Output]) -> Profile:
    """Snapshot the KDE configuration; no layout or priority is synthesized."""
    ids = {o.runtime_id: o.key for o in outputs if o.connected and o.runtime_id}
    settings = []
    for o in outputs:
        if not o.connected:
            continue
        if o.enabled and o.mirror and o.mirror not in ids:
            raise DisplayError(f'Unknown mirror source for {o.name}.')
        settings.append(Setting(o.key, o.name, o.enabled, o.priority, o.mode,
                                o.position, o.scale, o.rotation, ids.get(o.mirror, ''),
                                o.settings, o.custom_modes, o.follow_preferred_mode, o.capabilities))
    return Profile(name, settings)


def create_current_profile(outputs: list[Output]) -> Profile:
    profile = capture('Current', outputs)
    profile.kind = ProfileType.CURRENT
    return profile


def can_apply(profile: Profile | None, outputs: list[Output]) -> bool:
    if profile is None or profile.kind == ProfileType.CURRENT:
        return False
    keys = {o.key for o in outputs if o.connected}
    active = {s.key for s in profile.settings if s.enabled}
    return bool(active) and active <= keys and keys <= {s.key for s in profile.settings}
