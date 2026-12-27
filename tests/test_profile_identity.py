import json
import stat
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from uuid import uuid4

from screenflux.backends.demo import DemoBackend
from screenflux.core.profile_manager import ProfileManager
from screenflux.core.quick_selection import QuickSelection
from screenflux.core.switch_transaction import SwitchResult, commit_switch
from screenflux.errors import DisplayError
from screenflux.repositories.profile_repository import ProfileRepository
from screenflux.repositories.state_repository import StateRepository, state_path_for
from screenflux.services.display_service import DisplayService
from screenflux.services.profile_service import capture


class TestStateRepository(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'state.json'
        self.repo = StateRepository(self.path)

    def test_missing_and_atomic_roundtrip(self):
        self.assertIsNone(self.repo.load())
        self.assertFalse(self.path.exists())
        profile_id = str(uuid4())
        self.repo.save(profile_id)
        self.assertEqual(self.repo.load(), profile_id)
        self.assertEqual(json.loads(self.path.read_text()), {'last_applied_profile_id': profile_id})
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)
        self.repo.save(None)
        self.assertIsNone(self.repo.load())

    def test_atomic_failure_preserves_previous_and_cleans_temp(self):
        self.repo.save(str(uuid4()))
        original = self.path.read_bytes()
        with patch('screenflux.storage.os.replace', side_effect=OSError('disk error')):
            with self.assertRaises(OSError):
                self.repo.save(str(uuid4()))
        self.assertEqual(self.path.read_bytes(), original)
        self.assertFalse(list(self.path.parent.glob('.screenflux-state-*')))

    def test_invalid_state_rejected(self):
        for raw in ('[]', '{}', '{"last_applied_profile_id": "invalid"}',
                    '{"last_applied_profile_id": null, "last_applied_profile_id": null}', ' ' * 4097):
            with self.subTest(raw=raw[:80]):
                self.path.write_text(raw)
                with self.assertRaises(ValueError):
                    self.repo.load()
                self.assertEqual(self.path.read_text(), raw)

    def test_demo_and_custom_path_are_isolated(self):
        self.assertIsNone(state_path_for(None))
        repository = StateRepository(None)
        profile_id = str(uuid4())
        repository.save(profile_id)
        self.assertEqual(repository.load(), profile_id)
        self.assertFalse(self.path.exists())
        self.assertEqual(state_path_for(self.path.with_name('profiles.json')), self.path)
        self.assertNotEqual(state_path_for(self.path), self.path)


