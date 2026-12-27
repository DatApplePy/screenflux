from __future__ import annotations

import json
import os
from pathlib import Path
from uuid import uuid4

from ..models import Profile, ProfileType
from ..models.profile import validate_saved_profiles
from ..services.profile_validation import decode_profile, validate_snapshot
from ..storage import parse_json_strict, write_atomic

CONFIG_HOME = Path(os.environ.get('XDG_CONFIG_HOME', str(Path.home() / '.config')))
CONFIG = CONFIG_HOME / 'screenflux' / 'profiles.json'
SCHEMA_VERSION = 2


class ProfileRepository:
    """Versioned JSON store; None is an explicitly in-memory demo store."""

    def __init__(self, path: Path | None = CONFIG):
        self.path = path

    def load(self) -> list[Profile]:
        profiles, needs_upgrade = self._read()
        if needs_upgrade:
            # The caller holds the shared ScreenFlux instance lock. Upgrade the
            # current v0.4 file once, so identities are stable across launches.
            self._write(profiles)
        return profiles

    def _read(self) -> tuple[list[Profile], bool]:
        if self.path is None or not self.path.exists():
            return [], False
        data = parse_json_strict(self.path.read_bytes())
        if not isinstance(data, dict):
            raise ValueError('Invalid profile file')
        version = data.get('schema_version')
        if type(version) is not int or version not in (1, SCHEMA_VERSION):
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
        profiles = [decode_profile(p, allow_missing_optional=True) for p in records]
        validate_saved_profiles(profiles)
        return profiles, version == 1

    def save(self, profiles: list[Profile]) -> None:
        profiles = [p for p in profiles if p.kind == ProfileType.CUSTOM]
        validate_saved_profiles(profiles)
        for profile in profiles:
            validate_snapshot(profile)
        if self.path is None:
            return
        self._read()  # refuse to overwrite corrupt or unsupported files
        self._write(profiles)

    def _write(self, profiles: list[Profile]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {'schema_version': SCHEMA_VERSION,
                   'profiles': [p.to_dict() for p in profiles]}
        raw = json.dumps(payload, indent=2, allow_nan=False) + '\n'
        write_atomic(self.path, raw.encode('utf-8'), overwrite=True, prefix='.screenflux-store-')
