from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from uuid import uuid4

from ..models import DisplayConfiguration, Profile
from ..models.profile import validate_saved_profiles
from ..services.profile_validation import decode_profile, validate_profile
from ..storage import parse_json_strict, write_atomic

CONFIG_HOME = Path(os.environ.get('XDG_CONFIG_HOME', str(Path.home() / '.config')))
CONFIG = CONFIG_HOME / 'screenflux' / 'profiles.json'
SCHEMA_VERSION = 3
logger = logging.getLogger(__name__)


def migration_backup_path(path: Path) -> Path:
    return path.with_name(path.name + '.pre-v3.bak')


class ProfileRepository:
    """Versioned JSON store; None is an explicitly in-memory demo store."""

    def __init__(self, path: Path | None = CONFIG):
        self.path = path

    @property
    def migration_backup(self) -> Path | None:
        return migration_backup_path(self.path) if self.path else None

    def load(self) -> list[Profile]:
        profiles, legacy_raw = self._read()
        if legacy_raw is not None:
            # Application callers hold the shared instance lock. Keep a
            # byte-for-byte recovery copy before replacing the validated store.
            self._backup_legacy(legacy_raw)
            self._write(profiles)
            logger.info('Migrated %d profiles to schema %d; backup=%s',
                        len(profiles), SCHEMA_VERSION, self.migration_backup)
        return profiles

    def _backup_legacy(self, raw: bytes) -> None:
        backup = self.migration_backup
        if backup is None:
            raise ValueError('A legacy profile store must have a path.')
        if backup.exists():
            if backup.read_bytes() != raw:
                raise ValueError(f'Existing migration backup differs: {backup}. '
                                 'Move it aside before upgrading.')
            return
        write_atomic(backup, raw, overwrite=False, prefix='.screenflux-store-')

    def _read(self) -> tuple[list[Profile], bytes | None]:
        if self.path is None or not self.path.exists():
            return [], None
        raw = self.path.read_bytes()
        data = parse_json_strict(raw)
        if not isinstance(data, dict):
            raise ValueError('Invalid profile file')
        version = data.get('schema_version')
        if type(version) is not int or version not in (1, 2, SCHEMA_VERSION):
            raise ValueError('Unsupported profile schema; existing file will not be overwritten.')
        records = data['profiles']
        if not isinstance(records, list) or not all(isinstance(p, dict) for p in records):
            raise ValueError('Invalid profile list.')
        if version == 1:
            # Only the existing versioned ScreenFlux format is upgraded.
            # No old application path or unversioned schema is supported.
            records = [dict(p, id=str(uuid4())) for p in records]
        # Preserve the local reader's optional-field defaults from v0.4;
        # exchanged profiles require complete records.
        profiles = [decode_profile(p, legacy=version < SCHEMA_VERSION,
                                   allow_missing_optional=version < SCHEMA_VERSION) for p in records]
        validate_saved_profiles(profiles)
        return profiles, raw if version < SCHEMA_VERSION else None

    def save(self, profiles: list[DisplayConfiguration]) -> None:
        profiles = [p for p in profiles if isinstance(p, Profile)]
        validate_saved_profiles(profiles)
        for profile in profiles:
            validate_profile(profile)
        if self.path is None:
            return
        _, legacy_raw = self._read()  # refuse to overwrite corrupt or unsupported files
        if legacy_raw is not None:
            self._backup_legacy(legacy_raw)
        self._write(profiles)

    def _write(self, profiles: list[Profile]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {'schema_version': SCHEMA_VERSION,
                   'profiles': [p.to_dict() for p in profiles]}
        raw = json.dumps(payload, indent=2, allow_nan=False) + '\n'
        write_atomic(self.path, raw.encode('utf-8'), overwrite=True, prefix='.screenflux-store-')
