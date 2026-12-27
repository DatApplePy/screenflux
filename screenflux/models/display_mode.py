from dataclasses import dataclass
import math


@dataclass(frozen=True)
class DisplayMode:
    id: str
    width: int
    height: int
    refresh_rate: float
    preferred: bool = False

    def __post_init__(self):
        if not self.id or self.width <= 0 or self.height <= 0 or not math.isfinite(self.refresh_rate) or self.refresh_rate <= 0:
            raise ValueError('Invalid display mode')

    @property
    def label(self) -> str:
        return f'{self.width}x{self.height}@{self.refresh_rate:.2f}'

    def matches(self, other: 'DisplayMode', tolerance: float = 0.0001) -> bool:
        return (self.width, self.height) == (other.width, other.height) and abs(self.refresh_rate - other.refresh_rate) <= tolerance

    def same_spec(self, other: 'DisplayMode') -> bool:
        """Physical mode and preferred flag, ignoring regenerated runtime IDs."""
        return self.matches(other) and self.preferred == other.preferred

    def __str__(self):
        return self.label
