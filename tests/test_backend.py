import json
import subprocess
import tempfile
from pathlib import Path
import unittest
from dataclasses import replace
from copy import deepcopy
from unittest.mock import patch

from screenflux.backends.demo import DemoBackend
from screenflux.backends.kscreen import KScreenBackend
from screenflux.backends.kscreen_command import build_command, verify_profile
from screenflux.models.mode_selection import resolve_mode
from screenflux.backends.kscreen_parser import parse_outputs, parse_json, merge_outputs
from screenflux.errors import DisplayError
from screenflux.models import Profile
from screenflux.services.profile_service import capture

# Compact fixture retaining the duplicate modes and disabled priority seen on the real setup.
FIXTURE = '''Output: 1 HDMI-A-1 tv-uuid
        disabled
        connected
        priority 2
        HDMI
        replication source:0
        Modes: 1:1920x1080@60.00! 2:1920x1080@60.00* 3:1920x1080@59.94
        Custom modes: None
        Geometry: 3640,318 1920x1080
        Scale: 1
        Rotation: 1
        Overscan: 0
        Vrr: incapable
        RgbRange: Automatic
        HDR: disabled
        Wide Color Gamut: disabled
        ICC profile: none
        Color profile source: sRGB
        Color power preference: prefer efficiency and performance
        Brightness control: supported, set to 100% and dimming to 100%
        Color resolution: automatic (10), range: [8; 16] bits per color
Output: 2 DP-2 side-uuid
        enabled
        connected
        priority 2
        DisplayPort
        replication source:0
        Modes: 27:1920x1080@60.00! 28:1920x1080@143.85*
        Custom modes: None
        Geometry: 2560,0 1080x1920
        Scale: 1
        Rotation: 8
        Overscan: 0
        Vrr: Never
        RgbRange: Automatic
        HDR: incapable
        Wide Color Gamut: incapable
        ICC profile: none
        Color profile source: sRGB
        Brightness control: supported, set to 80% and dimming to 100%
        DDC/CI: allowed
        Color resolution: automatic (10), range: [8; 16] bits per color
Output: 3 DP-1 main-uuid
        enabled
        connected
        priority 1
        DisplayPort
        replication source:0
        Modes: 69:2560x1440@59.95! 70:2560x1440@165.08*
        Custom modes: None
        Geometry: 0,318 2560x1440
        Scale: 1
        Rotation: 1
        Overscan: 0
        Vrr: Automatic
        RgbRange: Automatic
        HDR: disabled
        Wide Color Gamut: disabled
        ICC profile: none
        Color profile source: sRGB
        Color power preference: prefer efficiency and performance
        Brightness control: supported, set to 65% and dimming to 100%
        DDC/CI: allowed
        Color resolution: automatic (10), range: [8; 16] bits per color
'''


def json_fixture():
    result = []
    for o in parse_outputs(FIXTURE):
        result.append(dict(id=o.runtime_id, name=o.name, enabled=o.enabled, connected=o.connected,
            priority=o.priority, rotation=o.rotation, replicationSource=o.mirror, scale=o.scale,
            pos=dict(x=o.position[0], y=o.position[1]), preferredModes=[m.id for m in o.modes if m.preferred],
            currentModeId=o.mode.id, brightness=o.settings.brightness, maxBpc=0, rgbRange=0,
            modes=[dict(id=m.id, name=f'{m.width}x{m.height}@{round(m.refresh_rate)}',
                        refreshRate={'28': 143.85499572753906, '70': 165.0800018310547}.get(m.id, m.refresh_rate),
                        size=dict(width=m.width, height=m.height)) for m in o.modes]))
        if o.settings.vrr_policy is not None:
            result[-1]['vrrPolicy'] = 2 if o.settings.vrr_policy == 'automatic' else 0
        if o.settings.hdr is not None:
            result[-1].update(hdr=False, wcg=False, **{'sdr-brightness': 426})
    return result


