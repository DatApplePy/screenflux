import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication, QDialog, QDialogButtonBox, QLabel, QMessageBox

from screenflux.backends.demo import DemoBackend
from screenflux.gui.dialogs.settings_dialog import SettingsDialog
from screenflux.gui.window import Window
from screenflux.models.settings import (
    ConfirmationSettings, LoggingSettings, QuickSwitcherSettings, Settings,
)
from screenflux.repositories.profile_repository import ProfileRepository
from screenflux.repositories.settings_repository import SettingsRepository, settings_path_for
from screenflux.services.display_service import DisplayService
from screenflux.services.profile_service import capture


class TestSettingsDialog(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.save = Mock()
        self.original = Settings(ConfirmationSettings(False, 23),
                                 QuickSwitcherSettings(False, False, True),
                                 LoggingSettings('DEBUG'))
        self.dialog = SettingsDialog(self.original, self.save)
        self.addCleanup(self.dialog.close)

    def test_initial_controls_and_toggle(self):
        self.assertTrue(self.dialog.isModal())
        self.assertEqual(self.dialog.draft(), self.original)
        self.assertFalse(self.dialog.confirmation_timeout.isEnabled())
        self.assertIn('no timed rollback', self.dialog.confirmation_hint.text())
        self.dialog.confirmation_enabled.setChecked(True)
        self.assertTrue(self.dialog.confirmation_timeout.isEnabled())
        self.assertEqual(self.dialog.confirmation_timeout.value(), 23)
        self.assertIn('automatically reverted', self.dialog.confirmation_hint.text())
        self.dialog.confirmation_timeout.setValue(100)
        self.assertEqual(self.dialog.confirmation_timeout.value(), 30)
        self.dialog.confirmation_timeout.setValue(0)
        self.assertEqual(self.dialog.confirmation_timeout.value(), 5)
        self.save.assert_not_called()

    def test_confirmation_warning_not_clipped_or_overlapping_at_small_widths(self):
        self.dialog.show()
        hint = self.dialog.confirmation_hint
        rollback = next(label for label in hint.parent().findChildren(QLabel)
                        if label.text().startswith('Automatic rollback'))
        for width in (480, 360, 321):
            self.dialog.resize(width, self.dialog.minimumSizeHint().height())
            for enabled in (True, False):
                self.dialog.confirmation_enabled.setChecked(enabled)
                # A word-wrapped label can cause several queued layout passes.
                for _ in range(3):
                    self.app.processEvents()
                with self.subTest(width=width, enabled=enabled):
                    self.assertGreaterEqual(hint.height(), hint.heightForWidth(hint.width()))
                    self.assertLess(hint.geometry().bottom(), rollback.geometry().top())

    def test_confirmation_group_shrinks_after_repeated_toggles(self):
        self.dialog.confirmation_enabled.setChecked(True)
        self.dialog.show()
        hint = self.dialog.confirmation_hint
        group = hint.parent()
        for width in (480, 360, 321, 600):
            self.dialog.resize(width, self.dialog.minimumSizeHint().height())
            for _ in range(5):
                self.app.processEvents()
            compact = (group.height(), hint.height(), hint.minimumHeight())
            for _ in range(2):
                self.dialog.confirmation_enabled.setChecked(False)
                for _ in range(5):
                    self.app.processEvents()
                self.assertGreater(group.height(), compact[0])
                self.assertGreaterEqual(hint.height(), hint.heightForWidth(hint.width()))

                self.dialog.confirmation_enabled.setChecked(True)
                for _ in range(5):
                    self.app.processEvents()
                with self.subTest(width=width):
                    self.assertEqual((group.height(), hint.height(), hint.minimumHeight()), compact)

    def test_restore_defaults_is_only_a_draft_until_save(self):
        self.dialog.buttons.button(QDialogButtonBox.StandardButton.RestoreDefaults).click()
        self.assertEqual(self.dialog.draft(), Settings())
        self.save.assert_not_called()
        self.dialog.buttons.button(QDialogButtonBox.StandardButton.Save).click()
        self.save.assert_called_once_with(Settings())
        self.assertEqual(self.dialog.result(), QDialog.DialogCode.Accepted)

    def test_cancel_does_not_save(self):
        self.dialog.restore_defaults()
        self.dialog.buttons.button(QDialogButtonBox.StandardButton.Cancel).click()
        self.save.assert_not_called()
        self.assertEqual(self.dialog.result(), QDialog.DialogCode.Rejected)

    def test_save_failure_keeps_draft_open_for_retry(self):
        self.dialog.show()
        self.dialog.confirmation_enabled.setChecked(True)
        self.dialog.confirmation_timeout.setValue(19)
        draft = self.dialog.draft()
        self.save.side_effect = OSError('disk error')
        self.dialog.accept()
        self.assertTrue(self.dialog.isVisible())
        self.assertIn('disk error', self.dialog.error.text())
        self.assertEqual(self.dialog.draft(), draft)
        self.save.side_effect = None
        self.dialog.accept()
        self.assertEqual(self.dialog.result(), QDialog.DialogCode.Accepted)
        self.assertFalse(self.dialog.isVisible())
        self.assertEqual(self.save.call_count, 2)


class TestSettingsWindow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.repo = ProfileRepository(self.root / 'profiles.json')
        self.backend = DemoBackend()
        self.repo.save([capture('Desk', self.backend.outputs())])
        self.window = Window(DisplayService(self.backend), self.repo)
        self.addCleanup(self.window.close)
        self.settings_path = self.root / 'settings.json'

    def test_modal_button_save_and_reopen(self):
        self.window.show()
        before = self.repo.path.read_bytes()
        def edit(dialog):
            self.assertTrue(dialog.isModal())
            self.assertEqual(dialog.draft(), Settings())
            dialog.confirmation_enabled.setChecked(False)
            dialog.confirmation_timeout.setValue(24)
            dialog.log_level.setCurrentText('DEBUG')
            dialog.accept()
            return dialog.result()

        with patch.object(SettingsDialog, 'exec', new=edit), \
             patch.object(self.backend, 'apply') as apply:
            self.window.settings_button.click()
            apply.assert_not_called()
        expected = Settings(confirmation=ConfirmationSettings(False, 24),
                            logging=LoggingSettings('DEBUG'))
        self.assertEqual(SettingsRepository(self.settings_path).load(), expected)
        self.assertEqual(self.repo.path.read_bytes(), before)
        self.assertIn('Displays unchanged', self.window.status.text())

        def reopen(dialog):
            self.assertEqual(dialog.draft(), expected)
            dialog.restore_defaults()
            dialog.reject()
            return dialog.result()
        with patch.object(SettingsDialog, 'exec', new=reopen):
            self.window.open_settings()
        self.assertEqual(SettingsRepository(self.settings_path).load(), expected)

    def test_real_modal_event_loop_cancel(self):
        self.window.show()
        seen = []
        def close_dialog():
            dialog = self.window.findChild(SettingsDialog)
            if dialog is not None:
                seen.append(dialog.isVisible() and dialog.isModal())
                dialog.confirmation_timeout.setValue(29)
                dialog.reject()
        QTimer.singleShot(0, close_dialog)
        self.window.settings_button.click()
        self.assertEqual(seen, [True])
        self.assertFalse(self.settings_path.exists())

    def test_corrupt_storage_warns_and_does_not_open_editor(self):
        raw = b'{bad json'
        self.settings_path.write_bytes(raw)
        with patch.object(QMessageBox, 'warning') as warning, \
             patch.object(SettingsDialog, 'exec') as show:
            self.window.open_settings()
            warning.assert_called_once()
            self.assertIn(str(self.settings_path), warning.call_args.args[2])
            show.assert_not_called()
        self.assertEqual(self.settings_path.read_bytes(), raw)

    def test_configurator_busy_blocks_settings(self):
        self.window.configurator_busy = True
        self.addCleanup(setattr, self.window, 'configurator_busy', False)
        with patch.object(self.window.settings_repository, 'load') as load:
            self.window.open_settings()
            load.assert_not_called()

    def test_demo_settings_never_touch_disk(self):
        stored = Settings(logging=LoggingSettings('ERROR'))
        SettingsRepository(self.settings_path).save(stored)
        demo = Window(DisplayService(self.backend), self.repo, demo=True)
        self.addCleanup(demo.close)
        def edit(dialog):
            self.assertEqual(dialog.draft(), Settings())
            dialog.log_level.setCurrentText('DEBUG')
            dialog.accept()
            return dialog.result()
        with patch.object(SettingsDialog, 'exec', new=edit):
            demo.open_settings()
        self.assertEqual(demo.settings_repository.load().logging.level, 'DEBUG')
        self.assertEqual(SettingsRepository(self.settings_path).load(), stored)

    def test_custom_path_and_memory(self):
        self.assertEqual(settings_path_for(self.root / 'custom.json'),
                         self.root / 'custom.settings.json')
        self.assertIsNone(settings_path_for(None))
