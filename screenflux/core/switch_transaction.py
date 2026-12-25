"""Shared-core transaction for a committed Quick Switcher choice."""
from collections.abc import Callable
from enum import Enum, auto

from ..errors import DisplayError
from ..models import Profile
from .profile_manager import ProfileManager


class SwitchResult(Enum):
    UNCHANGED = auto()
    KEPT = auto()
    REVERTED = auto()


def commit_switch(manager: ProfileManager, target: Profile, original: Profile,
                  confirm: Callable[[], bool]) -> SwitchResult:
    change = manager.prepare_switch(target, original)
    if change is None:
        return SwitchResult.UNCHANGED
    try:
        manager.apply(change)
        keep = confirm()
    except Exception as exc:
        # Application can fail after partially changing displays.
        try:
            manager.rollback(change)
        except Exception as rollback_error:
            raise DisplayError(f'{exc}\nCould not restore the previous configuration: {rollback_error}. '
                               'Use KDE Display Configuration to recover.') from rollback_error
        raise DisplayError(f'{exc}\nPrevious configuration restored.') from exc
    if keep:
        return SwitchResult.KEPT
    try:
        manager.rollback(change)
    except Exception as exc:
        raise DisplayError(f'Could not restore the previous configuration: {exc}. '
                           'Use KDE Display Configuration to recover.') from exc
    return SwitchResult.REVERTED
