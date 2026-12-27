import os
import tempfile
import unittest
from pathlib import Path
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PyQt6.QtWidgets import QApplication, QDialog
from PyQt6.QtCore import QTimer
from screenflux.backends.demo import DemoBackend
from screenflux.gui.window import Window
from screenflux.gui.confirm import Confirm
from screenflux.repositories.profile_repository import ProfileRepository
from screenflux.models import DisplayMode
from screenflux.services.display_service import DisplayService
from screenflux.services.profile_service import capture

class TestGUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.app=QApplication.instance() or QApplication([])
    def test_current_only(self):
        w=Window(DisplayService(DemoBackend()), ProfileRepository(None))
        self.assertEqual(w.list.model().rowCount(),1)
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
        w.rebuild(); w.show(); w.list.setCurrentIndex(w.list.model().index(1, 0))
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
            w.list.setCurrentIndex(w.list.model().index(w.list.model().rowCount() - 1, 0))
            self.app.processEvents()
            self.assertEqual(w.selected().name, 'General')
            items = {item.setting.name: item for item in w.preview.layout_items()}
            self.assertEqual(items['DP-1'].size, (2560, 1440))
            self.assertEqual(tuple(items['DP-1'].setting.position), (0, 318))
            self.assertEqual(items['DP-2'].size, (1080, 1920))
            self.assertFalse(w.preview.grab().isNull())
            w.close()

    def test_corrupt_nested_profile_opens_readonly_without_crash(self):
        import json
        with tempfile.TemporaryDirectory() as d:
            backend = DemoBackend()
            path = Path(d) / 'profiles.json'
            record = capture('Desk', backend.outputs()).to_dict()
            record['settings'][0]['properties']['brightness'] = '65%'
            path.write_text(json.dumps({'schema_version': 2, 'profiles': [record]}))
            raw = path.read_bytes()
            w = Window(DisplayService(backend), ProfileRepository(path), demo=True)
            self.addCleanup(w.close)
            self.assertFalse(w.storage_available)
            self.assertFalse(w.save_button.isEnabled())
            self.assertFalse(w.import_button.isEnabled())
            self.assertEqual(w.selected().name, 'Current')
            self.assertIn('Could not read profiles', w.status.text())
            self.assertEqual(path.read_bytes(), raw)

    def test_equivalent_profile_apply_updates_marker_without_confirmation(self):
        from unittest.mock import patch
        from screenflux.gui.profiles import ProfileRole
        from screenflux.core.profile_manager import ProfileManager
        backend = DemoBackend()
        first = capture('Development', backend.outputs())
        backend.items[-1].connected = False
        second = capture('Without TV', backend.outputs())
        with tempfile.TemporaryDirectory() as d:
            repo = ProfileRepository(Path(d) / 'profiles.json')
            repo.save([first, second])
            window = Window(DisplayService(backend), repo, demo=True)
            self.addCleanup(window.close)
            model = window.list.profile_model
            self.assertTrue(model.index_for_id(first.id).data(ProfileRole.ACTIVE))
            window.select_number(3)
            with patch.object(backend, 'apply') as apply, patch.object(Confirm, 'exec') as confirm:
                window.apply()
                apply.assert_not_called()
                confirm.assert_not_called()
            self.assertTrue(model.index_for_id(second.id).data(ProfileRole.ACTIVE))
            self.assertFalse(model.index_for_id(first.id).data(ProfileRole.ACTIVE))
            manager = ProfileManager(DisplayService(backend), repo)
            manager.load()
            self.assertEqual(manager.refresh().active, second)

    def test_changed_profile_keep_and_reject_persist_only_kept_identity(self):
        from unittest.mock import patch
        from screenflux.repositories.state_repository import StateRepository
        backend = DemoBackend()
        general = capture('General', backend.outputs())
        gaming = capture('Gaming', backend.outputs())
        gaming.settings[1].enabled = False
        with tempfile.TemporaryDirectory() as d:
            repo = ProfileRepository(Path(d) / 'profiles.json')
            repo.save([general, gaming])
            state_repo = StateRepository(Path(d) / 'state.json')
            window = Window(DisplayService(backend), repo, demo=True)
            self.addCleanup(window.close)
            window.select_number(3)
            with patch.object(Confirm, 'exec', return_value=QDialog.DialogCode.Accepted) as confirm:
                window.apply()
                confirm.assert_called_once()
            self.assertFalse(backend.items[1].enabled)
            self.assertEqual(state_repo.load(), gaming.id)
            restarted = Window(DisplayService(backend), repo, demo=True)
            self.addCleanup(restarted.close)
            restarted.select_number(2)
            with patch.object(Confirm, 'exec', return_value=QDialog.DialogCode.Rejected) as confirm:
                restarted.apply()
                confirm.assert_called_once()
            self.assertFalse(backend.items[1].enabled)
            self.assertEqual(state_repo.load(), gaming.id)
            self.assertEqual(restarted.manager.refresh().active, gaming)

    def test_refresh_matches_active_profile_only_once(self):
        from unittest.mock import patch
        backend = DemoBackend()
        window = Window(DisplayService(backend), ProfileRepository(None), demo=True)
        self.addCleanup(window.close)
        window.profiles = [capture('Development', backend.outputs())]
        with patch.object(window.manager, 'matching_profile', wraps=window.manager.matching_profile) as match:
            self.assertTrue(window.refresh())
            match.assert_called_once()
