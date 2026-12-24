from __future__ import annotations

from dataclasses import asdict, dataclass

from .setting import Setting
from .profile_type import ProfileType


@dataclass
class Profile:
    name: str
    settings: list[Setting]
    kind: ProfileType = ProfileType.CUSTOM

    def to_dict(self) -> dict:
        data = asdict(self)
        data.pop("kind")  # The repository stores custom profiles only; Current is never persisted.
        return data

    @classmethod
    def from_dict(cls, data: dict) -> Profile:
        return cls(data['name'], [Setting.from_dict(s) for s in data['settings']])
