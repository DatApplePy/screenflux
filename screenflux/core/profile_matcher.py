"""Identify a saved profile by its live, applicable configuration."""
from dataclasses import fields

from ..errors import DisplayError
from ..models import Output, OutputSettings, Profile, ProfileType
from ..models.comparison import relevant_property, same_value
from ..models.display_state import DisplayAction, activation_plan
from ..models.mode_selection import has_compatible_mode_id


def matches_profile(profile: Profile, outputs: list[Output], *, require_exact_topology: bool = False) -> bool:
    """Match the desired active set; omitted and absent inactive outputs are irrelevant.

    An in-progress switch can request exact topology to reject any hotplug
    since the original snapshot, even if an unplugged display was disabled.
    """
    connected = {o.key: o for o in outputs if o.connected}
    saved = {s.key: s for s in profile.settings}
    if profile.kind == ProfileType.CURRENT or (require_exact_topology and set(saved) != set(connected)):
        return False
    try:
        actions = activation_plan(profile, outputs)
    except DisplayError:
        return False
    if any(action != DisplayAction.NO_OP for action in actions.values()):
        return False
    ids = {o.runtime_id: o.key for o in connected.values() if o.runtime_id}
    for key, o in connected.items():
        s = saved.get(key)
        if s is None or not s.enabled:
            continue  # KDE may recompute inactive output properties.
        if s.mode is None or o.mode is None or not s.mode.same_spec(o.mode):
            return False
        # Identical modes are not always interchangeable. When IDs have been
        # regenerated, only a unique mode with these characteristics is safe.
        candidates = [m for m in o.modes if m.same_spec(s.mode)]
        if len(candidates) > 1 and (s.mode.id != o.mode.id or not has_compatible_mode_id(candidates, s.mode.id, s.mode)):
            return False
        if (s.position != o.position or s.rotation != o.rotation
                or s.priority != o.priority or not same_value('scale', s.scale, o.scale)
                or (ids.get(o.mirror) if o.mirror else '') != s.mirror_key):
            return False
        for f in fields(OutputSettings):
            if relevant_property(f.name, s.properties) and not same_value(
                    f.name, getattr(s.properties, f.name), getattr(o.settings, f.name)):
                return False
    return True


def find_matching_profile(profiles: list[Profile], outputs: list[Output],
                          *, preferred_id: str | None = None) -> Profile | None:
    """Prefer the last explicitly applied matching profile, then saved order."""
    if preferred_id is not None:
        preferred = next((p for p in profiles if p.id == preferred_id), None)
        if preferred is not None and matches_profile(preferred, outputs):
            return preferred
    return next((p for p in profiles if p.id != preferred_id and matches_profile(p, outputs)), None)
