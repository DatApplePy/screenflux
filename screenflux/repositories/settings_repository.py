"""Versioned user preferences, separate from profiles and application state."""
from __future__ import annotations

import json
from pathlib import Path

from ..models.settings import Settings
from ..storage import parse_json_strict, write_atomic
from .profile_repository import CONFIG

SETTINGS = CONFIG.with_name('settings.json')
SCHEMA_VERSION = 1
MAX_SETTINGS_BYTES = 16 * 1024


def settings_path_for(profile_path: Path | None) -> Path | None:
    if profile_path is None:
        return None
    if profile_path.name == 'profiles.json':
        return profile_path.with_name('settings.json')
    return profile_path.with_name(f'{profile_path.stem}.settings.json')


class SettingsRepository:
    """Load defaults without creating a file; None is an in-memory demo store."""

    def __init__(self, path: Path | None = SETTINGS):
        self.path = path
        self._memory = Settings()

    def load(self) -> Settings:
        if self.path is None:
            return self._memory
        try:
            with self.path.open('rb') as file:
                raw = file.read(MAX_SETTINGS_BYTES + 1)
        except FileNotFoundError:
            return Settings()
        if len(raw) > MAX_SETTINGS_BYTES:
            raise ValueError('Settings file exceeds size limit.')
        data = parse_json_strict(raw)
        if not isinstance(data, dict):
            raise ValueError('Invalid settings file.')
        version = data.pop('schema_version', None)
        if type(version) is not int or version != SCHEMA_VERSION:
            raise ValueError('Unsupported settings schema; existing file will not be overwritten.')
        return Settings.from_dict(data)

    def save(self, settings: Settings) -> None:
        if not isinstance(settings, Settings):
            raise ValueError('Invalid settings.')
        # Use the same validation for saved and loaded values.
        data = settings.to_dict()
        validated = Settings.from_dict(data)
        if self.path is None:
            self._memory = validated
            return
        self.load()  # refuse to overwrite corrupt or unsupported settings
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {'schema_version': SCHEMA_VERSION, **data}
        raw = json.dumps(payload, indent=2, allow_nan=False) + '\n'
        write_atomic(self.path, raw.encode('utf-8'), overwrite=True, prefix='.screenflux-settings-')
