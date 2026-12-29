import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PyQt6.QtCore import QCoreApplication, QEvent
from PyQt6.QtWidgets import QApplication, QDialog, QMessageBox

from screenflux.backends.demo import DemoBackend
from screenflux.core.profile_manager import ProfileManager
from screenflux.core.switch_transaction import RollbackError, SwitchResult, commit_switch
from screenflux.errors import DisplayError
from screenflux.gui.confirm import Confirm, confirmation_for_switch
from screenflux.gui.quick_switcher import QuickSwitcher
from screenflux.gui.window import Window
from screenflux.integrations import quick_launcher
from screenflux.models.settings import ConfirmationSettings, LoggingSettings, QuickSwitcherSettings, Settings
from screenflux.repositories.profile_repository import ProfileRepository
from screenflux.repositories.settings_repository import SettingsRepository
from screenflux.services.display_service import DisplayService
from screenflux.services.profile_service import capture


class TestConfirmationDeadline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_deadline_tracks_elapsed_time_and_not_timer_ticks(self):
        with patch('screenflux.gui.confirm.monotonic', return_value=100.0) as clock:
            dialog = Confirm(None, 15)
            self.addCleanup(dialog.close)
            self.assertFalse(dialog.timer.isActive())
            dialog.show()
            self.assertTrue(dialog.timer.isActive())
            for _ in range(10):
                dialog.tick()
            self.assertEqual(dialog.remaining, 15)
            clock.return_value = 107.2
            dialog.tick()
            self.assertEqual(dialog.remaining, 8)
            clock.return_value = 115.1
            dialog.tick()
            self.assertEqual(dialog.remaining, 0)
            self.assertEqual(dialog.result(), QDialog.DialogCode.Rejected)
            self.assertFalse(dialog.timer.isActive())
            self.assertFalse(dialog.isVisible())

    def test_late_keep_is_rejected_even_without_timer_event(self):
        with patch('screenflux.gui.confirm.monotonic', return_value=100.0) as clock:
            dialog = Confirm(None, 5)
            self.addCleanup(dialog.close)
            dialog.show()
            clock.return_value = 105.0
            dialog.accept()
            self.assertEqual(dialog.result(), QDialog.DialogCode.Rejected)
            self.assertFalse(dialog.timer.isActive())
            self.assertFalse(dialog.isVisible())

    def test_keep_before_deadline_stops_timer(self):
        with patch('screenflux.gui.confirm.monotonic', return_value=100.0) as clock:
            dialog = Confirm(None, 30)
            self.addCleanup(dialog.close)
            dialog.show()
            clock.return_value = 129.9
            dialog.accept()
            self.assertEqual(dialog.result(), QDialog.DialogCode.Accepted)
            self.assertFalse(dialog.timer.isActive())

    def test_confirmation_callback_is_lazy_and_uses_configured_timeout(self):
        repo = SettingsRepository(None)
        repo.save(Settings(confirmation=ConfirmationSettings(True, 23)))
        with patch('screenflux.gui.confirm.Confirm') as dialog:
            callback = confirmation_for_switch(repo)
            dialog.assert_not_called()
            dialog.return_value.exec.return_value = QDialog.DialogCode.Accepted
            self.assertTrue(callback())
            dialog.assert_called_once_with(None, 23)
            dialog.return_value.deleteLater.assert_called_once()

    def test_missing_settings_default_to_confirmation(self):
        with TemporaryDirectory() as root:
            repo = SettingsRepository(Path(root) / 'settings.json')
            with patch('screenflux.gui.confirm.Confirm') as dialog:
                callback = confirmation_for_switch(repo)
                dialog.return_value.exec.return_value = QDialog.DialogCode.Accepted
                self.assertTrue(callback())
                dialog.assert_called_once_with(None, 15)
            self.assertFalse(repo.path.exists())

    def test_disabled_confirmation_does_not_construct_dialog(self):
        repo = SettingsRepository(None)
        repo.save(Settings(confirmation=ConfirmationSettings(False, 30)))
        with patch('screenflux.gui.confirm.Confirm') as dialog:
            self.assertIsNone(confirmation_for_switch(repo))
            dialog.assert_not_called()


