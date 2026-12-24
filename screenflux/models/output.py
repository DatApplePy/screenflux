from __future__ import annotations

from dataclasses import dataclass, field

from .display_mode import DisplayMode
from .output_settings import OutputSettings


@dataclass(frozen=True)
class OutputCapabilities:
    supported: tuple[str, ...] = ()
    bpc_range: tuple[int, int] | None = None
    connector_type: str = ''
    physical_size_mm: tuple[int, int] | None = None
    unsupported: tuple[str, ...] = ()


@dataclass
class Output:
    name: str
    uuid: str = ''
    enabled: bool = False
    connected: bool = False
    priority: int = 0
    mode: DisplayMode | None = None
    modes: list[DisplayMode] = field(default_factory=list)
    position: tuple[int, int] = (0, 0)
    size: tuple[int, int] = (0, 0)
    scale: float = 1.0
    rotation: int = 1
    mirror: int = 0
    runtime_id: int = 0
    settings: OutputSettings = field(default_factory=OutputSettings)
    capabilities: OutputCapabilities = field(default_factory=OutputCapabilities)
    custom_modes: str | None = None
    follow_preferred_mode: bool | None = None

    @property
    def key(self) -> str:
        return self.uuid or self.name

    @property
    def label(self) -> str:
        return f'{self.name} · {self.mode or "unknown mode"}'
