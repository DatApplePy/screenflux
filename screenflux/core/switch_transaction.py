"""Shared transaction for explicit selections in either frontend."""
from collections.abc import Callable
from enum import Enum, auto

from ..errors import DisplayError
from ..models import Profile
from ..services.display_service import DisplayChange
from .profile_manager import ProfileManager


class SwitchResult(Enum):
    UNCHANGED = auto()
    KEPT = auto()
    REVERTED = auto()


class RollbackError(DisplayError):
    """An attempted rollback failed; manual display recovery may be needed."""


def _restore(manager: ProfileManager, change: DisplayChange, cause: Exception | None = None) -> None:
    try:
        manager.rollback(change)
    except Exception as exc:
        prefix = f'{cause}\n' if cause is not None else ''
        raise RollbackError(f'{prefix}Could not restore the previous configuration: {exc}. '
                            'Use KDE Display Configuration to recover.') from exc


def commit_switch(manager: ProfileManager, target: Profile, original: Profile | None,
                  confirm: Callable[[], bool] | None) -> SwitchResult:
    """Apply and verify; None skips user confirmation only, never failure recovery."""
    change = manager.prepare_switch(target, original)
    if change is None:
        # The identity may change without any physical display changes.
        manager.record_applied(target)
        return SwitchResult.UNCHANGED
    try:
        manager.apply(change)
        keep = confirm is None or confirm()
    except Exception as exc:
        # Application can fail after partially changing displays.
        _restore(manager, change, exc)
        raise DisplayError(f'{exc}\nPrevious configuration restored.') from exc
    if keep:
        manager.record_applied(target)
        return SwitchResult.KEPT
    _restore(manager, change)
    return SwitchResult.REVERTED
