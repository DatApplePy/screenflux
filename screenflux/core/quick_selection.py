"""A Qt-independent, single-use Quick Switcher selection session."""
from dataclasses import dataclass
from enum import Enum, auto

from ..models import DisplayConfiguration, Profile
from ..services.profile_service import can_apply
from .profile_manager import ProfileState


class SelectionPhase(Enum):
    OPENING = auto()
    SELECTING = auto()
    FINISHED = auto()


@dataclass(frozen=True)
class QuickEntry:
    """A saved-order presentation row; None is never a navigation target."""
    profile: DisplayConfiguration
    selection_index: int | None


class QuickSelection:
    """Navigation is side-effect-free; only release can return a target."""

    def __init__(self, state: ProfileState, profiles: list[Profile]):
        self.original = state.current
        self.profiles: list[DisplayConfiguration] = [p for p in profiles if can_apply(p, state.outputs)]
        if state.active is not None and state.active in self.profiles:
            self.initial_index = self.profiles.index(state.active)
        else:
            self.profiles.insert(0, state.current)
            self.initial_index = 0
        # Keep incompatible rows separate from the existing navigation ring.
        # Only the view may choose to display them; cycle/release stay unchanged.
        selectable = {p.id: i for i, p in enumerate(self.profiles)}
        rows = [state.current, *profiles] if self.profiles[0] is state.current else profiles
        self.entries = tuple(QuickEntry(p, selectable.get(p.id)) for p in rows)
        self.index = self.initial_index
        self.phase = SelectionPhase.OPENING

    def activate(self, meta_pressed: bool) -> None:
        if self.phase is SelectionPhase.OPENING:
            self.phase = SelectionPhase.SELECTING if meta_pressed else SelectionPhase.FINISHED

    def cycle(self, direction: int = 1) -> None:
        if self.phase is SelectionPhase.SELECTING:
            self.index = (self.index + direction) % len(self.profiles)

    def release(self) -> Profile | None:
        target = None
        if self.phase is SelectionPhase.SELECTING and self.index != self.initial_index:
            target = self.profiles[self.index]
        self.phase = SelectionPhase.FINISHED
        return target if isinstance(target, Profile) else None

    def cancel(self) -> None:
        self.phase = SelectionPhase.FINISHED
