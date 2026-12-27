import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PyQt6.QtCore import QPoint
from PyQt6.QtWidgets import QApplication, QDialog, QFileDialog, QMenu, QMessageBox

from screenflux.backends.demo import DemoBackend
from screenflux.gui.dialogs.profile_import import ProfileImportDialog
from screenflux.gui.window import Window
from screenflux.repositories.profile_repository import ProfileRepository
from screenflux.services.display_service import DisplayService
from screenflux.services.profile_exchange import read_profile, write_profile
from screenflux.services.profile_service import capture


class TestProfileExchangeGUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.backend = DemoBackend()
        self.profile = capture('General', self.backend.outputs())
        self.repo = ProfileRepository(self.root / 'profiles.json')
        self.repo.save([self.profile])
        self.window = Window(DisplayService(self.backend), self.repo, demo=True)
        self.addCleanup(self.window.close)
        self.path = self.root / 'incoming.json'
        write_profile(self.path, self.profile)

    def test_import_dialog_collision_validation(self):
        dialog = ProfileImportDialog(self.profile, self.window.manager.validate_name, as_copy=True)
        self.addCleanup(dialog.close)
        self.assertEqual(dialog.ok.text(), 'Import copy')
        self.assertFalse(dialog.ok.isEnabled())
        for name in ('general', 'Current', ''):
            dialog.name_edit.setText(name)
            self.assertFalse(dialog.ok.isEnabled())
        dialog.name_edit.setText('General copy')
        self.assertTrue(dialog.ok.isEnabled())
        dialog.accept()
        self.assertEqual(dialog.result(), QDialog.DialogCode.Accepted)

    def test_import_copy_selects_new_profile_and_does_not_apply(self):
        def confirm(dialog):
            self.assertTrue(dialog.as_copy)
            dialog.name_edit.setText('General copy')
            dialog.accept()
            return dialog.result()

        with patch.object(QFileDialog, 'getOpenFileName', return_value=(str(self.path), '')), \
             patch.object(ProfileImportDialog, 'exec', new=confirm), \
             patch.object(self.backend, 'apply') as apply:
            self.window.import_profile()
            apply.assert_not_called()
        profiles = self.repo.load()
        self.assertEqual(len(profiles), 2)
        self.assertEqual(profiles[0], self.profile)
        self.assertNotEqual(profiles[1].id, self.profile.id)
        self.assertEqual(profiles[1].settings, self.profile.settings)
        self.assertEqual(self.window.selected(), profiles[1])

    def test_import_different_hardware_retains_uuid_and_is_not_applicable(self):
        incoming = capture('Other', self.backend.outputs())
        incoming.settings[0].key = 'foreign-monitor'
        write_profile(self.path, incoming, overwrite=True)
        def confirm(dialog):
            self.assertFalse(dialog.as_copy)
            dialog.accept()
            return dialog.result()
        with patch.object(QFileDialog, 'getOpenFileName', return_value=(str(self.path), '')), \
             patch.object(ProfileImportDialog, 'exec', new=confirm), \
             patch.object(self.backend, 'apply') as apply:
            self.window.import_profile()
            apply.assert_not_called()
        self.assertEqual(self.window.selected(), incoming)
        self.assertFalse(self.window.apply_button.isEnabled())

    def test_cancel_import_and_invalid_file_never_write(self):
        raw = self.repo.path.read_bytes()
        with patch.object(QFileDialog, 'getOpenFileName', return_value=('', '')), \
             patch.object(self.repo, 'save') as save:
            self.window.import_profile()
            save.assert_not_called()
        with patch.object(QFileDialog, 'getOpenFileName', return_value=(str(self.path), '')), \
             patch.object(ProfileImportDialog, 'exec', return_value=QDialog.DialogCode.Rejected), \
             patch.object(self.repo, 'save') as save:
            self.window.import_profile()
            save.assert_not_called()
        self.path.write_text('{}')
        with patch.object(QFileDialog, 'getOpenFileName', return_value=(str(self.path), '')), \
             patch.object(ProfileImportDialog, 'exec') as confirm, \
             patch.object(QMessageBox, 'warning') as warning, \
             patch.object(self.repo, 'save') as save:
            self.window.import_profile()
            warning.assert_called_once()
            confirm.assert_not_called()
            save.assert_not_called()
        self.assertEqual(self.repo.path.read_bytes(), raw)

    def test_failed_import_save_preserves_selection(self):
        self.window.select_number(2)
        raw = self.repo.path.read_bytes()
        def confirm(dialog):
            dialog.name_edit.setText('Copy')
            dialog.accept()
            return dialog.result()
        with patch.object(QFileDialog, 'getOpenFileName', return_value=(str(self.path), '')), \
             patch.object(ProfileImportDialog, 'exec', new=confirm), \
             patch.object(self.repo, 'save', side_effect=OSError('disk error')), \
             patch.object(QMessageBox, 'warning') as warning:
            self.window.import_profile()
            warning.assert_called_once()
        self.assertEqual(self.window.selected(), self.profile)
        self.assertEqual(self.repo.path.read_bytes(), raw)

    def test_export_menu_targets_uuid_not_selection(self):
        destination = self.root / 'output'
        with patch.object(QMenu, 'popup'):
            self.window.open_profile_menu(self.profile.id, QPoint())
        menu = self.window.findChild(QMenu)
        self.window.select_number(1)  # Current
        with patch.object(QFileDialog, 'getSaveFileName', return_value=(str(destination), '')), \
             patch.object(self.backend, 'apply') as apply, patch.object(self.repo, 'save') as save:
            next(action for action in menu.actions() if action.text() == 'Export…').trigger()
            apply.assert_not_called()
            save.assert_not_called()
        self.assertEqual(read_profile(destination.with_suffix('.json')), self.profile)
        self.assertIsNone(self.window.selected().id)

    def test_export_overwrite_requires_confirmation(self):
        self.path.write_text('existing data')
        with patch.object(QFileDialog, 'getSaveFileName', return_value=(str(self.path), '')), \
             patch.object(QMessageBox, 'question', return_value=QMessageBox.StandardButton.No):
            self.window.export_profile(self.profile.id)
        self.assertEqual(self.path.read_text(), 'existing data')
        with patch.object(QFileDialog, 'getSaveFileName', return_value=(str(self.path), '')), \
             patch.object(QMessageBox, 'question', return_value=QMessageBox.StandardButton.Yes):
            self.window.export_profile(self.profile.id)
        self.assertEqual(read_profile(self.path), self.profile)

    def test_unavailable_storage_and_configurator_block_operations(self):
        with patch.object(QFileDialog, 'getOpenFileName') as open_file, \
             patch.object(QFileDialog, 'getSaveFileName') as save_file:
            self.window.export_profile(None)
            self.window.configurator_busy = True
            self.window.import_profile()
            self.window.export_profile(self.profile.id)
            self.window.configurator_busy = False
            self.window.storage_available = False
            self.window.import_profile()
            self.window.export_profile(self.profile.id)
            open_file.assert_not_called()
            save_file.assert_not_called()
