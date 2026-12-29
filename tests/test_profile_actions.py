import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QDialog, QMenu, QMessageBox

from screenflux.backends.demo import DemoBackend
from screenflux.errors import DisplayError
from screenflux.gui.dialogs.icon_picker import IconPickerDialog
from screenflux.gui.dialogs.profile_rename import ProfileRenameDialog
from screenflux.gui.profile_icons import PROFILE_ICON_CHOICES, profile_icon
from screenflux.gui.profiles import ProfileRole
from screenflux.gui.window import Window
from screenflux.repositories.profile_repository import ProfileRepository
from screenflux.services.display_service import DisplayService
from screenflux.services.profile_service import capture


def select_icon(dialog, name):
    for row in range(dialog.choices.count()):
        if dialog.choices.item(row).data(Qt.ItemDataRole.UserRole) == name:
            dialog.choices.setCurrentRow(row)
            return
    raise AssertionError(f'Icon {name!r} not in picker')


class TestProfileActions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.backend = DemoBackend()
        self.saved = [capture(name, self.backend.outputs()) for name in ('General', 'tv', 'Gaming')]
        self.saved[1].icon = 'video-television'
        self.saved[1].description = 'Living room'
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = ProfileRepository(Path(self.tmp.name) / 'profiles.json')
        self.repo.save(self.saved)
        self.window = Window(DisplayService(self.backend), self.repo, demo=True)
        self.window.select_number(3)
        self.addCleanup(self.window.close)

    def test_rename_dialog_validates_case_only_duplicate_and_reserved(self):
        target = self.saved[1]
        dialog = ProfileRenameDialog(target.name, lambda n: self.window.manager.validate_name(n, excluding=target.id))
        self.addCleanup(dialog.close)
        self.assertEqual(dialog.name_edit.text(), 'tv')
        for name in ('', ' ', 'CURRENT', 'general'):
            dialog.name_edit.setText(name)
            self.assertFalse(dialog.ok.isEnabled(), name)
            self.assertTrue(dialog.error.text(), name)
            dialog.accept()
            self.assertNotEqual(dialog.result(), QDialog.DialogCode.Accepted)
        dialog.name_edit.setText('  Tv  ')
        self.assertTrue(dialog.ok.isEnabled())
        self.assertEqual(dialog.validated_name, 'Tv')
        QTest.mouseClick(dialog.ok, Qt.MouseButton.LeftButton)
        self.assertEqual(dialog.result(), QDialog.DialogCode.Accepted)

    def test_menu_rename_targets_uuid_and_preserves_selection(self):
        w = self.window
        target = self.saved[1]
        with patch.object(QMenu, 'popup'):
            w.open_profile_menu(target.id, QPoint())
        menu = w.findChild(QMenu)
        self.assertEqual([a.text() for a in menu.actions() if not a.isSeparator()],
                         ['Rename…', 'Update from Current…', 'Change icon…', 'Edit description…', 'Export…', 'Delete profile'])
        # The menu was opened for tv, but the current selection has changed.
        w.select_number(4)

        def rename(dialog):
            dialog.name_edit.setText('Tv')
            dialog.accept()
            return dialog.result()

        with patch.object(ProfileRenameDialog, 'exec', new=rename), \
             patch.object(self.backend, 'apply') as apply:
            menu.actions()[0].trigger()
            apply.assert_not_called()
        profiles = self.repo.load()
        self.assertEqual(profiles[1].name, 'Tv')
        self.assertEqual(profiles[1].id, target.id)
        self.assertEqual(profiles[1].settings, target.settings)
        self.assertEqual(profiles[1].icon, target.icon)
        self.assertEqual(profiles[1].description, target.description)
        self.assertEqual(profiles[0], self.saved[0])
        self.assertEqual(profiles[2], self.saved[2])
        self.assertEqual(w.selected().id, self.saved[2].id)
        self.assertEqual(w.list.model().index(2, 0).data(), 'Tv')

    def test_update_captures_after_confirmation_and_never_applies(self):
        w = self.window
        target = self.saved[1]

        def confirm(*args):
            self.assertEqual(args[-1], QMessageBox.StandardButton.No)
            # Change the backend only after the confirmation dialog opens.
            self.backend.items[1].enabled = False
            return QMessageBox.StandardButton.Yes

        with patch('screenflux.gui.window.QMessageBox.question', side_effect=confirm), \
             patch.object(self.backend, 'apply') as apply:
            w.update_profile(target.id)
            apply.assert_not_called()
        updated = self.repo.load()[1]
        self.assertEqual(updated.id, target.id)
        self.assertEqual(updated.name, target.name)
        self.assertEqual(updated.icon, target.icon)
        self.assertEqual(updated.description, target.description)
        self.assertEqual([s.name for s in updated.settings], ['DP-1'])
        self.assertEqual(w.selected(), updated)
        self.assertFalse(w.current.settings[1].enabled)
        self.assertTrue(w.list.currentIndex().data(ProfileRole.ACTIVE))
        self.assertEqual([p.id for p in self.repo.load()], [p.id for p in self.saved])

    def test_icon_picker_preselects_default_and_unknown_icon(self):
        for current in (None, 'video-television', 'custom-theme-icon-not-installed'):
            with self.subTest(current=current):
                dialog = IconPickerDialog('tv', current)
                self.addCleanup(dialog.close)
                self.assertEqual(dialog.selected_icon, current)
                expected_count = len(PROFILE_ICON_CHOICES) + int(current == 'custom-theme-icon-not-installed')
                self.assertEqual(dialog.choices.count(), expected_count)
                for row in range(dialog.choices.count()):
                    self.assertFalse(dialog.choices.item(row).icon().isNull())
                select_icon(dialog, None)
                QTest.mouseClick(dialog.ok, Qt.MouseButton.LeftButton)
                self.assertEqual(dialog.result(), QDialog.DialogCode.Accepted)
                self.assertIsNone(dialog.selected_icon)

    def test_icon_resolver_rejects_path_as_theme_name(self):
        with patch('screenflux.gui.profile_icons.QIcon.fromTheme') as from_theme:
            self.assertFalse(profile_icon('/tmp/unknown.svg').isNull())
            from_theme.assert_not_called()

    def test_change_icon_and_reset_preserve_other_metadata(self):
        w = self.window
        target = self.saved[1]
        for icon in ('input-gaming', None):
            def choose(dialog):
                select_icon(dialog, icon)
                dialog.accept()
                return dialog.result()
            with patch.object(IconPickerDialog, 'exec', new=choose), \
                 patch.object(self.backend, 'apply') as apply:
                w.change_profile_icon(target.id)
                apply.assert_not_called()
            updated = self.repo.load()[1]
            self.assertEqual(updated.icon, icon)
            self.assertEqual(updated.id, target.id)
            self.assertEqual(updated.settings, target.settings)
            self.assertEqual(updated.description, target.description)
            self.assertEqual(w.selected(), updated)
            self.assertFalse(w.list.currentIndex().data(Qt.ItemDataRole.DecorationRole).isNull())

    def test_description_set_and_clear_preserves_icon(self):
        w = self.window
        target = self.saved[1]
        for text, expected in [('  Movie setup\nLiving room  ', 'Movie setup\nLiving room'), ('  ', None)]:
            with patch('screenflux.gui.window.QInputDialog.getMultiLineText', return_value=(text, True)):
                w.edit_profile_description(target.id)
            updated = self.repo.load()[1]
            self.assertEqual(updated.description, expected)
            self.assertEqual(updated.icon, target.icon)
            self.assertEqual(updated.settings, target.settings)
            self.assertEqual(updated.id, target.id)

    def test_cancelled_and_noop_dialogs_do_not_write(self):
        w = self.window
        target = self.saved[1]
        raw = self.repo.path.read_bytes()
        with patch.object(self.repo, 'save') as save, \
             patch.object(ProfileRenameDialog, 'exec', return_value=QDialog.DialogCode.Rejected), \
             patch.object(IconPickerDialog, 'exec', return_value=QDialog.DialogCode.Rejected), \
             patch('screenflux.gui.window.QInputDialog.getMultiLineText', return_value=('changed', False)), \
             patch('screenflux.gui.window.QMessageBox.question', return_value=QMessageBox.StandardButton.No), \
             patch.object(self.backend, 'outputs') as outputs:
            w.rename_profile(target.id)
            w.update_profile(target.id)
            w.change_profile_icon(target.id)
            w.edit_profile_description(target.id)
            save.assert_not_called()
            outputs.assert_not_called()
        with patch.object(self.repo, 'save') as save, \
             patch.object(ProfileRenameDialog, 'exec', return_value=QDialog.DialogCode.Accepted), \
             patch.object(IconPickerDialog, 'exec', return_value=QDialog.DialogCode.Accepted), \
             patch('screenflux.gui.window.QInputDialog.getMultiLineText', return_value=(target.description, True)):
            w.rename_profile(target.id)
            w.change_profile_icon(target.id)
            w.edit_profile_description(target.id)
            save.assert_not_called()
        self.assertEqual(self.repo.path.read_bytes(), raw)

    def test_failed_update_capture_and_failed_metadata_write_preserve_state(self):
        w = self.window
        target = self.saved[1]
        raw = self.repo.path.read_bytes()
        with patch.object(self.backend, 'outputs', side_effect=DisplayError('display unavailable')), \
             patch('screenflux.gui.window.QMessageBox.question', return_value=QMessageBox.StandardButton.Yes), \
             patch('screenflux.gui.window.QMessageBox.warning') as warn:
            w.update_profile(target.id)
            warn.assert_called_once()
        with patch.object(self.repo, 'save', side_effect=OSError('disk error')), \
             patch('screenflux.gui.window.QInputDialog.getMultiLineText', return_value=('New description', True)), \
             patch('screenflux.gui.window.QMessageBox.warning') as warn:
            w.edit_profile_description(target.id)
            warn.assert_called_once()
        self.assertEqual(w.selected(), target)
        self.assertEqual(w.profiles, self.saved)
        self.assertEqual(self.repo.path.read_bytes(), raw)

    def test_failed_rename_update_and_icon_writes_preserve_state(self):
        w = self.window
        target = self.saved[1]
        raw = self.repo.path.read_bytes()

        def rename(dialog):
            dialog.name_edit.setText('Television')
            dialog.accept()
            return dialog.result()

        def choose(dialog):
            select_icon(dialog, 'input-gaming')
            dialog.accept()
            return dialog.result()

        with patch.object(self.repo, 'save', side_effect=OSError('disk error')), \
             patch.object(ProfileRenameDialog, 'exec', new=rename), \
             patch.object(IconPickerDialog, 'exec', new=choose), \
             patch('screenflux.gui.window.QMessageBox.question', return_value=QMessageBox.StandardButton.Yes), \
             patch('screenflux.gui.window.QMessageBox.warning') as warn:
            for handler in (w.rename_profile, w.update_profile, w.change_profile_icon):
                handler(target.id)
                self.assertEqual(w.selected(), target)
                self.assertEqual(self.repo.path.read_bytes(), raw)
            self.assertEqual(warn.call_count, 3)
        self.assertEqual(w.profiles, self.saved)

    def test_blocked_or_non_saved_actions_never_open_dialogs(self):
        w = self.window
        handlers = (w.rename_profile, w.update_profile, w.change_profile_icon, w.edit_profile_description)
        with patch('screenflux.gui.window.ProfileRenameDialog') as rename, \
             patch('screenflux.gui.window.IconPickerDialog') as icon, \
             patch('screenflux.gui.window.QInputDialog.getMultiLineText') as description, \
             patch('screenflux.gui.window.QMessageBox.question') as question:
            for handler in handlers:
                handler(None)
                handler('unknown')
            w.configurator_busy = True
            for handler in handlers:
                handler(self.saved[1].id)
            w.configurator_busy = False
            w.storage_available = False
            for handler in handlers:
                handler(self.saved[1].id)
            for prompt in (rename, icon, description, question):
                prompt.assert_not_called()
        self.assertEqual(self.repo.load(), self.saved)


if __name__ == '__main__':
    unittest.main()
