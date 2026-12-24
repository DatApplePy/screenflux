import os
import tempfile
import unittest
from pathlib import Path
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PyQt6.QtWidgets import QApplication, QDialog
from PyQt6.QtCore import QTimer
from screenswitch.backends.demo import DemoBackend
from screenswitch.gui.window import Window
from screenswitch.gui.confirm import Confirm
from screenswitch.repositories.profile_repository import ProfileRepository
from screenswitch.models import DisplayMode
from screenswitch.services.display_service import DisplayService
from screenswitch.services.profile_service import capture

class TestGUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.app=QApplication.instance() or QApplication([])
    def test_current_only(self):
        w=Window(DisplayService(DemoBackend()), ProfileRepository(None))
        self.assertEqual(w.list.count(),1)
        self.assertFalse(w.apply_button.isEnabled())
        self.assertEqual(w.selected().name, "Current")
        w.close()
    def test_timeout(self):
        c=Confirm(None,1)
        self.assertEqual(c.exec(),QDialog.DialogCode.Rejected)
    def test_reject_restores(self):
        backend=DemoBackend(); w=Window(DisplayService(backend), ProfileRepository(None))
        w.profiles = [capture("Only", backend.outputs())]
        w.profiles[0].settings[1].enabled = False
        w.rebuild(); w.show(); w.list.setCurrentRow(1)
        def reject():
            for widget in self.app.topLevelWidgets():
                if isinstance(widget,Confirm): widget.reject()
        QTimer.singleShot(100,reject)
        w.apply()
        self.assertEqual({o.name for o in backend.outputs() if o.enabled},{'DP-1','DP-2'})
        w.close()
    def test_profile_storage(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'profiles.json'
            profile=capture('Desk',DemoBackend().outputs())
            repository = ProfileRepository(path)
            repository.save([profile])
            data = repository.load()
            self.assertEqual(data[0].name, 'Desk')

    def test_saved_general_preview_uses_saved_geometry(self):
        backend = DemoBackend()
        general = capture('General', backend.outputs())
        with tempfile.TemporaryDirectory() as d:
            repository = ProfileRepository(Path(d) / 'profiles.json')
            repository.save([general])
            backend.items[0].mode = DisplayMode('x', 1920, 1080, 60)
            backend.items[0].size = (1920, 1080)
            backend.items[0].position = (0, 0)
            backend.items[1].position = (1920, 0)
            w = Window(DisplayService(backend), repository)
            w.show()
            w.list.setCurrentRow(w.list.count() - 1)
            self.app.processEvents()
            self.assertEqual(w.selected().name, 'General')
            items = {item.setting.name: item for item in w.preview.layout_items()}
            self.assertEqual(items['DP-1'].size, (2560, 1440))
            self.assertEqual(tuple(items['DP-1'].setting.position), (0, 318))
            self.assertEqual(items['DP-2'].size, (1080, 1920))
            self.assertFalse(w.preview.grab().isNull())
            w.close()