class TestBackend(unittest.TestCase):
    def setUp(self):
        self.outputs = merge_outputs(parse_outputs(FIXTURE), json_fixture())

    def test_merge_and_duplicate_mode_ids(self):
        tv, side, main = self.outputs
        self.assertEqual(tv.mode.id, '2')
        self.assertEqual([m.id for m in tv.modes], ['1', '2', '3'])
        self.assertEqual(side.mode.refresh_rate, 143.85499572753906)
        self.assertEqual(main.settings.sdr_brightness, 426)
        self.assertEqual(main.settings.brightness, .65)
        self.assertEqual(main.capabilities.bpc_range, (8, 16))
        self.assertIsNone(side.settings.hdr)
        self.assertEqual(tv.priority, side.priority)

    def test_inconsistent_snapshot(self):
        data = json_fixture()
        data[1]['priority'] = 1
        with self.assertRaises(DisplayError):
            merge_outputs(parse_outputs(FIXTURE), data)

    def test_mode_changed_between_queries(self):
        data = json_fixture()
        data[0]['currentModeId'] = '1'
        with self.assertRaises(DisplayError):
            merge_outputs(parse_outputs(FIXTURE), data)

    def test_noop_does_not_reorder_priorities(self):
        self.assertEqual(build_command(capture('Same', self.outputs), self.outputs), ['kscreen-doctor'])

    def test_priority_swap_and_properties(self):
        profile = capture('Swap', self.outputs)
        profile.settings[1].priority = 1
        profile.settings[2].priority = 2
        profile.settings[2].properties = replace(profile.settings[2].properties, brightness=.41,
            hdr=True, dimming=.8, max_bpc=10, vrr_policy='never', icc_profile='')
        cmd = build_command(profile, self.outputs)
        self.assertLess(cmd.index('output.DP-2.priority.1'), cmd.index('output.DP-1.priority.2'))
        self.assertNotIn('output.HDMI-A-1.priority.2', cmd)
        for arg in ('brightness.41', 'dimming.80', 'hdr.enable', 'maxbpc.10', 'vrrpolicy.never'):
            self.assertIn('output.DP-1.' + arg, cmd)

    def test_restore_exact_duplicate_mode(self):
        profile = capture('TV', self.outputs)
        profile.settings[0].enabled = True
        profile.settings[0].priority = 3
        cmd = build_command(profile, self.outputs)
        self.assertIn('output.HDMI-A-1.mode.2', cmd)

    def test_runtime_mode_id_changes(self):
        tv = self.outputs[0]
        wanted = tv.mode
        tv.modes = [replace(m, id='new-' + m.id) for m in tv.modes]
        self.assertEqual(resolve_mode(wanted, tv).id, 'new-2')

    def test_ambiguous_mode_refused(self):
        tv = self.outputs[0]
        wanted = tv.mode
        tv.modes = [replace(wanted, id='a'), replace(wanted, id='b')]
        with self.assertRaises(DisplayError):
            resolve_mode(wanted, tv)

    def test_invalid_capability_and_range(self):
        profile = capture('Test', self.outputs)
        profile.settings[1].properties = replace(profile.settings[1].properties, hdr=True)
        with self.assertRaises(DisplayError):
            build_command(profile, self.outputs)
        profile = capture('Test', self.outputs)
        profile.settings[2].properties = replace(profile.settings[2].properties, max_bpc=6)
        with self.assertRaises(DisplayError):
            build_command(profile, self.outputs)

    def test_verification_of_priority_and_properties(self):
        profile = capture('Desk', self.outputs)
        modes = {s.key: s.mode for s in profile.settings if s.enabled}
        verify_profile(profile, self.outputs, modes)
        self.outputs[2].priority = 2
        self.outputs[2].settings = replace(self.outputs[2].settings, brightness=.3)
        with self.assertRaisesRegex(DisplayError, 'priority.*brightness'):
            verify_profile(profile, self.outputs, modes)

    def test_missing_display(self):
        with self.assertRaises(DisplayError):
            build_command(capture('Desk', self.outputs), self.outputs[:-1])

    def test_omitted_inactive_display_is_noop(self):
        profile = capture('Desk', self.outputs[1:])
        self.assertEqual(build_command(profile, self.outputs), ['kscreen-doctor'])
        modes = {s.key: s.mode for s in profile.settings if s.enabled}
        verify_profile(profile, self.outputs, modes)

    def test_omitted_active_display_is_disabled_and_priorities_restored(self):
        profile = capture('Desk', self.outputs[1:])
        tv = self.outputs[0]
        tv.enabled = True
        tv.mirror = self.outputs[2].runtime_id
        command = build_command(profile, self.outputs)
        self.assertLess(command.index('output.HDMI-A-1.mirror.none'), command.index('output.HDMI-A-1.disable'))
        self.assertLess(command.index('output.HDMI-A-1.disable'), command.index('output.DP-1.priority.1'))
        self.assertFalse(any(arg.startswith('output.HDMI-A-1.') and arg not in (
            'output.HDMI-A-1.disable', 'output.HDMI-A-1.mirror.none') for arg in command))
        modes = {s.key: s.mode for s in profile.settings if s.enabled}
        with self.assertRaisesRegex(DisplayError, 'requested set'):
            verify_profile(profile, self.outputs, modes)
        after = deepcopy(self.outputs)
        after[0].enabled = False
        after[0].mirror = 0
        backend = KScreenBackend()
        with patch.object(backend, 'outputs', side_effect=[self.outputs, after]), patch.object(backend, '_run') as run:
            backend.apply(profile)
            run.assert_called_once_with(command)

    def test_required_output_enabled_before_omitted_active_outputs_disabled(self):
        tv = self.outputs[0]
        profile = capture('TV only', [tv])
        profile.settings[0].enabled = True
        profile.settings[0].priority = 1
        command = build_command(profile, self.outputs)
        self.assertLess(command.index('output.HDMI-A-1.enable'), command.index('output.DP-1.disable'))
        self.assertLess(command.index('output.HDMI-A-1.enable'), command.index('output.DP-2.disable'))

    def test_readback_rejects_hotplug_even_if_new_output_disabled(self):
        before = self.outputs[1:]
        profile = capture('Desk', before)
        backend = KScreenBackend()
        with patch.object(backend, 'outputs', side_effect=[before, self.outputs]), patch.object(backend, '_run') as run:
            with self.assertRaisesRegex(DisplayError, 'topology changed'):
                backend.apply(profile)
            run.assert_not_called()

    def test_topology_guard_rejects_new_output_before_command(self):
        profile = capture('Desk', self.outputs[1:])
        backend = KScreenBackend()
        with patch.object(backend, 'outputs', return_value=self.outputs), patch.object(backend, '_run') as run:
            with self.assertRaisesRegex(DisplayError, 'topology changed'):
                backend.apply(profile, expected_connected={s.key for s in profile.settings})
            run.assert_not_called()

    def test_roundtrip(self):
        profile = capture('Desk', self.outputs)
        self.assertEqual(profile, Profile.from_dict(profile.to_dict()))

    def test_ansi_colored_output(self):
        self.assertEqual(len(parse_outputs(FIXTURE.replace('Output:', '\x1b[34mOutput:\x1b[0m'))), 3)

    def test_stderr_and_json(self):
        results = [subprocess.CompletedProcess([], 0, '', FIXTURE),
                   subprocess.CompletedProcess([], 0, json.dumps({'outputs': json_fixture()}), '')]
        with patch('screenflux.backends.kscreen.subprocess.run', side_effect=results):
            self.assertEqual(len(KScreenBackend().outputs()), 3)

    def test_retry_changed_snapshot(self):
        bad = json_fixture()
        bad[0]['priority'] = 42
        def result(value):
            return subprocess.CompletedProcess([], 0, value, '')
        results = [result(FIXTURE), result(json.dumps({'outputs': bad})),
                   result(FIXTURE), result(json.dumps({'outputs': json_fixture()}))]
        with patch('screenflux.backends.kscreen.subprocess.run', side_effect=results) as run:
            self.assertEqual(len(KScreenBackend().outputs()), 3)
            self.assertEqual(run.call_count, 4)

    def test_full_real_shape_fixture(self):
        fixtures = Path(__file__).parent / 'fixtures'
        outputs = merge_outputs(parse_outputs((fixtures/'three_monitors.txt').read_text()),
                                parse_json((fixtures/'three_monitors.json').read_text()))
        self.assertEqual([len(o.modes) for o in outputs], [26, 42, 37])
        self.assertEqual(outputs[0].mode.id, '2')
        self.assertAlmostEqual(outputs[2].mode.refresh_rate, 165.0800018310547)
        self.assertEqual(outputs[2].settings.sdr_brightness, 426)
        self.assertEqual(outputs[1].settings.ddc_ci_allowed, True)
        self.assertIsNone(outputs[1].settings.hdr)
        self.assertEqual(build_command(capture('Exact', outputs), outputs), ['kscreen-doctor'])

    def test_custom_modes_are_recorded(self):
        text = FIXTURE.replace('Custom modes: None', 'Custom modes:\n                0: 1600x900@60.00 (reduced blanking)\n                1: 1280x720@61.00', 1)
        output = parse_outputs(text)[0]
        self.assertEqual(output.custom_modes, '0: 1600x900@60.00 (reduced blanking)\n1: 1280x720@61.00')

    def test_hdr_properties_parse_and_format(self):
        text = FIXTURE.replace('HDR: disabled', 'HDR: enabled\n        SDR brightness: 200 nits\n        SDR gamut wideness: 25%\n        Peak brightness: 500 nits, overridden with: 600 nits\n        Max average brightness: 250 nits\n        Min brightness: 0.1 nits, overridden with: 0.0123 nits\n        HDR color profile source: EDID\n        HDR ICC profile: none')
        outputs = parse_outputs(text)
        profile = capture('HDR settings', outputs)
        s = profile.settings[2]
        s.properties = replace(s.properties, sdr_gamut=.5, max_brightness_override=0,
                               min_brightness_override=-1, max_average_brightness_override=300)
        cmd = build_command(profile, outputs)
        for arg in ('sdrGamut.50', 'maxBrightnessOverride.disable', 'minBrightnessOverride.disable', 'maxAverageBrightnessOverride.300'):
            self.assertIn('output.DP-1.' + arg, cmd)

    def test_icc_path_and_automatic_bpc(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'profile.with.dots.icc'
            path.touch()
            main = self.outputs[2]
            main.settings = replace(main.settings, max_bpc=10)
            profile = capture('ICC', self.outputs)
            profile.settings[2].properties = replace(main.settings, icc_profile=str(path), color_profile_source='ICC', max_bpc=0)
            cmd = build_command(profile, self.outputs)
            self.assertIn(f'output.DP-1.iccprofile.{path}', cmd)
            self.assertIn('output.DP-1.maxbpc.automatic', cmd)

    def test_zero_and_false_are_not_missing(self):
        main = self.outputs[2]
        main.settings = replace(main.settings, hdr=True, brightness=.65)
        profile = capture('Dim', self.outputs)
        profile.settings[2].properties = replace(main.settings, hdr=False, brightness=0.0)
        cmd = build_command(profile, self.outputs)
        self.assertIn('output.DP-1.hdr.disable', cmd)
        self.assertIn('output.DP-1.brightness.0', cmd)

    def test_bad_output(self):
        with self.assertRaises(DisplayError):
            parse_outputs('')
        with self.assertRaises(DisplayError):
            parse_json('abc')

    def test_cli_zero_exit_failure(self):
        with patch('screenflux.backends.kscreen.subprocess.run',
                   return_value=subprocess.CompletedProcess([], 0, 'applying config failed! test', '')):
            with self.assertRaises(DisplayError):
                KScreenBackend()._run(['kscreen-doctor', 'output.DP-1.enable'])
