from dataclasses import dataclass


@dataclass(frozen=True)
class OutputSettings:
    """Optional writable properties. None means unavailable/unrecorded, not disabled."""
    overscan: int | None = None
    vrr_policy: str | None = None
    rgb_range: str | None = None
    hdr: bool | None = None
    wcg: bool | None = None
    icc_profile: str | None = None
    color_profile_source: str | None = None
    color_power_preference: str | None = None
    brightness: float | None = None
    dimming: float | None = None
    ddc_ci_allowed: bool | None = None
    max_bpc: int | None = None  # zero means automatic
    edr_policy: str | None = None
    sharpness: float | None = None
    auto_brightness: bool | None = None
    auto_rotate_policy: str | None = None
    abm_level: int | None = None
    sdr_brightness: int | None = None
    sdr_gamut: float | None = None
    hdr_icc_profile: str | None = None
    hdr_color_profile_source: str | None = None
    # Zero for max overrides, -1 for min override = explicitly disabled.
    max_brightness_override: int | None = None
    max_average_brightness_override: int | None = None
    min_brightness_override: float | None = None
