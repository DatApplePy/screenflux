"""Logging policy, storage isolation and caller-visible failures."""
import contextlib
import io
import logging
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PyQt6.QtWidgets import QApplication, QMessageBox

from screenflux import app
from screenflux.backends.demo import DemoBackend
from screenflux.backends.kscreen import KScreenBackend
from screenflux.diagnostics import LOGGER, LoggingSession
from screenflux.errors import DisplayError
from screenflux.gui.feedback import show_failure
from screenflux.gui.window import Window
from screenflux.models.settings import LoggingSettings, Settings
from screenflux.repositories.profile_repository import ProfileRepository
from screenflux.repositories.settings_repository import SettingsRepository
from screenflux.services.display_service import DisplayService

logger = logging.getLogger('screenflux.tests.diagnostics')


class TestLoggingSession(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def test_levels_apply_to_console_and_file_and_restore_logger(self):
        path = self.root / 'screenflux.log'
        previous = (LOGGER.handlers[:], LOGGER.level, LOGGER.propagate)
        console = io.StringIO()
        with contextlib.redirect_stderr(console), LoggingSession() as logs:
            logs.add_file(path)
            for level in ('DEBUG', 'INFO', 'WARNING', 'ERROR'):
                logs.set_level(level)
                for severity in ('DEBUG', 'INFO', 'WARNING', 'ERROR'):
                    logger.log(logging.getLevelName(severity), '%s/%s', level, severity)
        self.assertEqual((LOGGER.handlers, LOGGER.level, LOGGER.propagate), previous)
        self.assertEqual(path.read_text(), console.getvalue())
        for level in ('DEBUG', 'INFO', 'WARNING', 'ERROR'):
            for severity in ('DEBUG', 'INFO', 'WARNING', 'ERROR'):
                self.assertEqual(f'{level}/{severity}' in console.getvalue(),
                                 logging.getLevelName(severity) >= logging.getLevelName(level))

    def test_override_takes_precedence_after_settings_change(self):
        console = io.StringIO()
        with contextlib.redirect_stderr(console), LoggingSession(override='ERROR') as logs:
            logs.set_level('DEBUG')
            logger.warning('filtered warning')
            logger.error('visible error')
        self.assertNotIn('filtered warning', console.getvalue())
        self.assertIn('visible error', console.getvalue())

    def test_rotation_retains_only_configured_backups(self):
        path = self.root / 'screenflux.log'
        with patch('screenflux.diagnostics.MAX_LOG_BYTES', 250), \
             contextlib.redirect_stderr(io.StringIO()), LoggingSession() as logs:
            logs.add_file(path)
            for index in range(20):
                logger.info('message %d: %s', index, 'x' * 100)
        self.assertEqual({p.name for p in self.root.iterdir()},
                         {'screenflux.log', 'screenflux.log.1', 'screenflux.log.2'})
        self.assertIn('message 19:', path.read_text())

    def test_unavailable_file_falls_back_to_console(self):
        console = io.StringIO()
        with contextlib.redirect_stderr(console), LoggingSession() as logs:
            logs.add_file(self.root / 'missing-directory' / 'screenflux.log')
            logger.info('still working')
        self.assertIn('using stderr only', console.getvalue())
        self.assertIn('still working', console.getvalue())

    def test_cli_saved_level_and_override_do_not_pollute_stdout_or_write_preferences(self):
        config = self.root / 'profiles.json'
        prefs = config.with_name('settings.json')
        SettingsRepository(prefs).save(Settings(logging=LoggingSettings('ERROR')))
        original = prefs.read_bytes()
        backend = DemoBackend()
        def outputs():
            logger.debug('CLI debug event')
            logger.error('CLI error event')
            return backend.outputs()
        for argv, expects_debug in ((['--list'], False), (['--list', '--log-level', 'DEBUG'], True)):
            with self.subTest(argv=argv):
                stdout, stderr = io.StringIO(), io.StringIO()
                with patch.object(app, 'CONFIG', config), \
                     patch.object(app, 'KScreenBackend') as real, \
                     contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                    real.return_value.outputs.side_effect = outputs
                    self.assertEqual(app.main(argv), 0)
                self.assertIn('DP-1', stdout.getvalue())
                self.assertNotIn('CLI error event', stdout.getvalue())
                self.assertIn('CLI error event', stderr.getvalue())
                self.assertEqual('CLI debug event' in stderr.getvalue(), expects_debug)
                self.assertEqual(prefs.read_bytes(), original)

    def test_backend_command_diagnostics_do_not_dump_raw_stdout(self):
        result = subprocess.CompletedProcess(['kscreen-doctor', '-o'], 0, 'raw display record', '')
        with patch('screenflux.backends.kscreen.subprocess.run', return_value=result), \
             self.assertLogs('screenflux.backends.kscreen', level='DEBUG') as captured:
            self.assertEqual(KScreenBackend()._execute(['kscreen-doctor', '-o']), result)
        content = '\n'.join(captured.output)
        self.assertIn('Executing', content)
        self.assertIn('exit=0', content)
        self.assertIn('duration=', content)
        self.assertNotIn('raw display record', content)

    def test_backend_timeout_and_missing_executable_messages(self):
        for error, expected in ((FileNotFoundError(), 'KScreen is installed'),
                                (subprocess.TimeoutExpired('kscreen-doctor', 12), '12 seconds')):
            with self.subTest(error=error), patch('screenflux.backends.kscreen.subprocess.run',
                                                  side_effect=error):
                with self.assertRaisesRegex(DisplayError, expected):
                    KScreenBackend()._execute(['kscreen-doctor', '-o'])


class TestLoggingGUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_saved_settings_update_runtime_level_and_failed_save_does_not(self):
        console = io.StringIO()
        with contextlib.redirect_stderr(console), LoggingSession() as logs:
            window = Window(DisplayService(DemoBackend()), ProfileRepository(None),
                            demo=True, on_logging_changed=logs.set_level)
            self.addCleanup(window.close)
            window._save_settings(Settings(logging=LoggingSettings('DEBUG')))
            self.assertEqual(LOGGER.level, logging.DEBUG)
            with patch.object(window.settings_repository, 'save', side_effect=OSError('disk error')):
                with self.assertRaises(OSError):
                    window._save_settings(Settings(logging=LoggingSettings('ERROR')))
            self.assertEqual(LOGGER.level, logging.DEBUG)
            self.assertEqual(window.settings_repository.load().logging.level, 'DEBUG')

    def test_failure_dialog_not_filtered_by_log_level(self):
        console = io.StringIO()
        with contextlib.redirect_stderr(console), LoggingSession(override='ERROR'), \
             patch.object(QMessageBox, 'critical') as critical:
            show_failure(None, 'Restore failed', DisplayError('disconnected'),
                         critical=True, hint='Use KDE Display Configuration.')
        critical.assert_called_once_with(None, 'Restore failed',
                                         'disconnected\n\nUse KDE Display Configuration.')
        self.assertIn('Restore failed: disconnected', console.getvalue())
