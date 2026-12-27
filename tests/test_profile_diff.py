import unittest
from dataclasses import replace

from screenflux.backends.demo import DemoBackend
from screenflux.models import DisplayMode
from screenflux.models.profile_diff import ChangeKind
from screenflux.services.profile_diff_service import ProfileDiffService
from screenflux.services.profile_service import capture, create_current_profile


class TestProfileDiff(unittest.TestCase):
    def setUp(self):
        self.backend = DemoBackend()
        self.target = capture('General', self.backend.outputs())
        self.service = ProfileDiffService()

    def compare(self):
        outputs = self.backend.outputs()
        return self.service.compare(create_current_profile(outputs), self.target, outputs)

    def changes(self, prop, key='demo-main'):
        return [c for c in self.compare() if c.property_name == prop and c.output_key == key]

    def test_equal_snapshots_and_profile_metadata_are_ignored(self):
        self.target.name = 'Renamed'
        self.target.icon = 'input-gaming'
        self.target.description = 'Different metadata'
        self.assertEqual(self.compare(), [])

    def test_runtime_mode_id_and_numeric_tolerance(self):
        output = self.backend.items[0]
        output.mode = replace(output.mode, id='regenerated')
        output.modes[0] = output.mode
        output.settings = replace(output.settings, brightness=.654)
        output.scale = 1.00005
        self.assertEqual(self.compare(), [])

    def test_duplicate_selectable_mode_is_not_ignored(self):
        output = self.backend.items[0]
        alternate = replace(output.mode, id='alternate')
        output.modes.append(alternate)
        output.mode = alternate
        [change] = self.changes('mode')
        self.assertEqual(change.kind, ChangeKind.CHANGED)
        self.assertIn('Distinct selectable mode', change.reason)

    def test_resolution_refresh_and_unavailable_mode(self):
        output = self.backend.items[0]
        output.mode = output.modes[1]
        [change] = self.changes('mode')
        self.assertEqual(change.kind, ChangeKind.CHANGED)
        self.assertEqual(change.target_value.width, 2560)
        self.target.settings[0].mode = DisplayMode('missing', 3840, 2160, 120)
        [change] = self.changes('mode')
        self.assertEqual(change.kind, ChangeKind.UNAVAILABLE)
        self.target.settings[0].mode = None
        self.assertEqual(self.changes('mode')[0].kind, ChangeKind.UNAVAILABLE)

    def test_topology_missing_enabled_and_disabled_displays(self):
        self.backend.items[0].connected = False
        self.backend.items[2].connected = False
        connection = {c.output_key: c for c in self.compare() if c.property_name == 'connection'}
        self.assertEqual(connection['demo-main'].kind, ChangeKind.UNAVAILABLE)
        self.assertEqual(connection['demo-tv'].kind, ChangeKind.INFORMATIONAL)

    def test_live_only_inactive_display_is_informational(self):
        self.target.settings.pop()
        [change] = self.changes('connection', 'demo-tv')
        self.assertEqual(change.kind, ChangeKind.INFORMATIONAL)
        self.assertEqual(change.target_value, 'Not in profile')

    def test_live_only_active_display_will_be_disabled(self):
        self.target.settings.pop()
        self.backend.items[-1].enabled = True
        [change] = [c for c in self.compare() if c.output_key == 'demo-tv']
        self.assertEqual(change.property_name, 'enabled')
        self.assertIs(change.current_value, True)
        self.assertIs(change.target_value, False)
        self.assertEqual(change.kind, ChangeKind.CHANGED)
        self.assertIn('not in this profile', change.reason)

    def test_disabled_target_fields_are_informational(self):
        self.target.settings[0].enabled = False
        self.target.settings[0].properties = replace(self.target.settings[0].properties, brightness=.1)
        self.target.settings[0].priority = 5
        self.assertEqual(self.changes('enabled')[0].kind, ChangeKind.CHANGED)
        self.assertEqual(self.changes('brightness')[0].kind, ChangeKind.INFORMATIONAL)
        self.assertEqual(self.changes('priority')[0].kind, ChangeKind.INFORMATIONAL)

    def test_changed_optional_values_preserve_false_and_zero(self):
        s = self.target.settings[0]
        s.properties = replace(s.properties, brightness=0, hdr=True)
        self.assertEqual(self.changes('brightness')[0].target_value, 0)
        self.assertEqual(self.changes('brightness')[0].kind, ChangeKind.CHANGED)
        self.assertIs(self.changes('hdr')[0].current_value, False)
        self.assertIs(self.changes('hdr')[0].target_value, True)

    def test_automatic_brightness_and_hdr_only_are_not_forced(self):
        s = self.target.settings[0]
        s.properties = replace(s.properties, auto_brightness=True, brightness=.1, sdr_gamut=.8)
        self.assertEqual(self.changes('brightness')[0].kind, ChangeKind.INFORMATIONAL)
        self.assertIn('Automatic brightness', self.changes('brightness')[0].reason)
        self.assertEqual(self.changes('sdr_gamut')[0].kind, ChangeKind.INFORMATIONAL)
        self.assertIn('HDR', self.changes('sdr_gamut')[0].reason)

    def test_unsupported_unknown_and_unrecorded_are_different(self):
        s = self.target.settings[0]
        s.properties = replace(s.properties, brightness=None, sharpness=.5)
        output = self.backend.items[0]
        output.capabilities = replace(output.capabilities, unsupported=('sharpness',))
        [change] = self.changes('sharpness')
        self.assertEqual(change.kind, ChangeKind.UNAVAILABLE)
        self.assertIn('unsupported', change.reason)
        self.assertIsNone(change.current_value)
        [brightness] = self.changes('brightness')
        self.assertEqual(brightness.kind, ChangeKind.INFORMATIONAL)
        self.assertIsNone(brightness.target_value)
        output.capabilities = replace(output.capabilities,
                                      supported=(*output.capabilities.supported, 'sharpness'), unsupported=())
        [change] = self.changes('sharpness')
        self.assertEqual(change.kind, ChangeKind.UNAVAILABLE)
        self.assertIn('not reported', change.reason)

    def test_mirror_uses_stable_key_and_invalid_source_is_unavailable(self):
        self.target.settings[1].mirror_key = 'demo-main'
        self.assertEqual(self.changes('mirror_key', 'demo-side')[0].kind, ChangeKind.CHANGED)
        self.target.settings[1].mirror_key = 'demo-tv'
        self.assertEqual(self.changes('mirror_key', 'demo-side')[0].kind, ChangeKind.UNAVAILABLE)

    def test_custom_modes_and_follow_preferred_are_not_recreated(self):
        target = self.target.settings[0]
        target.custom_modes = '1: 2560x1440@165.08'
        target.follow_preferred_mode = True
        self.assertEqual(self.changes('custom_modes')[0].kind, ChangeKind.UNAVAILABLE)
        self.assertEqual(self.changes('follow_preferred_mode')[0].kind, ChangeKind.INFORMATIONAL)

    def test_no_enabled_display_and_duplicate_identity_reported(self):
        for s in self.target.settings:
            s.enabled = False
        self.target.settings.append(self.target.settings[0])
        changes = {c.property_name: c for c in self.compare() if not c.output_key}
        self.assertEqual(changes['active_displays'].kind, ChangeKind.UNAVAILABLE)
        self.assertEqual(changes['topology'].kind, ChangeKind.UNAVAILABLE)


    def test_ddc_allowed_but_brightness_temporarily_unavailable(self):
        # The owner's observed PowerDevil issue: text reports unsupported
        # while the JSON snapshot may still expose a brightness value.
        from pathlib import Path
        from unittest.mock import patch
        from screenflux.backends.kscreen import KScreenBackend
        from screenflux.backends.kscreen_parser import merge_outputs, parse_json, parse_outputs
        from screenflux.errors import DisplayError

        fixtures = Path(__file__).parent / 'fixtures'
        text = (fixtures / 'three_monitors.txt').read_text()
        structured = parse_json((fixtures / 'three_monitors.json').read_text())
        healthy = merge_outputs(parse_outputs(text), structured)
        target = capture('General', healthy)
        broken_text = text.replace('Brightness control: supported, set to 65% and dimming to 100%',
                                   'Brightness control: unsupported')
        broken = merge_outputs(parse_outputs(broken_text), structured)
        main = next(o for o in broken if o.name == 'DP-1')
        self.assertTrue(main.settings.ddc_ci_allowed)
        self.assertIsNone(main.settings.brightness)
        self.assertIn('brightness', main.capabilities.unsupported)
        changes = self.service.compare(create_current_profile(broken), target, broken)
        brightness = next(c for c in changes if c.output_name == 'DP-1' and c.property_name == 'brightness')
        self.assertEqual(brightness.kind, ChangeKind.UNAVAILABLE)
        self.assertAlmostEqual(brightness.target_value, .65)
        backend = KScreenBackend()
        with patch.object(backend, 'outputs', return_value=broken), patch.object(backend, '_run') as command:
            with self.assertRaisesRegex(DisplayError, 'brightness is no longer available'):
                backend.apply(target)
            command.assert_not_called()
        self.assertEqual(self.service.compare(create_current_profile(healthy), target, healthy), [])


if __name__ == '__main__':
    unittest.main()
