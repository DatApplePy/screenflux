import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from screenflux.backends.demo import DemoBackend
from screenflux.core.profile_manager import ProfileManager
from screenflux.core.profile_matcher import matches_profile, matches_snapshot
from screenflux.errors import DisplayError
from screenflux.repositories.profile_repository import ProfileRepository
from screenflux.services.display_service import DisplayService
from screenflux.services.profile_service import capture, capture_snapshot


class TestCore(unittest.TestCase):
    def setUp(self):
        self.backend = DemoBackend()
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = ProfileRepository(Path(self.tmp.name) / 'profiles.json')
        self.manager = ProfileManager(DisplayService(self.backend), self.repo)
        self.manager.load()

    def test_match_ignores_runtime_ids_and_inactive_properties(self):
        p = capture('General', self.backend.outputs())
        o = self.backend.items[0]
        o.mode = replace(o.mode, id='new')
        o.modes[0] = o.mode
        o.runtime_id = 99
        self.backend.items[-1].priority = 9
        self.assertTrue(matches_profile(p, self.backend.outputs()))
        o.settings = replace(o.settings, brightness=.2)
        self.assertFalse(matches_profile(p, self.backend.outputs()))

    def test_match_rejects_topology_and_priority_change(self):
        p = capture('General', self.backend.outputs())
        # A missing active output remains a mismatch.
        self.assertFalse(matches_profile(p, [self.backend.items[0], self.backend.items[2]]))
        # An omitted inactive output does not prevent an ordinary match.
        without_tv = capture('Without TV', self.backend.outputs()[:2])
        self.assertTrue(matches_profile(without_tv, self.backend.outputs()))
        self.assertFalse(matches_snapshot(capture_snapshot(self.backend.outputs()[:2]), self.backend.outputs()))
        self.backend.items[-1].enabled = True
        self.assertFalse(matches_profile(without_tv, self.backend.outputs()))
        self.backend.items[-1].enabled = False
        self.backend.items[0].priority = 2
        self.assertFalse(matches_profile(p, self.backend.outputs()))

    def test_match_accepts_missing_omitted_output_only(self):
        p = capture('General', self.backend.outputs())
        original = capture_snapshot(self.backend.outputs())
        self.backend.items[-1].connected = False
        self.assertTrue(matches_profile(p, self.backend.outputs()))
        self.assertFalse(matches_snapshot(original, self.backend.outputs()))
        self.backend.items[-1].connected = True
        self.assertTrue(matches_profile(p, self.backend.outputs()))
        self.backend.items[-1].enabled = True
        self.assertFalse(matches_profile(p, self.backend.outputs()))

    def test_match_rejects_ambiguous_mode(self):
        p = capture('General', self.backend.outputs())
        o = self.backend.items[0]
        o.modes.append(replace(o.mode, id='duplicate'))
        o.mode = o.modes[-1]
        self.assertFalse(matches_profile(p, self.backend.outputs()))

    def test_create_match_update_delete(self):
        state = self.manager.refresh()
        self.assertIsNone(state.active)
        saved = self.manager.create_profile(state.current, 'General')
        self.assertEqual(self.manager.refresh().active, saved)
        self.assertEqual(self.repo.load(), [saved])
        with self.assertRaises(ValueError):
            self.manager.create_profile(state.current, 'general')
        with self.assertRaises(ValueError):
            self.manager.create_profile(state.current, 'Current')
        self.manager.update_profile(saved.id)
        self.assertEqual(len(self.manager.profiles), 1)
        self.manager.delete(saved.id)
        self.assertEqual(self.repo.load(), [])
        with self.assertRaises(ValueError):
            self.manager.delete(state.current.id)

    def test_failed_write_preserves_state(self):
        with patch.object(self.repo, 'save', side_effect=OSError('disk error')):
            with self.assertRaises(OSError):
                self.manager.create_profile(self.manager.refresh().current, 'General')
        self.assertEqual(self.manager.profiles, [])

    def test_prepare_rejects_fresh_topology_change(self):
        p = capture('General', self.backend.outputs())
        self.backend.items[1].connected = False
        with self.assertRaises(DisplayError):
            self.manager.prepare_switch(p)

    def test_apply_and_rollback(self):
        p = capture('Gaming', self.backend.outputs())
        del p.settings[1]
        self.manager.create_profile(p, p.name)
        change = self.manager.prepare_switch(p)
        self.manager.apply(change)
        self.assertEqual(self.manager.refresh().active.name, 'Gaming')
        self.manager.rollback(change)
        self.assertIsNone(self.manager.refresh().active)
