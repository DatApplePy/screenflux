from __future__ import annotations

from typing import Protocol

from ..models import Output, Profile


class Backend(Protocol):
    def outputs(self) -> list[Output]: ...
    def apply(self, profile: Profile, *, expected_connected: set[str] | None = None) -> None: ...
