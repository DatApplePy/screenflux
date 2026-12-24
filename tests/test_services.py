import unittest
from dataclasses import replace
from unittest.mock import Mock

from screenswitch.backends.demo import DemoBackend
from screenswitch.errors import DisplayError
from screenswitch.services.display_service import DisplayService
from screenswitch.services.profile_service import can_apply, capture, create_current_profile


class TestDisplayService(unittest.TestCase):
    def setUp(self):
        self.backend = DemoBackend()
        self.service = DisplayService(self.backend)

    def test_prepare_does_not_change_displays(self):
        target = capture('Gaming', self.backend.outputs())
        target.settings[1].enabled = False
        change = self.service.prepare(target)
        self.assertEqual({o.name for o in self.backend.outputs() if o.enabled}, {'DP-1', 'DP-2'})
        self.assertEqual(change.target, target)

    def test_apply_and_rollback(self):
        target = capture('Gaming', self.backend.outputs())
        target.settings[1].enabled = False
        target.settings[0].properties = replace(target.settings[0].properties, brightness=.4)
        change = self.service.prepare(target)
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
        current = create_current_profile(self.backend.outputs())
        self.assertFalse(can_apply(current, self.backend.outputs()))
        self.assertEqual([s.priority for s in current.settings], [1, 2, 2])
        self.assertFalse(current.settings[-1].enabled)

    def test_profile_not_applicable_when_monitor_missing(self):
        profile = capture('Desk', self.backend.outputs())
        self.assertFalse(can_apply(profile, self.backend.outputs()[:1]))
        self.assertFalse(can_apply(None, self.backend.outputs()))