class TestProfileIdentity(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.repo = ProfileRepository(self.root / 'profiles.json')
        self.backend = DemoBackend()
        self.development = capture('Development', self.backend.items)
        self.backend.items[-1].connected = False
        self.without_tv = capture('Without TV', self.backend.items)
        self.gaming = capture('Gaming', self.backend.items)
        self.gaming.settings[1].enabled = False
        self.repo.save([self.development, self.without_tv, self.gaming])
        self.manager = self.restart()
        self.path = self.root / 'state.json'

    def restart(self):
        manager = ProfileManager(DisplayService(self.backend), self.repo)
        manager.load()
        return manager

    def commit(self, profile, confirm=lambda: True, *, quick=False):
        original = self.manager.refresh().current if quick else None
        return commit_switch(self.manager, profile, original, confirm)

    def test_equivalent_profile_selected_and_persisted_without_display_write(self):
        self.assertEqual(self.manager.refresh().active, self.development)
        self.assertFalse(self.path.exists())
        raw = self.repo.path.read_bytes()
        confirm = Mock()
        with patch.object(self.backend, 'apply') as apply:
            self.assertEqual(self.commit(self.without_tv, confirm), SwitchResult.UNCHANGED)
            apply.assert_not_called()
            confirm.assert_not_called()
        self.assertEqual(self.repo.path.read_bytes(), raw)
        self.assertEqual(self.manager.refresh().active, self.without_tv)
        restarted = self.restart()
        self.assertEqual(restarted.refresh().active, self.without_tv)
        self.backend.items[-1].connected = True
        self.assertEqual(restarted.refresh().active, self.without_tv)
        self.assertEqual(restarted.last_applied_profile_id, self.without_tv.id)

    def test_quick_switch_cycles_between_equivalent_identities(self):
        self.commit(self.without_tv)
        selection = QuickSelection(self.manager.refresh(), self.manager.profiles)
        self.assertEqual(selection.profiles[selection.initial_index], self.without_tv)
        selection.activate(True)
        selection.cycle(-1)
        confirm = Mock()
        with patch.object(self.backend, 'apply') as apply:
            self.assertEqual(commit_switch(self.manager, selection.release(), selection.original, confirm), SwitchResult.UNCHANGED)
            apply.assert_not_called()
            confirm.assert_not_called()
        self.assertEqual(self.restart().refresh().active, self.development)

    def test_return_to_initial_selection_does_not_create_state_file(self):
        selection = QuickSelection(self.manager.refresh(), self.manager.profiles)
        selection.activate(True)
        selection.cycle()
        selection.cycle(-1)
        self.assertIsNone(selection.release())
        self.assertFalse(self.path.exists())

    def test_preferred_id_cannot_override_actual_display_state(self):
        self.commit(self.without_tv)
        self.backend.items[1].enabled = False
        self.assertEqual(self.restart().refresh().active, self.gaming)
        self.backend.items[0].position = (90, 90)
        self.assertIsNone(self.restart().refresh().active)
        self.assertEqual(self.restart().last_applied_profile_id, self.without_tv.id)

    def test_real_apply_remembers_only_after_keep(self):
        self.commit(self.without_tv)
        def confirm():
            self.assertEqual(self.manager.last_applied_profile_id, self.without_tv.id)
            self.assertEqual(StateRepository(self.path).load(), self.without_tv.id)
            return True
        self.assertEqual(self.commit(self.gaming, confirm, quick=True), SwitchResult.KEPT)
        self.assertEqual(self.restart().refresh().active, self.gaming)

    def test_revert_and_failed_apply_preserve_identity(self):
        self.commit(self.without_tv)
        raw = self.path.read_bytes()
        self.assertEqual(self.commit(self.gaming, lambda: False), SwitchResult.REVERTED)
        self.assertEqual(self.path.read_bytes(), raw)
        original_apply = self.manager.apply
        def fail(change):
            original_apply(change)
            raise DisplayError('readback mismatch')
        with patch.object(self.manager, 'apply', side_effect=fail):
            with self.assertRaisesRegex(DisplayError, 'Previous configuration restored'):
                self.commit(self.gaming)
        self.assertEqual(self.path.read_bytes(), raw)
        self.assertEqual(self.manager.refresh().active, self.without_tv)

    def test_failed_confirmation_and_failed_rollback_preserve_identity(self):
        self.commit(self.without_tv)
        raw = self.path.read_bytes()
        with self.assertRaisesRegex(DisplayError, 'Previous configuration restored'):
            self.commit(self.gaming, Mock(side_effect=RuntimeError('dialog failed')))
        with patch.object(self.manager, 'rollback', side_effect=DisplayError('gone')):
            with self.assertRaisesRegex(DisplayError, 'Could not restore'):
                self.commit(self.gaming, lambda: False)
        self.assertEqual(self.path.read_bytes(), raw)
        self.assertEqual(self.manager.last_applied_profile_id, self.without_tv.id)

    def test_stale_quick_noop_does_not_record_identity(self):
        self.commit(self.development)
        original = self.manager.refresh().current
        self.backend.items[-1].connected = True
        with self.assertRaisesRegex(DisplayError, 'changed while selecting'):
            commit_switch(self.manager, self.without_tv, original, Mock())
        self.assertEqual(StateRepository(self.path).load(), self.development.id)

    def test_rename_reorder_and_delete(self):
        self.commit(self.without_tv)
        raw = self.path.read_bytes()
        renamed = self.manager.rename_profile(self.without_tv.id, 'Travel')
        self.manager.reorder_profiles([self.gaming.id, self.development.id, renamed.id])
        self.assertEqual(self.restart().refresh().active, renamed)
        self.assertEqual(self.path.read_bytes(), raw)
        with patch.object(self.repo, 'save', side_effect=OSError('disk error')):
            with self.assertRaises(OSError):
                self.manager.delete(renamed.id)
        self.assertEqual(self.path.read_bytes(), raw)
        self.manager.delete(renamed.id)
        self.assertIsNone(StateRepository(self.path).load())
        self.assertEqual(self.restart().refresh().active, self.development)

    def test_corrupted_state_does_not_block_profiles_and_recovers_on_apply(self):
        self.path.write_text('broken')
        with self.assertLogs('screenflux.core.profile_manager', level='WARNING'):
            self.manager = self.restart()
        self.assertEqual(self.manager.refresh().active, self.development)
        self.assertIsNotNone(self.manager.state_warning)
        self.assertEqual(self.path.read_text(), 'broken')
        self.commit(self.without_tv)
        self.assertIsNone(self.manager.state_warning)
        self.assertEqual(StateRepository(self.path).load(), self.without_tv.id)

    def test_unknown_uuid_ignored(self):
        StateRepository(self.path).save(str(uuid4()))
        manager = self.restart()
        self.assertIsNone(manager.last_applied_profile_id)
        self.assertIsNone(StateRepository(self.path).load())
        self.assertEqual(manager.refresh().active, self.development)

    def test_failed_state_write_does_not_rollback_kept_display_change(self):
        self.commit(self.without_tv)
        with patch.object(self.manager.state_repository, 'save', side_effect=OSError('disk error')), \
             patch.object(self.manager, 'rollback') as rollback, \
             self.assertLogs('screenflux.core.profile_manager', level='WARNING'):
            self.assertEqual(self.commit(self.gaming), SwitchResult.KEPT)
            rollback.assert_not_called()
        self.assertEqual(self.manager.refresh().active, self.gaming)
        self.assertEqual(StateRepository(self.path).load(), self.without_tv.id)
        self.assertIsNotNone(self.manager.state_warning)
        self.commit(self.gaming)  # Retry persistence on the next explicit apply.
        self.assertIsNone(self.manager.state_warning)
        self.assertEqual(StateRepository(self.path).load(), self.gaming.id)

    def test_state_file_is_protected_from_export(self):
        self.commit(self.without_tv)
        raw = self.path.read_bytes()
        alias = self.root / 'alias.json'
        alias.symlink_to(self.path)
        for path in (self.path, alias):
            with self.assertRaises(ValueError):
                self.manager.export_profile(self.development.id, path, overwrite=True)
        self.assertEqual(self.path.read_bytes(), raw)