class SwitchFixture(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.backend = DemoBackend()
        self.repo = ProfileRepository(self.root / 'profiles.json')
        self.original = capture('General', self.backend.outputs())
        self.target = capture('Gaming', self.backend.outputs())
        self.target.settings[1].enabled = False
        self.repo.save([self.original, self.target])
        self.settings = SettingsRepository(self.root / 'settings.json')

    def enabled(self):
        return {output.name for output in self.backend.outputs() if output.enabled}


class TestAutoCommit(SwitchFixture):
    def setUp(self):
        super().setUp()
        self.manager = ProfileManager(DisplayService(self.backend), self.repo)
        self.manager.load()
        self.state = self.manager.refresh()

    def test_success_without_confirmation_records_profile(self):
        self.assertEqual(commit_switch(self.manager, self.target, self.state.current, None),
                         SwitchResult.KEPT)
        self.assertEqual(self.enabled(), {'DP-1'})
        self.assertEqual(self.manager.last_applied_profile_id, self.target.id)

    def test_detected_failure_without_confirmation_rolls_back(self):
        self.manager.record_applied(self.original)
        apply = self.manager.apply
        def fail(change):
            apply(change)
            raise DisplayError('readback mismatch')
        with patch.object(self.manager, 'apply', side_effect=fail):
            with self.assertRaisesRegex(DisplayError, 'Previous configuration restored'):
                commit_switch(self.manager, self.target, self.state.current, None)
        self.assertEqual(self.enabled(), {'DP-1', 'DP-2'})
        self.assertEqual(self.manager.last_applied_profile_id, self.original.id)

    def test_rollback_failure_remains_explicit(self):
        with patch.object(self.manager, 'apply', side_effect=DisplayError('apply failed')), \
             patch.object(self.manager, 'rollback', side_effect=DisplayError('restore failed')):
            with self.assertRaisesRegex(RollbackError, 'Could not restore'):
                commit_switch(self.manager, self.target, self.state.current, None)

    def test_equivalent_selection_without_confirmation_no_backend_write(self):
        with patch.object(self.backend, 'apply') as apply:
            self.assertEqual(commit_switch(self.manager, self.original, self.state.current, None),
                             SwitchResult.UNCHANGED)
            apply.assert_not_called()
        self.assertEqual(self.manager.last_applied_profile_id, self.original.id)


class TestManagerConfirmation(SwitchFixture):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        super().setUp()
        self.window = Window(DisplayService(self.backend), self.repo)
        self.addCleanup(self.window.close)
        self.window.select_number(3)

    def test_disabled_confirmation_commits_without_dialog(self):
        self.settings.save(Settings(confirmation=ConfirmationSettings(False, 28)))
        with patch.object(Confirm, 'exec') as confirm:
            self.window.apply()
            confirm.assert_not_called()
        self.assertEqual(self.enabled(), {'DP-1'})
        self.assertEqual(self.window.manager.last_applied_profile_id, self.target.id)

    def test_reads_fresh_timeout_and_reject_restores(self):
        self.settings.save(Settings(confirmation=ConfirmationSettings(True, 27)))
        seen = []
        def reject(dialog):
            seen.append(dialog.seconds)
            return QDialog.DialogCode.Rejected
        with patch.object(Confirm, 'exec', new=reject):
            self.window.apply()
        self.assertEqual(seen, [27])
        self.assertEqual(self.enabled(), {'DP-1', 'DP-2'})

    def test_corrupt_settings_abort_before_backend_write(self):
        raw = b'{bad json'
        self.settings.path.write_bytes(raw)
        with patch.object(QMessageBox, 'warning') as warning, \
             patch.object(self.backend, 'apply') as apply:
            self.window.apply()
            apply.assert_not_called()
            self.assertIn('No display changes were applied', warning.call_args.args[2])
        self.assertEqual(self.settings.path.read_bytes(), raw)


class TestQuickLauncherConfirmation(SwitchFixture):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def launch(self, *, demo=False, expected_exit=0, expected_preferences=None):
        # Exercise the actual launcher with a simulated selection, isolated
        # lock paths and backend. Stub socket binding (sandbox restrictions)
        # and Wayland focus; exercise the real event loop and resolution path.
        previous = self.app.quitOnLastWindowClosed()
        previous_name = self.app.applicationName()
        widgets = []
        def choose(widget):
            widgets.append(widget)
            target = next(p for p in widget.selection.profiles if p.name == 'Gaming')
            widget._finish(target, 'test selection')
        def repository(path=self.repo.path):
            return ProfileRepository(path)
        try:
            with patch.object(quick_launcher, 'QApplication', return_value=self.app), \
                 patch.object(quick_launcher, 'runtime_directory', return_value=self.root), \
                 patch.object(quick_launcher, 'KScreenBackend', return_value=self.backend), \
                 patch.object(quick_launcher, 'DemoBackend', return_value=self.backend), \
                 patch.object(quick_launcher, 'ProfileRepository', side_effect=repository), \
                 patch.object(quick_launcher.QLocalServer, 'listen', return_value=True), \
                 patch.object(quick_launcher.QLocalServer, 'removeServer', return_value=True), \
                 patch.object(QuickSwitcher, 'open_session', new=choose):
                self.assertEqual(quick_launcher.run_quick_switch(demo=demo), expected_exit)
                if expected_preferences is not None:
                    self.assertEqual(widgets[0].settings, expected_preferences)
        finally:
            # The real launcher exits its process after the Qt event loop.
            # Tests reuse an application, so destroy each one-shot widget now
            # rather than leaving deferred deletes for unrelated GUI tests.
            for widget in widgets:
                widget.resolved.disconnect()
                widget.deleteLater()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            self.app.setQuitOnLastWindowClosed(previous)
            self.app.setApplicationName(previous_name)

    def test_disabled_confirmation_switches_directly(self):
        prefs = QuickSwitcherSettings(False, False, True)
        self.settings.save(Settings(confirmation=ConfirmationSettings(False, 30), quick_switcher=prefs))
        with patch.object(Confirm, 'exec') as confirm:
            self.launch(expected_preferences=prefs)
            confirm.assert_not_called()
        self.assertEqual(self.enabled(), {'DP-1'})

    def test_configured_timeout_and_reject(self):
        self.settings.save(Settings(confirmation=ConfirmationSettings(True, 21)))
        seen = []
        def reject(dialog):
            seen.append(dialog.seconds)
            return QDialog.DialogCode.Rejected
        with patch.object(Confirm, 'exec', new=reject):
            self.launch()
        self.assertEqual(seen, [21])
        self.assertEqual(self.enabled(), {'DP-1', 'DP-2'})

    def test_corrupt_settings_abort_without_applying(self):
        self.settings.path.write_bytes(b'{broken')
        with patch.object(QMessageBox, 'warning') as warning, \
             patch.object(self.backend, 'apply') as apply:
            self.launch(expected_exit=1)
            apply.assert_not_called()
            self.assertIn('No display changes were applied', warning.call_args.args[2])
        self.assertEqual(self.settings.path.read_bytes(), b'{broken')

    def test_saved_log_level_filters_quick_switcher_file(self):
        for level in ('DEBUG', 'ERROR'):
            with self.subTest(level=level):
                log_path = self.root / 'screenflux-quick.log'
                log_path.unlink(missing_ok=True)
                self.settings.save(Settings(confirmation=ConfirmationSettings(True, 15),
                                            logging=LoggingSettings(level)))
                with patch.object(Confirm, 'exec', return_value=QDialog.DialogCode.Rejected):
                    self.launch()
                content = log_path.read_text()
                self.assertEqual('Quick Switcher started' in content, level == 'DEBUG')
                self.assertEqual('test selection' in content, level == 'DEBUG')
                self.assertEqual('Switch result=REVERTED' in content, level == 'DEBUG')
                self.assertNotIn(' WARNING ', content)
                self.assertNotIn(' ERROR ', content)

    def test_rollback_failure_is_critical_and_exits_with_error(self):
        self.settings.save(Settings(confirmation=ConfirmationSettings(False, 15),
                                    logging=LoggingSettings('ERROR')))
        with patch.object(self.backend, 'apply', side_effect=DisplayError('display failure')), \
             patch.object(QMessageBox, 'critical') as critical, \
             patch.object(QMessageBox, 'warning') as warning:
            self.launch(expected_exit=1)
            critical.assert_called_once()
            warning.assert_not_called()
            self.assertIn('Could not restore the previous configuration', critical.call_args.args[2])
            self.assertIn('Use KDE Display Configuration', critical.call_args.args[2])
        content = (self.root / 'screenflux-quick.log').read_text()
        self.assertIn('ERROR', content)
        self.assertIn('Rollback failed', content)
        self.assertNotIn('Quick Switcher started', content)

    def test_failed_apply_with_successful_rollback_is_warning_and_error_exit(self):
        self.settings.save(Settings(confirmation=ConfirmationSettings(False, 15)))
        apply = self.backend.apply
        def fail_target(profile, **kwargs):
            if profile.name == 'Gaming':
                apply(profile, **kwargs)
                raise DisplayError('readback mismatch')
            apply(profile, **kwargs)
        with patch.object(self.backend, 'apply', side_effect=fail_target), \
             patch.object(QMessageBox, 'warning') as warning, \
             patch.object(QMessageBox, 'critical') as critical:
            self.launch(expected_exit=1)
            warning.assert_called_once()
            critical.assert_not_called()
            self.assertIn('Previous configuration restored', warning.call_args.args[2])
        self.assertEqual(self.enabled(), {'DP-1', 'DP-2'})

    def test_demo_ignores_live_settings_and_uses_defaults(self):
        self.settings.save(Settings(confirmation=ConfirmationSettings(False, 30)))
        seen = []
        def reject(dialog):
            seen.append(dialog.seconds)
            return QDialog.DialogCode.Rejected
        with patch.object(Confirm, 'exec', new=reject):
            self.launch(demo=True, expected_preferences=QuickSwitcherSettings())
        self.assertEqual(seen, [15])
        self.assertFalse(self.settings.load().confirmation.enabled)
        self.assertEqual(self.enabled(), {'DP-1', 'DP-2'})
