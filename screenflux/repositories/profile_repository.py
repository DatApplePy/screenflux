from __future__ import annotations

import json
import os
from pathlib import Path

from ..models import Profile, ProfileType

CONFIG_HOME = Path(os.environ.get('XDG_CONFIG_HOME', str(Path.home() / '.config')))
CONFIG = CONFIG_HOME / 'screenflux' / 'profiles.json'
LEGACY_CONFIG = CONFIG_HOME / 'screenswitch' / 'profiles.json'
SCHEMA_VERSION = 1


class ProfileRepository:
    """Versioned JSON store; None is an explicitly in-memory demo store."""

    def __init__(self, path: Path | None = CONFIG, *, legacy_path: Path | None = None):
        self.path = path
        self.legacy_path = LEGACY_CONFIG if path == CONFIG and legacy_path is None else legacy_path

    def load(self) -> list[Profile]:
        if self.path is None:
            return []
        source = self.path
        if not source.exists() and self.legacy_path is not None:
            source = self.legacy_path
        if not source.exists():
            return []
        data = json.loads(source.read_text())
        if not isinstance(data, dict):
            raise ValueError('Invalid profile file')
        # v0.2.0 automatically wrote preferences even with no saved profiles.
        if 'schema_version' not in data and data.get('profiles') == []:
            return []
        if type(data.get('schema_version')) is not int or data['schema_version'] != SCHEMA_VERSION:
            raise ValueError('Unsupported profile schema; existing file will not be overwritten.')
        return [Profile.from_dict(p) for p in data['profiles']]

    def save(self, profiles: list[Profile]) -> None:
        if self.path is None:
            return
        self.load()  # refuse to overwrite corrupt or unsupported files
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_suffix('.tmp')
        payload = {'schema_version': SCHEMA_VERSION,
                   'profiles': [p.to_dict() for p in profiles if p.kind == ProfileType.CUSTOM]}
        temp.write_text(json.dumps(payload, indent=2, allow_nan=False) + '\n')
        os.replace(temp, self.path)
