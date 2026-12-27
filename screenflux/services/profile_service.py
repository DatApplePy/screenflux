from __future__ import annotations

from ..errors import DisplayError
from ..models import Output, Profile, ProfileType, Setting
from ..models.display_state import activation_plan


def capture(name: str, outputs: list[Output], *, kind: ProfileType = ProfileType.CUSTOM) -> Profile:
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
    return Profile(name, settings, kind=kind)


def create_current_profile(outputs: list[Output]) -> Profile:
    return capture('Current', outputs, kind=ProfileType.CURRENT)


def can_apply(profile: Profile | None, outputs: list[Output]) -> bool:
    if profile is None or profile.kind == ProfileType.CURRENT:
        return False
    try:
        activation_plan(profile, outputs)
    except DisplayError:
        return False
    return True
