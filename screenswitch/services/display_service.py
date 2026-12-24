from __future__ import annotations

from dataclasses import dataclass

from ..backends.base import Backend
from ..errors import DisplayError
from ..models import Output, Profile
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

    def prepare(self, target: Profile) -> DisplayChange:
        return DisplayChange(self.snapshot('Previous configuration'), target)

    def apply(self, change: DisplayChange) -> None:
        self.backend.apply(change.target)

    def rollback(self, change: DisplayChange) -> None:
        self.backend.apply(change.previous)
