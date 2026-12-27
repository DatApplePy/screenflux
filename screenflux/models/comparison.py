"""Comparison and applicability rules for writable display properties."""
from .output import Output
from .output_settings import OutputSettings

HDR_ONLY = {'sdr_gamut', 'hdr_icc_profile', 'hdr_color_profile_source', 'max_brightness_override',
            'max_average_brightness_override', 'min_brightness_override'}
PERCENT = {'brightness', 'dimming', 'sharpness', 'sdr_gamut'}


def same_value(name: str, wanted, actual) -> bool:
    if name == 'scale' and wanted is not None and actual is not None:
        return abs(wanted - actual) <= .0001
    if name in PERCENT and actual is not None:
        return abs(wanted - actual) <= .0051
    if name == 'min_brightness_override' and actual is not None:
        return abs(wanted - actual) <= .00005
    return wanted == actual


def relevant_property(name: str, properties: OutputSettings) -> bool:
    return (getattr(properties, name) is not None
            and not (name == 'brightness' and properties.auto_brightness is True)
            and not (name in HDR_ONLY and properties.hdr is not True))


def supports_property(name: str, target: OutputSettings, output: Output) -> bool:
    """Live support, including HDR-only properties exposed after enabling HDR."""
    return (name in output.capabilities.supported or
            (name in HDR_ONLY and output.settings.hdr is not None and target.hdr is True))
