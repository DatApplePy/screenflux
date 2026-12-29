import os
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PyQt6.QtCore import QObject, QEventLoop, QTimer, pyqtSignal
from PyQt6.QtWidgets import QApplication, QMessageBox

from screenflux.backends.demo import DemoBackend
from screenflux.backends.kscreen_command import build_command
from screenflux.gui.display_configurator import DisplayConfiguratorLauncher
from screenflux.gui.profiles import ProfileRole
from screenflux.gui.window import Window
from screenflux.models import ProfileType
from screenflux.repositories.profile_repository import ProfileRepository
from screenflux.services.display_service import DisplayService
from screenflux.services.preview_geometry import preview_displays, preview_positions
from screenflux.services.profile_service import capture


class FakeLauncher(QObject):
    completed = pyqtSignal(bool, str)
    def __init__(self):
        super().__init__()
        self.starts = 0

    def start(self):
        self.starts += 1


class TestProfileWorkflow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.backend = DemoBackend()
        self.launcher = FakeLauncher()
        self.window = Window(DisplayService(self.backend), ProfileRepository(None), self.launcher)
        self.addCleanup(self.window.close)

    def test_configurator_changed(self):
        w = self.window
        w.open_configurator()
        self.assertFalse(w.isEnabled())
        self.assertFalse(w.list.isEnabled())
        self.assertFalse(w.save_button.isEnabled())
        w.open_configurator()
        self.assertEqual(self.launcher.starts, 1)
        self.assertFalse(w.refresh())
        w.reject()
        self.assertTrue(w.configurator_busy)
        self.backend.items[1].enabled = False
        with patch('screenflux.gui.window.QInputDialog.getText', return_value=('Gaming', True)) as prompt:
            self.launcher.completed.emit(True, '')
        prompt.assert_not_called()
        self.assertTrue(w.isEnabled())
        self.assertEqual(w.selected().name, 'Current')
        self.assertEqual(w.selected().kind, ProfileType.CURRENT)
        self.assertEqual([s.name for s in w.current.settings if s.enabled], ['DP-1'])

    def test_configurator_unchanged(self):
        self.window.open_configurator()
        with patch('screenflux.gui.window.QInputDialog.getText') as prompt:
            self.launcher.completed.emit(True, '')
        prompt.assert_not_called()
        self.assertTrue(self.window.isEnabled())
        self.assertEqual(self.window.list.model().rowCount(), 1)

    def test_launch_failure(self):
        self.window.open_configurator()
        with patch('screenflux.gui.window.QMessageBox.warning') as warning:
            self.launcher.completed.emit(False, 'Missing executable')
        warning.assert_called_once()
        self.assertTrue(self.window.isEnabled())

    def test_delete_custom_only(self):
        w = self.window
        self.assertFalse(w.list.currentIndex().data(ProfileRole.MANAGEABLE))
        w.delete_profile(None)
        with patch('screenflux.gui.window.QInputDialog.getText', return_value=('General', True)):
            w.save_current()
        self.assertTrue(w.list.currentIndex().data(ProfileRole.MANAGEABLE))
        with patch('screenflux.gui.window.QMessageBox.question', return_value=QMessageBox.StandardButton.Yes):
            w.delete_profile(w.selected().id)
        self.assertEqual(w.list.model().rowCount(), 1)

    def test_demo_cannot_launch_real_configurator(self):
        w = Window(DisplayService(self.backend), ProfileRepository(None), demo=True)
        self.assertFalse(w.config_button.isEnabled())
        w.close()

    def test_subprocess_lifecycle(self):
        launcher = DisplayConfiguratorLauncher(program=sys.executable, arguments=['-c', 'pass'])
        loop = QEventLoop()
        results = []
        launcher.completed.connect(lambda success, message: (results.append(success), loop.quit()))
        QTimer.singleShot(3000, loop.quit)
        launcher.start()
        self.assertTrue(launcher.running)
        loop.exec()
        self.assertEqual(results, [True])
        self.assertFalse(launcher.running)

    def test_mirror_command_preview_and_restore(self):
        backend = self.backend
        extend = capture('Extended', backend.outputs())
        mirror = capture('Mirror', [replace(o, enabled=True) for o in backend.outputs()])
        for s in mirror.settings:
            s.position = (0, 0)
            s.priority = {'demo-main': 1, 'demo-side': 2, 'demo-tv': 3}[s.key]
            if s.key != 'demo-main':
                s.mirror_key = 'demo-main'
        cmd = build_command(mirror, backend.outputs())
        self.assertIn('output.DP-2.mirror.DP-1', cmd)
        self.assertIn('output.HDMI-A-1.mirror.DP-1', cmd)
        items = preview_displays(mirror, backend.outputs())
        self.assertEqual(len(set(preview_positions(items).values())), 3)
        backend.apply(mirror)
        self.assertEqual({s.mirror_key for s in capture('Now', backend.outputs()).settings}, {'', 'demo-main'})
        cmd = build_command(extend, backend.outputs())
        self.assertIn('output.DP-2.mirror.none', cmd)
        self.assertIn('output.HDMI-A-1.mirror.none', cmd)
        backend.apply(extend)
        self.assertTrue(all(not o.mirror for o in backend.outputs()))
