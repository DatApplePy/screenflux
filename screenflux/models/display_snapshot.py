"""Full, transient display state; not a persistable profile."""
from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

from .profile import Profile
from .profile_type import ProfileType
from .setting import Setting


@dataclass
class DisplaySnapshot:
    """All connected displays, including disabled ones, at one observation."""

    settings: list[Setting]
    name: str = 'Current'

    # The read-only Current row shares presentation metadata with saved
    # profiles, but has no editable identity or serialization method.
    kind: ClassVar[ProfileType] = ProfileType.CURRENT
    id: ClassVar[None] = None
    icon: ClassVar[None] = None
    description: ClassVar[None] = None


DisplayConfiguration = Profile | DisplaySnapshot
