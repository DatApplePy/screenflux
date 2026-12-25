from __future__ import annotations

from dataclasses import dataclass, replace

from ..errors import DisplayError
from ..models import Output, Profile, ProfileType
from ..repositories.profile_repository import ProfileRepository
from ..services.display_service import DisplayChange, DisplayService
from ..services.profile_service import can_apply, create_current_profile
from .profile_matcher import find_matching_profile, matches_profile


@dataclass
class ProfileState:
    outputs: list[Output]
    current: Profile
    active: Profile | None


class ProfileManager:
    """Application service; no Qt, dialogs or window lifecycle dependencies."""

    def __init__(self, display: DisplayService, repository: ProfileRepository):
        self.display = display
        self.repository = repository
        self.profiles: list[Profile] = []

    def load(self) -> list[Profile]:
        self.profiles = self.repository.load()
        return self.profiles

    def refresh(self) -> ProfileState:
        outputs = self.display.connected_outputs()
        return ProfileState(outputs, create_current_profile(outputs),
                            find_matching_profile(self.profiles, outputs))

    def save_snapshot(self, snapshot: Profile, name: str, *, overwrite: bool = False) -> Profile:
        name = name.strip()
        if not name or name.casefold() == 'current':
            raise ValueError('Profile name is empty or reserved.')
        if any(p.name == name for p in self.profiles) and not overwrite:
            raise ValueError(f'Profile {name!r} already exists.')
        profile = replace(snapshot, name=name, kind=ProfileType.CUSTOM)
        profiles = [p for p in self.profiles if p.name != name] + [profile]
        self.repository.save(profiles)
        self.profiles = profiles
        return profile

    def delete(self, profile: Profile) -> None:
        if profile.kind != ProfileType.CUSTOM or profile not in self.profiles:
            raise ValueError('Only saved custom profiles can be deleted.')
        profiles = list(self.profiles)
        profiles.remove(profile)
        self.repository.save(profiles)
        self.profiles = profiles

    def prepare(self, target: Profile) -> DisplayChange:
        # Validate against a fresh snapshot, not potentially stale UI state.
        state = self.refresh()
        if not can_apply(target, state.outputs):
            raise DisplayError('Profile is not applicable to the connected displays.')
        return DisplayChange(state.current, target)

    def prepare_switch(self, target: Profile, original: Profile) -> DisplayChange | None:
        """Reject external configuration changes during a selection session."""
        state = self.refresh()
        baseline = replace(original, kind=ProfileType.CUSTOM)
        if not matches_profile(baseline, state.outputs):
            raise DisplayError('Display configuration changed while selecting; open Quick Switcher again.')
        if not can_apply(target, state.outputs):
            raise DisplayError('Profile is not applicable to the connected displays.')
        if matches_profile(target, state.outputs):
            return None
        return DisplayChange(state.current, target)

    def apply(self, change: DisplayChange) -> None:
        self.display.apply(change)

    def rollback(self, change: DisplayChange) -> None:
        self.display.rollback(change)
