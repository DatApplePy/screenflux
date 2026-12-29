from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import ClassVar
from uuid import UUID, uuid4

from .setting import Setting
from .profile_type import ProfileType


@dataclass
class Profile:
    """Desired active displays; absence requests that an output be disabled."""

    name: str
    settings: list[Setting]
    kind: ClassVar[ProfileType] = ProfileType.CUSTOM
    id: str | None = None
    icon: str | None = None
    description: str | None = None

    def __post_init__(self) -> None:
        if any(s.enabled is not True for s in self.settings):
            raise ValueError('Saved profiles may only contain enabled displays.')
        if self.id is None:
            self.id = str(uuid4())
        else:
            validate_profile_id(self.id)

    def to_dict(self) -> dict:
        # Membership represents activation; never silently serialize an
        # invalid disabled record as an active one.
        if any(s.enabled is not True for s in self.settings):
            raise ValueError('Saved profiles may only contain enabled displays.')
        data = asdict(self)
        for setting in data['settings']:
            del setting['enabled']
        return data

    @classmethod
    def from_dict(cls, data: dict) -> Profile:
        profile_id = data['id']
        validate_profile_id(profile_id)
        if not isinstance(data['settings'], list):
            raise ValueError('Invalid profile settings.')
        if any(not isinstance(s, dict) or 'enabled' in s for s in data['settings']):
            raise ValueError('Saved display records must not include an enabled field.')
        return cls(data['name'], [Setting.from_dict({**s, 'enabled': True}) for s in data['settings']],
                   id=profile_id, icon=data.get('icon'), description=data.get('description'))


def validate_profile_id(value: str) -> None:
    if not isinstance(value, str):
        raise ValueError('Invalid profile UUID.')
    try:
        parsed = UUID(value)
    except ValueError as exc:
        raise ValueError('Invalid profile UUID.') from exc
    if value != str(parsed) or parsed.int == 0:
        raise ValueError('Invalid profile UUID.')


def normalize_profile_name(name: str) -> str:
    if not isinstance(name, str):
        raise ValueError('Profile name must be text.')
    name = name.strip()
    if not name or name.casefold() == 'current':
        raise ValueError('Profile name is empty or reserved.')
    return name


def validate_saved_profiles(profiles: list[Profile]) -> None:
    names = set()
    ids = set()
    for profile in profiles:
        if profile.kind != ProfileType.CUSTOM:
            raise ValueError('Only custom profiles can be saved.')
        validate_profile_id(profile.id)
        name = normalize_profile_name(profile.name)
        if name != profile.name or name.casefold() in names:
            raise ValueError(f'Invalid or duplicate profile name: {profile.name!r}.')
        if profile.id in ids:
            raise ValueError(f'Duplicate profile UUID: {profile.id}.')
        for value in (profile.icon, profile.description):
            if value is not None and not isinstance(value, str):
                raise ValueError('Profile metadata must be text or null.')
        names.add(name.casefold())
        ids.add(profile.id)
