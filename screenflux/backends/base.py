from __future__ import annotations

from typing import Protocol

from ..models import Output, DisplayConfiguration


class Backend(Protocol):
    def outputs(self) -> list[Output]: ...
    def apply(self, profile: DisplayConfiguration, *, expected_connected: set[str] | None = None) -> None: ...
