"""Value vocabulary of saved display settings, independent of CLI encoding."""

BOOLEAN_PROPERTIES = {'hdr', 'wcg', 'auto_brightness', 'ddc_ci_allowed'}
PROPERTY_CHOICES = {
    'vrr_policy': {'never', 'always', 'automatic'},
    'rgb_range': {'automatic', 'full', 'limited'},
    'color_profile_source': {'sRGB', 'ICC', 'EDID'},
    'hdr_color_profile_source': {'ICC', 'EDID'},
    'color_power_preference': {'preferEfficiency', 'preferAccuracy'},
    'edr_policy': {'never', 'always'},
    'auto_rotate_policy': {'never', 'inTabletMode', 'always'},
}
INTEGER_BOUNDS = {'overscan': (0, 100), 'abm_level': (0, 4), 'sdr_brightness': (50, 10000)}

# KDE rotation values and their semantic names. The current CLI uses the names directly.
ROTATIONS = {1: 'none', 2: 'left', 4: 'inverted', 8: 'right', 16: 'flipped',
             32: 'flipped90', 64: 'flipped180', 128: 'flipped270'}
