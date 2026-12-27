from __future__ import annotations

from dataclasses import dataclass

from ..backends.base import Backend
from ..errors import DisplayError
from ..models import Output, Profile
from ..models.display_state import connected_keys
from .profile_service import capture


@dataclass
class DisplayChange:
    """Target profile and snapshot needed to roll back a display change."""

    previous: Profile
    target: Profile


class DisplayService:
    """Coordinate display changes without depending on Qt or KScreen."""

    def __init__(self, backend: Backend):
        self.backend = backend

    def connected_outputs(self) -> list[Output]:
        outputs = [o for o in self.backend.outputs() if o.connected]
        if not outputs:
            raise DisplayError('No connected displays.')
        return sorted(outputs, key=lambda o: (o.priority or 100, o.name))

    def snapshot(self, name: str) -> Profile:
        return capture(name, self.backend.outputs())

    def apply(self, change: DisplayChange) -> None:
        self.backend.apply(change.target, expected_connected={s.key for s in change.previous.settings})

    def rollback(self, change: DisplayChange) -> None:
        # A rollback is an exact snapshot restore, not an instruction to
        # disable displays newly attached during the transaction.
        connected = connected_keys(self.backend.outputs())
        if connected - {s.key for s in change.previous.settings}:
            raise DisplayError('Display topology changed; refusing to disable newly connected displays during rollback.')
        self.backend.apply(change.previous, expected_connected=connected)
