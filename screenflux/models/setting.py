from __future__ import annotations

from dataclasses import dataclass, field

from .display_mode import DisplayMode
from .output_settings import OutputSettings
from .output import OutputCapabilities


@dataclass
class Setting:
    key: str
    name: str
    enabled: bool
    priority: int
    mode: DisplayMode | None
    position: tuple[int, int]
    scale: float
    rotation: int
    mirror_key: str = ''
    properties: OutputSettings = field(default_factory=OutputSettings)
    custom_modes: str | None = None  # recorded; not recreated automatically
    follow_preferred_mode: bool | None = None  # recorded; no verified CLI setter
    capabilities: OutputCapabilities = field(default_factory=OutputCapabilities)  # capture metadata

    @classmethod
    def from_dict(cls, data: dict) -> Setting:
        values = dict(data)
        values['mode'] = DisplayMode(**values['mode']) if values['mode'] is not None else None
        values['position'] = tuple(values['position'])
        values['properties'] = OutputSettings(**values.get('properties', {}))
        capabilities = dict(values.get('capabilities', {}))
        for key in ('supported', 'unsupported', 'bpc_range', 'physical_size_mm'):
            if key in capabilities and capabilities[key] is not None:
                capabilities[key] = tuple(capabilities[key])
        values['capabilities'] = OutputCapabilities(**capabilities)
        return cls(**values)
