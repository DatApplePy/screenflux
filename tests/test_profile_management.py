import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import UUID

from screenflux.backends.demo import DemoBackend
from screenflux.core.profile_manager import ProfileManager
from screenflux.core.quick_selection import QuickSelection
from screenflux.repositories.profile_repository import ProfileRepository
from screenflux.services.display_service import DisplayService


class TestProfileManagement(unittest.TestCase):
    def setUp(self):
        self.backend = DemoBackend()
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = ProfileRepository(Path(self.tmp.name) / 'profiles.json')
        self.manager = ProfileManager(DisplayService(self.backend), self.repo)
        self.current = self.manager.refresh().current
        self.desk = self.manager.create_profile(
            self.current, 'General', icon='video-display', description='Everyday')
        self.tv = self.manager.create_profile(self.current, 'TV')

    def test_identity_current_and_copies(self):
        self.assertIsNone(self.current.id)
        self.assertEqual(UUID(self.desk.id).version, 4)
        self.assertNotEqual(self.desk.id, self.tv.id)
        copy = self.manager.create_profile(self.desk, 'Copy')
        self.assertNotIn(copy.id, (self.desk.id, self.tv.id))
        self.assertEqual(copy.settings, self.desk.settings)
        self.assertIsNot(copy.settings, self.desk.settings)
        self.assertEqual(self.repo.load(), self.manager.profiles)

    def test_rename_preserves_identity_metadata_and_position(self):
        renamed = self.manager.rename_profile(self.desk.id, '  Work ')
        self.assertEqual(renamed.name, 'Work')
        self.assertEqual(renamed.id, self.desk.id)
        self.assertEqual(renamed.settings, self.desk.settings)
        self.assertEqual(renamed.icon, self.desk.icon)
        self.assertEqual(renamed.description, self.desk.description)
        self.assertEqual(self.repo.load(), [renamed, self.tv])
        renamed_again = self.manager.rename_profile(self.desk.id, 'WORK')
        self.assertEqual(renamed_again.name, 'WORK')

    def test_invalid_names_rejected(self):
        for name in ('', '  ', 'current', ' CURRENT ', 'tV'):
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    self.manager.rename_profile(self.desk.id, name)
        self.assertEqual(self.repo.load(), [self.desk, self.tv])

    def test_update_captures_fresh_configuration_without_display_write(self):
        self.backend.items[1].enabled = False
        with patch.object(self.backend, 'apply') as apply:
            updated = self.manager.update_profile(self.desk.id)
            apply.assert_not_called()
        self.assertEqual(updated.id, self.desk.id)
        self.assertEqual(updated.name, self.desk.name)
        self.assertEqual(updated.icon, self.desk.icon)
        self.assertEqual(updated.description, self.desk.description)
        self.assertEqual([s.name for s in updated.settings], ['DP-1'])
        self.assertTrue(self.desk.settings[1].enabled)
        self.assertEqual(self.repo.load(), [updated, self.tv])

    def test_metadata_preserves_configuration_and_id(self):
        updated = self.manager.update_metadata(self.desk.id, icon='applications-games', description=None)
        self.assertEqual(updated.id, self.desk.id)
        self.assertEqual(updated.settings, self.desk.settings)
        self.assertEqual(updated.name, self.desk.name)
        self.assertEqual(updated.icon, 'applications-games')
        self.assertIsNone(updated.description)
        self.assertEqual(self.repo.load(), [updated, self.tv])

    def test_order_persisted_and_used_by_quick_switcher(self):
        self.manager.reorder_profiles([self.tv.id, self.desk.id])
        self.assertEqual(self.repo.load(), [self.tv, self.desk])
        state = self.manager.refresh()
        self.assertEqual(state.active.id, self.tv.id)
        quick = QuickSelection(state, self.manager.profiles)
        self.assertEqual([p.id for p in quick.profiles], [self.tv.id, self.desk.id])

    def test_invalid_order_or_unknown_id_rejected(self):
        for order in ([], [self.desk.id], [self.tv.id, self.tv.id],
                      [self.tv.id, None], [self.tv.id, 'unknown']):
            with self.subTest(order=order):
                with self.assertRaises(ValueError):
                    self.manager.reorder_profiles(order)
        for action in (lambda: self.manager.rename_profile(None, 'X'),
                       lambda: self.manager.update_profile('unknown'),
                       lambda: self.manager.delete(None),
                       lambda: self.manager.update_metadata('unknown', icon=None, description=None)):
            with self.assertRaises(ValueError):
                action()
        self.assertEqual(self.repo.load(), [self.desk, self.tv])

    def test_failed_mutations_do_not_change_in_memory_state_or_file(self):
        raw = self.repo.path.read_bytes()
        actions = [
            lambda: self.manager.rename_profile(self.desk.id, 'Work'),
            lambda: self.manager.update_profile(self.desk.id),
            lambda: self.manager.update_metadata(self.desk.id, icon='tv', description=None),
            lambda: self.manager.reorder_profiles([self.tv.id, self.desk.id]),
            lambda: self.manager.delete(self.desk.id),
        ]
        for action in actions:
            with patch.object(self.repo, 'save', side_effect=OSError('disk failure')):
                with self.assertRaises(OSError):
                    action()
            self.assertEqual(self.manager.profiles, [self.desk, self.tv])
            self.assertEqual(self.repo.path.read_bytes(), raw)

    def test_delete_uses_id_even_after_rename(self):
        self.manager.rename_profile(self.desk.id, 'Work')
        self.manager.delete(self.desk.id)
        self.assertEqual(self.repo.load(), [self.tv])


if __name__ == '__main__':
    unittest.main()
