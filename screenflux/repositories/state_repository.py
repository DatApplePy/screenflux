"""Local, disposable application state, separate from saved profiles."""
from __future__ import annotations

import json
from pathlib import Path

from ..models.profile import validate_profile_id
from ..storage import parse_json_strict, write_atomic
from .profile_repository import CONFIG

STATE = CONFIG.with_name('state.json')


def state_path_for(profile_path: Path | None) -> Path | None:
    if profile_path is None:
        return None  # Demo and explicitly in-memory repositories never touch disk.
    if profile_path.name == 'profiles.json':
        return profile_path.with_name('state.json')
    return profile_path.with_name(f'{profile_path.stem}.state.json')


class StateRepository:
    """Store the last explicitly selected profile UUID, not display settings."""

    def __init__(self, path: Path | None):
        self.path = path
        self._memory: str | None = None

    def load(self) -> str | None:
        if self.path is None:
            return self._memory
        try:
            with self.path.open('rb') as file:
                raw = file.read(4097)
        except FileNotFoundError:
            return None
        if len(raw) > 4096:
            raise ValueError('State file exceeds size limit.')
        data = parse_json_strict(raw)
        if not isinstance(data, dict) or set(data) != {'last_applied_profile_id'}:
            raise ValueError('Invalid application state.')
        profile_id = data['last_applied_profile_id']
        if profile_id is not None:
            validate_profile_id(profile_id)
        return profile_id

    def save(self, profile_id: str | None) -> None:
        if profile_id is not None:
            validate_profile_id(profile_id)
        if self.path is None:
            self._memory = profile_id
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        raw = json.dumps({'last_applied_profile_id': profile_id}, indent=2) + '\n'
        write_atomic(self.path, raw.encode('utf-8'), overwrite=True, prefix='.screenflux-state-')
