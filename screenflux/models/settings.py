"""User preferences; independent of Qt, display profiles and runtime state."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

MIN_CONFIRMATION_TIMEOUT = 5
DEFAULT_CONFIRMATION_TIMEOUT = 15
MAX_CONFIRMATION_TIMEOUT = 30
LOG_LEVELS = ('DEBUG', 'INFO', 'WARNING', 'ERROR')


def _validate_bool(value: bool, name: str) -> None:
    if type(value) is not bool:
        raise ValueError(f'{name} must be a boolean.')


def _require_keys(data: object, keys: set[str], name: str) -> None:
    if not isinstance(data, dict) or set(data) != keys:
        raise ValueError(f'Invalid {name}; expected fields: {", ".join(sorted(keys))}.')


@dataclass(frozen=True)
class ConfirmationSettings:
    enabled: bool = True
    timeout: int = DEFAULT_CONFIRMATION_TIMEOUT

    def __post_init__(self) -> None:
        _validate_bool(self.enabled, 'Confirmation enabled')
        if (type(self.timeout) is not int
                or not MIN_CONFIRMATION_TIMEOUT <= self.timeout <= MAX_CONFIRMATION_TIMEOUT):
            raise ValueError(f'Confirmation timeout must be an integer between '
                             f'{MIN_CONFIRMATION_TIMEOUT} and {MAX_CONFIRMATION_TIMEOUT} seconds.')


@dataclass(frozen=True)
class QuickSwitcherSettings:
    show_display_count: bool = True
    show_keyboard_hints: bool = True
    show_incompatible_profiles: bool = False

    def __post_init__(self) -> None:
        _validate_bool(self.show_display_count, 'Show display count')
        _validate_bool(self.show_keyboard_hints, 'Show keyboard hints')
        _validate_bool(self.show_incompatible_profiles, 'Show incompatible profiles')


@dataclass(frozen=True)
class LoggingSettings:
    level: str = 'INFO'

    def __post_init__(self) -> None:
        if not isinstance(self.level, str) or self.level not in LOG_LEVELS:
            raise ValueError(f'Log level must be one of: {", ".join(LOG_LEVELS)}.')


@dataclass(frozen=True)
class Settings:
    confirmation: ConfirmationSettings = field(default_factory=ConfirmationSettings)
    quick_switcher: QuickSwitcherSettings = field(default_factory=QuickSwitcherSettings)
    logging: LoggingSettings = field(default_factory=LoggingSettings)

    def __post_init__(self) -> None:
        if not isinstance(self.confirmation, ConfirmationSettings):
            raise ValueError('Invalid confirmation settings.')
        if not isinstance(self.quick_switcher, QuickSwitcherSettings):
            raise ValueError('Invalid Quick Switcher settings.')
        if not isinstance(self.logging, LoggingSettings):
            raise ValueError('Invalid logging settings.')

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> Settings:
        _require_keys(data, {'confirmation', 'quick_switcher', 'logging'}, 'settings')
        _require_keys(data['confirmation'], {'enabled', 'timeout'}, 'confirmation settings')
        _require_keys(data['quick_switcher'], {'show_display_count', 'show_keyboard_hints',
                                              'show_incompatible_profiles'}, 'Quick Switcher settings')
        _require_keys(data['logging'], {'level'}, 'logging settings')
        return cls(ConfirmationSettings(**data['confirmation']),
                   QuickSwitcherSettings(**data['quick_switcher']),
                   LoggingSettings(**data['logging']))
