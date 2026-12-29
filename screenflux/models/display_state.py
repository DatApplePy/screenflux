"""Pure activation rules shared by matching, diff and backend application."""
from enum import Enum, auto

from ..errors import DisplayError
from .output import Output
from .display_snapshot import DisplayConfiguration
from .profile import Profile


class DisplayState(Enum):
    ACTIVE = auto()
    INACTIVE = auto()
    DISCONNECTED = auto()

    @classmethod
    def from_output(cls, output: Output | None) -> 'DisplayState':
        if output is None or not output.connected:
            return cls.DISCONNECTED
        return cls.ACTIVE if output.enabled else cls.INACTIVE


class DisplayAction(Enum):
    NO_OP = auto()
    ENABLE = auto()
    DISABLE = auto()
    ERROR = auto()


def resolve_display_action(current: DisplayState, desired_enabled: bool | None) -> DisplayAction:
    """An omitted setting (None) implicitly requests an inactive display."""
    if current == DisplayState.DISCONNECTED:
        return DisplayAction.ERROR if desired_enabled else DisplayAction.NO_OP
    if current == DisplayState.ACTIVE:
        return DisplayAction.NO_OP if desired_enabled else DisplayAction.DISABLE
    return DisplayAction.ENABLE if desired_enabled else DisplayAction.NO_OP


def connected_keys(outputs: list[Output]) -> set[str]:
    return {o.key for o in outputs if o.connected}


def activation_plan(profile: DisplayConfiguration, outputs: list[Output]) -> dict[str, DisplayAction]:
    """Validate topology and determine the activation action for every relevant output."""
    connected = {o.key: o for o in outputs if o.connected}
    saved = {s.key: s for s in profile.settings}
    if len(saved) != len(profile.settings) or len(connected) != sum(o.connected for o in outputs):
        raise DisplayError('Duplicate display identifiers.')
    if isinstance(profile, Profile) and any(s.enabled is not True for s in saved.values()):
        raise DisplayError('Saved profiles may only contain enabled displays.')
    if not any(s.enabled for s in saved.values()):
        raise DisplayError('No display would remain enabled.')
    actions = {}
    for key in dict.fromkeys([*connected, *saved]):
        setting = saved.get(key)
        action = resolve_display_action(DisplayState.from_output(connected.get(key)),
                                        setting.enabled if setting is not None else None)
        if action == DisplayAction.ERROR:
            raise DisplayError(f'{setting.name}: a required display is missing.')
        actions[key] = action
    return actions


def require_topology(outputs: list[Output], expected: set[str] | None) -> None:
    if expected is not None and connected_keys(outputs) != expected:
        raise DisplayError('Display topology changed during application.')
