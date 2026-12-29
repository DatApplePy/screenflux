import unittest
from dataclasses import replace
from unittest.mock import Mock

from screenflux.backends.demo import DemoBackend
from screenflux.errors import DisplayError
from screenflux.services.display_service import DisplayChange, DisplayService
from screenflux.services.profile_service import can_apply, capture, capture_snapshot


class TestDisplayService(unittest.TestCase):
    def setUp(self):
        self.backend = DemoBackend()
        self.service = DisplayService(self.backend)

    def test_snapshot_does_not_change_displays(self):
        target = capture('Gaming', self.backend.outputs())
        del target.settings[1]
        change = DisplayChange(self.service.snapshot('Previous configuration'), target)
        self.assertEqual({o.name for o in self.backend.outputs() if o.enabled}, {'DP-1', 'DP-2'})
        self.assertEqual(change.target, target)
        self.assertTrue(change.previous.settings[1].enabled)
        self.assertEqual([s.name for s in change.target.settings], ['DP-1'])

    def test_apply_and_rollback(self):
        target = capture('Gaming', self.backend.outputs())
        del target.settings[1]
        target.settings[0].properties = replace(target.settings[0].properties, brightness=.4)
        change = DisplayChange(self.service.snapshot('Previous configuration'), target)
        self.service.apply(change)
        self.assertEqual({o.name for o in self.backend.outputs() if o.enabled}, {'DP-1'})
        self.assertEqual(self.backend.items[0].settings.brightness, .4)
        self.service.rollback(change)
        self.assertEqual({o.name for o in self.backend.outputs() if o.enabled}, {'DP-1', 'DP-2'})
        self.assertEqual(self.backend.items[0].settings.brightness, .65)

    def test_no_connected_displays(self):
        backend = Mock()
        backend.outputs.return_value = []
        with self.assertRaises(DisplayError):
            DisplayService(backend).connected_outputs()

    def test_current_includes_disabled_outputs_and_exact_priorities(self):
        current = capture_snapshot(self.backend.outputs())
        self.assertFalse(can_apply(current, self.backend.outputs()))
        self.assertEqual([s.priority for s in current.settings], [1, 2, 2])
        self.assertFalse(current.settings[-1].enabled)

    def test_snapshot_and_profile_have_distinct_activation_semantics(self):
        from screenflux.models import DisplaySnapshot, Profile
        snapshot = self.service.snapshot()
        profile = capture('Development', self.backend.outputs())
        self.assertIsInstance(snapshot, DisplaySnapshot)
        self.assertIsInstance(profile, Profile)
        self.assertEqual(len(snapshot.settings), 3)
        self.assertEqual(len(profile.settings), 2)
        self.assertFalse(hasattr(snapshot, 'to_dict'))
        self.assertTrue(all('enabled' not in s for s in profile.to_dict()['settings']))
        self.backend.items[-1].enabled = True
        self.assertFalse(snapshot.settings[-1].enabled)
        self.assertEqual(len(profile.settings), 2)

    def test_profile_not_applicable_when_monitor_missing(self):
        profile = capture('Desk', self.backend.outputs())
        self.assertFalse(can_apply(profile, self.backend.outputs()[:1]))
        self.assertFalse(can_apply(None, self.backend.outputs()))

    def test_implicit_disable_and_rollback_restore_original_output(self):
        main, side, tv = self.backend.items
        target = capture('Without TV', [main, side])
        tv.enabled = True
        change = DisplayChange(self.service.snapshot('Previous configuration'), target)
        self.service.apply(change)
        self.assertFalse(tv.enabled)
        self.assertNotIn(tv.key, {s.key for s in target.settings})
        self.service.rollback(change)
        self.assertTrue(tv.enabled)

    def test_hotplug_between_prepare_and_apply_refuses_to_disable_new_output(self):
        main, side, tv = self.backend.items
        tv.connected = False
        target = capture('Without TV', self.backend.items)
        change = DisplayChange(self.service.snapshot('Previous configuration'), target)
        tv.connected = tv.enabled = True
        with self.assertRaisesRegex(DisplayError, 'topology changed'):
            self.service.apply(change)
        with self.assertRaisesRegex(DisplayError, 'newly connected'):
            self.service.rollback(change)
        self.assertTrue(tv.enabled)

    def test_rollback_allows_unplugged_previous_disabled_output(self):
        target = capture('Gaming', self.backend.items)
        del target.settings[1]
        change = DisplayChange(self.service.snapshot('Previous configuration'), target)
        self.service.apply(change)
        self.backend.items[-1].connected = False
        self.service.rollback(change)
        self.assertTrue(self.backend.items[1].enabled)
