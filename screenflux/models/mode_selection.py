"""Resolve saved mode identities against the available live mode list."""
from ..errors import DisplayError
from .display_mode import DisplayMode
from .output import Output


def resolve_mode(wanted: DisplayMode, output: Output) -> DisplayMode:
    """Resolve stable mode characteristics, using the runtime ID only if still compatible."""
    matches = [m for m in output.modes if m.matches(wanted)]
    preferred = [m for m in matches if m.preferred == wanted.preferred]
    candidates = preferred or matches
    same_id = next((m for m in candidates if m.id == wanted.id), None)
    if same_id is not None:
        return same_id
    if len(candidates) == 1:
        return candidates[0]
    raise DisplayError(f'{output.name}: mode {wanted.label} is unavailable or ambiguous. Recapture the profile.')


def has_compatible_mode_id(modes: list[DisplayMode], mode_id: str, spec: DisplayMode) -> bool:
    """Whether the ID still denotes the same specification in this mode list."""
    return any(mode.id == mode_id and mode.same_spec(spec) for mode in modes)
