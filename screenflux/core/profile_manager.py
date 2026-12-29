from __future__ import annotations

import logging
from dataclasses import dataclass, replace
from pathlib import Path
from uuid import uuid4

from ..errors import DisplayError
from ..models import DisplayConfiguration, DisplaySnapshot, Output, Profile, ProfileType
from ..models.profile import normalize_profile_name
from ..repositories.profile_repository import CONFIG, ProfileRepository, migration_backup_path
from ..repositories.state_repository import STATE, StateRepository, state_path_for
from ..repositories.settings_repository import SETTINGS, settings_path_for
from ..services.display_service import DisplayChange, DisplayService
from ..services.profile_service import active_settings, can_apply, capture_snapshot
from ..services.profile_exchange import read_profile, write_profile
from ..services.profile_validation import validate_profile
from .profile_matcher import find_matching_profile, matches_profile, matches_snapshot

logger = logging.getLogger(__name__)


@dataclass
class ProfileState:
    outputs: list[Output]
    current: DisplaySnapshot
    active: Profile | None


class ProfileManager:
    """Application service; no Qt, dialogs or window lifecycle dependencies."""

    def __init__(self, display: DisplayService, repository: ProfileRepository):
        self.display = display
        self.repository = repository
        self.profiles: list[Profile] = []
        self.state_repository = StateRepository(state_path_for(repository.path))
        self.last_applied_profile_id: str | None = None
        self.state_warning: str | None = None

    def _warn_state(self, message: str) -> None:
        self.state_warning = message
        logger.warning(message)

    def _remember(self, profile_id: str | None) -> None:
        # A failed preference write must not undo an accepted display change.
        if profile_id == self.last_applied_profile_id and self.state_warning is None:
            return
        self.last_applied_profile_id = profile_id
        try:
            self.state_repository.save(profile_id)
        except (OSError, ValueError) as exc:
            self._warn_state(f'Could not save last applied profile: {exc}')
        else:
            self.state_warning = None

    def record_applied(self, profile: Profile) -> None:
        """Record only an explicitly accepted saved profile, never Current."""
        if profile.kind == ProfileType.CUSTOM and self.has_profile_id(profile.id):
            self._remember(profile.id)

    def matching_profile(self, outputs: list[Output]) -> Profile | None:
        return find_matching_profile(self.profiles, outputs, preferred_id=self.last_applied_profile_id)

    def load(self) -> list[Profile]:
        self.profiles = self.repository.load()
        self.last_applied_profile_id = None
        self.state_warning = None
        try:
            profile_id = self.state_repository.load()
        except (OSError, ValueError) as exc:
            self._warn_state(f'Could not read application state; using saved profile order: {exc}')
        else:
            self.last_applied_profile_id = profile_id
            if profile_id is not None and not self.has_profile_id(profile_id):
                # The profile may have been removed outside this application.
                # Do not let a later import accidentally resurrect the preference.
                self._remember(None)
        logger.debug('Loaded %d saved profiles', len(self.profiles))
        return self.profiles

    def refresh(self) -> ProfileState:
        outputs = self.display.connected_outputs()
        state = ProfileState(outputs, capture_snapshot(outputs), self.matching_profile(outputs))
        logger.debug('Refreshed %d connected outputs; matching profile=%r',
                     len(outputs), state.active.name if state.active else None)
        return state

    def validate_name(self, name: str, *, excluding: str | None = None) -> str:
        """Normalize and validate a name without changing the saved profiles."""
        name = normalize_profile_name(name)
        if any(p.name.casefold() == name.casefold() and p.id != excluding for p in self.profiles):
            raise ValueError(f'Profile {name!r} already exists.')
        return name

    def _index(self, profile_id: str) -> int:
        if profile_id is not None:
            for index, profile in enumerate(self.profiles):
                if profile.kind == ProfileType.CUSTOM and profile.id == profile_id:
                    return index
        raise ValueError('Saved profile not found.')

    def _save(self, profiles: list[Profile]) -> None:
        self.repository.save(profiles)
        self.profiles = profiles
        logger.debug('Saved %d profiles', len(profiles))

    def _replace(self, index: int, profile: Profile) -> Profile:
        profiles = list(self.profiles)
        profiles[index] = profile
        self._save(profiles)
        return profile

    def create_profile(self, snapshot: DisplayConfiguration, name: str, *, icon: str | None = None,
                       description: str | None = None) -> Profile:
        name = self.validate_name(name)
        # A newly created profile receives its own identity, even when it is
        # copied from an existing saved snapshot.
        profile = Profile(name, active_settings(snapshot), icon=icon, description=description)
        self._save([*self.profiles, profile])
        logger.info('Created profile %r; id=%s', profile.name, profile.id)
        return profile

    def rename_profile(self, profile_id: str, new_name: str) -> Profile:
        index = self._index(profile_id)
        name = self.validate_name(new_name, excluding=profile_id)
        profile = self._replace(index, replace(self.profiles[index], name=name))
        logger.info('Renamed profile %s to %r', profile.id, profile.name)
        return profile

    def update_profile(self, profile_id: str) -> Profile:
        """Replace only display settings with a fresh live snapshot."""
        index = self._index(profile_id)
        snapshot = capture_snapshot(self.display.connected_outputs())
        profile = self._replace(index, replace(self.profiles[index], settings=active_settings(snapshot)))
        logger.info('Updated profile %r from Current; id=%s', profile.name, profile.id)
        return profile

    def update_metadata(self, profile_id: str, *, icon: str | None,
                        description: str | None) -> Profile:
        index = self._index(profile_id)
        profile = self._replace(index, replace(self.profiles[index], icon=icon, description=description))
        logger.info('Updated profile metadata; id=%s', profile.id)
        return profile

    def read_import(self, path: Path) -> Profile:
        return read_profile(path)

    def has_profile_id(self, profile_id: str) -> bool:
        return any(p.id == profile_id for p in self.profiles)

    def import_profile(self, profile: Profile, name: str, *, as_copy: bool = False) -> Profile:
        imported = validate_profile(profile)
        name = self.validate_name(name)
        if self.has_profile_id(imported.id) and not as_copy:
            raise ValueError('Profile UUID already exists; import explicitly as a copy.')
        if as_copy:
            new_id = str(uuid4())
            while self.has_profile_id(new_id):
                new_id = str(uuid4())
            imported = replace(imported, id=new_id)
        imported = replace(imported, name=name)
        self._save([*self.profiles, imported])
        logger.info('Imported profile %r; id=%s', imported.name, imported.id)
        return imported

    def export_profile(self, profile_id: str, path: Path, *, overwrite: bool = False) -> None:
        profile = self.profiles[self._index(profile_id)]
        # Also protect the real store when demo mode uses an in-memory repository.
        store = self.repository.path or CONFIG
        for protected in (store, store.with_suffix('.tmp'), migration_backup_path(store),
                          self.state_repository.path or STATE, settings_path_for(self.repository.path) or SETTINGS):
            if (path.resolve() == protected.resolve()
                    or (path.exists() and protected.exists() and path.samefile(protected))):
                raise ValueError('Cannot export over the active profile repository, application state or user settings.')
        write_profile(path, profile, overwrite=overwrite)
        logger.info('Exported profile %r; id=%s', profile.name, profile.id)

    def reorder_profiles(self, ordered_ids: list[str]) -> None:
        by_id = {p.id: p for p in self.profiles}
        if len(ordered_ids) != len(self.profiles) or set(ordered_ids) != set(by_id):
            raise ValueError('New order must contain each saved profile exactly once.')
        self._save([by_id[profile_id] for profile_id in ordered_ids])
        logger.info('Reordered %d profiles', len(ordered_ids))

    def delete(self, profile_id: str) -> None:
        index = self._index(profile_id)
        profiles = list(self.profiles)
        del profiles[index]
        self._save(profiles)
        logger.info('Deleted profile; id=%s', profile_id)
        if self.last_applied_profile_id == profile_id:
            self._remember(None)

    def prepare_switch(self, target: Profile, original: DisplaySnapshot | None = None) -> DisplayChange | None:
        """Prepare an explicit selection; reject stale Quick Switcher sessions."""
        outputs = self.display.connected_outputs()
        current = capture_snapshot(outputs)
        if original is not None:
            if not matches_snapshot(original, outputs):
                raise DisplayError('Display configuration changed while selecting; open Quick Switcher again.')
        if not can_apply(target, outputs):
            raise DisplayError('Profile is not applicable to the connected displays.')
        if matches_profile(target, outputs):
            return None
        return DisplayChange(current, target)

    def apply(self, change: DisplayChange) -> None:
        self.display.apply(change)

    def rollback(self, change: DisplayChange) -> None:
        self.display.rollback(change)
