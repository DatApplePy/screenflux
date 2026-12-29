"""Shared transaction for explicit selections in either frontend."""
import logging
from collections.abc import Callable
from enum import Enum, auto

from ..errors import DisplayError
from ..models import DisplaySnapshot, Profile
from ..services.display_service import DisplayChange
from .profile_manager import ProfileManager


logger = logging.getLogger(__name__)


class SwitchResult(Enum):
    UNCHANGED = auto()
    KEPT = auto()
    REVERTED = auto()


class RollbackError(DisplayError):
    """An attempted rollback failed; manual display recovery may be needed."""


def _restore(manager: ProfileManager, change: DisplayChange, cause: Exception | None = None) -> None:
    logger.info('Restoring previous display configuration')
    try:
        manager.rollback(change)
    except Exception as exc:
        logger.error('Rollback failed: %s', exc)
        prefix = f'{cause}\n' if cause is not None else ''
        raise RollbackError(f'{prefix}Could not restore the previous configuration: {exc}. '
                            'Use KDE Display Configuration to recover.') from exc
    logger.info('Previous configuration restored')


def commit_switch(manager: ProfileManager, target: Profile, original: DisplaySnapshot | None,
                  confirm: Callable[[], bool] | None) -> SwitchResult:
    """Apply and verify; None skips user confirmation only, never failure recovery."""
    logger.info('Switch requested: profile=%r; id=%s', target.name, target.id)
    try:
        change = manager.prepare_switch(target, original)
    except DisplayError as exc:
        raise DisplayError(f'{exc}\nNo display changes were applied.') from exc
    if change is None:
        # The identity may change without any physical display changes.
        manager.record_applied(target)
        logger.info('Switch result=UNCHANGED; no display write required')
        return SwitchResult.UNCHANGED
    try:
        manager.apply(change)
        logger.info('Display changes verified; confirmation=%s', 'required' if confirm is not None else 'disabled')
        keep = confirm is None or confirm()
    except Exception as exc:
        # Application can fail after partially changing displays.
        logger.warning('Switch failed; attempting rollback: %s', exc)
        _restore(manager, change, exc)
        raise DisplayError(f'{exc}\nPrevious configuration restored.') from exc
    if keep:
        manager.record_applied(target)
        logger.info('Switch result=KEPT')
        return SwitchResult.KEPT
    logger.info('Display changes not confirmed; reverting')
    _restore(manager, change)
    logger.info('Switch result=REVERTED')
    return SwitchResult.REVERTED
