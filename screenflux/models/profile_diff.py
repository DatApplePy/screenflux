"""Structured, read-only configuration comparison results."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class ChangeKind(str, Enum):
    CHANGED = 'Changed'
    UNAVAILABLE = 'Unavailable / unknown'
    INFORMATIONAL = 'Informational'


@dataclass(frozen=True)
class PropertyChange:
    output_key: str
    output_name: str
    property_name: str
    current_value: object
    target_value: object
    kind: ChangeKind
    reason: str = ''
