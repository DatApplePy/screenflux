import unittest
from dataclasses import replace

from screenflux.backends.demo import DemoBackend
from screenflux.errors import DisplayError
from screenflux.models.display_state import DisplayAction as Action, DisplayState as State, activation_plan, resolve_display_action
from screenflux.services.profile_service import can_apply, capture


class TestDisplayState(unittest.TestCase):
    def test_all_nine_transitions(self):
        expected = {
            State.ACTIVE: (Action.NO_OP, Action.DISABLE, Action.DISABLE),
            State.INACTIVE: (Action.ENABLE, Action.NO_OP, Action.NO_OP),
            State.DISCONNECTED: (Action.ERROR, Action.NO_OP, Action.NO_OP),
        }
        for state, actions in expected.items():
            for desired, action in zip((True, False, None), actions):
                with self.subTest(state=state, desired=desired):
                    self.assertIs(resolve_display_action(state, desired), action)

    def test_live_state_disconnected_takes_precedence(self):
        output = DemoBackend().items[0]
        self.assertIs(State.from_output(output), State.ACTIVE)
        self.assertIs(State.from_output(replace(output, enabled=False)), State.INACTIVE)
        self.assertIs(State.from_output(replace(output, connected=False)), State.DISCONNECTED)
        self.assertIs(State.from_output(None), State.DISCONNECTED)

    def test_plan_covers_omitted_connected_outputs(self):
        backend = DemoBackend()
        main, side, tv = backend.items
        profile = capture('Main', [main, tv])
        self.assertEqual(activation_plan(profile, backend.items), {
            main.key: Action.NO_OP, side.key: Action.DISABLE, tv.key: Action.NO_OP,
        })
        tv.connected = False
        self.assertNotIn(tv.key, activation_plan(profile, backend.items))
        self.assertTrue(can_apply(profile, backend.items))
        main.connected = False
        self.assertFalse(can_apply(profile, backend.items))
        with self.assertRaisesRegex(DisplayError, 'required display'):
            activation_plan(profile, backend.items)

    def test_duplicate_and_empty_active_sets_are_rejected(self):
        backend = DemoBackend()
        profile = capture('Desk', backend.items)
        self.assertFalse(can_apply(profile, [*backend.items, backend.items[0]]))
        profile.settings.append(profile.settings[0])
        self.assertFalse(can_apply(profile, backend.items))
        profile.settings = [s for s in profile.settings if not s.enabled]
        self.assertFalse(can_apply(profile, backend.items))
