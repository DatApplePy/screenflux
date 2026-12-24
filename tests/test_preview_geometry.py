import unittest
from dataclasses import replace

from screenswitch.backends.demo import DemoBackend
from screenswitch.models import DisplayMode
from screenswitch.services.preview_geometry import logical_size, preview_displays
from screenswitch.services.profile_service import capture


class TestPreviewGeometry(unittest.TestCase):
    def test_saved_profile_ignores_changed_live_resolution_and_position(self):
        outputs = DemoBackend().outputs()
        general = capture('General', outputs)
        changed = [replace(o, mode=DisplayMode('x', 1280, 720, 60), size=(720, 1280), position=(0, 0), scale=2, rotation=8) for o in outputs]
        preview = {item.setting.name: item for item in preview_displays(general, changed)}
        self.assertEqual(preview['DP-1'].size, (2560, 1440))
        self.assertEqual(preview['DP-1'].setting.position, (0, 318))
        self.assertEqual(preview['DP-2'].size, (1080, 1920))
        self.assertEqual(preview['DP-2'].setting.position, (2560, 0))
        self.assertNotIn('HDMI-A-1', preview)

    def test_rotation_and_fractional_scaling(self):
        self.assertEqual(logical_size(DisplayMode('70', 2560, 1440, 165.08), 1.25, 1), (2048, 1152))
        for rotation in (2, 8, 32, 128):
            self.assertEqual(logical_size(DisplayMode('70', 2560, 1440, 165.08), 1.25, rotation), (1152, 2048))
        for rotation in (1, 4, 16, 64):
            self.assertEqual(logical_size(DisplayMode('70', 2560, 1440, 165.08), 1.25, rotation), (2048, 1152))

    def test_disconnected_monitor_remains_in_saved_preview(self):
        outputs = DemoBackend().outputs()
        profile = capture('General', outputs)
        items = preview_displays(profile, [outputs[0]])
        self.assertEqual(len(items), 2)
        self.assertFalse(items[1].connected)
        self.assertEqual(items[1].size, (1080, 1920))

    def test_missing_mode_estimate_is_explicit(self):
        outputs = DemoBackend().outputs()
        profile = capture('General', outputs)
        profile.settings[0].mode = None
        self.assertTrue(preview_displays(profile, outputs)[0].estimated)
        self.assertEqual(preview_displays(profile, outputs)[0].size, (2560, 1440))
        self.assertTrue(preview_displays(profile, [])[0].estimated)

    def test_invalid_mode_or_scale(self):
        self.assertIsNone(logical_size(None, 1, 1))
        self.assertIsNone(logical_size(DisplayMode('2', 1920, 1080, 60), 0, 1))
