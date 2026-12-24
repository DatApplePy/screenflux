"""Identify a saved profile by its live, applicable configuration."""
from dataclasses import fields

from ..models import Output, OutputSettings, Profile, ProfileType
from ..models.comparison import relevant_property, same_value


def matches_profile(profile: Profile, outputs: list[Output]) -> bool:
    connected = {o.key: o for o in outputs if o.connected}
    saved = {s.key: s for s in profile.settings}
    # Require exact topology for identification, even if a profile is still
    # applicable when a previously disabled monitor is unplugged.
    if (profile.kind != ProfileType.CUSTOM or set(saved) != set(connected)
            or len(saved) != len(profile.settings)
            or not any(s.enabled for s in saved.values())):
        return False
    ids = {o.runtime_id: o.key for o in connected.values() if o.runtime_id}
    for key, s in saved.items():
        o = connected[key]
        if s.enabled != o.enabled:
            return False
        if not s.enabled:
            continue  # KDE may recompute inactive output properties.
        if (s.mode is None or o.mode is None or not s.mode.matches(o.mode)
                or s.mode.preferred != o.mode.preferred):
            return False
        # Identical modes are not always interchangeable. When IDs have been
        # regenerated, only a unique mode with these characteristics is safe.
        candidates = [m for m in o.modes if m.matches(s.mode) and m.preferred == s.mode.preferred]
        if len(candidates) > 1 and (s.mode.id != o.mode.id or not any(m.id == s.mode.id for m in candidates)):
            return False
        if (s.position != o.position or s.rotation != o.rotation
                or s.priority != o.priority or abs(s.scale - o.scale) > .0001
                or (ids.get(o.mirror) if o.mirror else '') != s.mirror_key):
            return False
        for f in fields(OutputSettings):
            if relevant_property(f.name, s.properties) and not same_value(
                    f.name, getattr(s.properties, f.name), getattr(o.settings, f.name)):
                return False
    return True


def find_matching_profile(profiles: list[Profile], outputs: list[Output]) -> Profile | None:
    """Return the first matching profile in repository order, else None."""
    return next((p for p in profiles if matches_profile(p, outputs)), None)
