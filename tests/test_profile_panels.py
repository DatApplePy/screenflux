import os
import unittest
from dataclasses import fields, replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication, QAbstractItemView

from screenflux.backends.demo import DemoBackend
from screenflux.errors import DisplayError
from screenflux.gui.panels.properties import PropertiesPanel
from screenflux.gui.panels.property_format import PROPERTY_GROUPS, format_value
from screenflux.gui.window import Window
from screenflux.models import OutputSettings
from screenflux.models.profile_diff import ChangeKind
from screenflux.repositories.profile_repository import ProfileRepository
from screenflux.services.display_service import DisplayService
from screenflux.services.profile_service import capture, capture_snapshot


def property_rows(panel):
    tree = panel.tree
    return {tree.topLevelItem(i).child(j).data(0, Qt.ItemDataRole.UserRole):
            tree.topLevelItem(i).child(j).text(1)
            for i in range(tree.topLevelItemCount())
            for j in range(tree.topLevelItem(i).childCount())}


class TestPropertiesPanel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_all_optional_properties_are_grouped(self):
        actual = [name for _, names in PROPERTY_GROUPS for name in names]
        self.assertCountEqual(actual, [field.name for field in fields(OutputSettings)])

    def test_formatting_does_not_conflate_unknown_zero_and_false(self):
        self.assertEqual(format_value('hdr', None), 'Not recorded')
        self.assertEqual(format_value('hdr', None, unsupported=True), 'Unsupported')
        self.assertEqual(format_value('hdr', False), 'Disabled')
        self.assertEqual(format_value('brightness', 0), '0%')
        self.assertEqual(format_value('max_bpc', 0), 'Automatic')
        self.assertEqual(format_value('max_brightness_override', 0), 'Disabled')
        self.assertEqual(format_value('min_brightness_override', -1), 'Disabled')

    def test_live_snapshot_values_include_disabled_and_missing_outputs(self):
        backend = DemoBackend()
        p = capture_snapshot(backend.outputs())
        p.settings[2].capabilities = replace(p.settings[2].capabilities, unsupported=('sharpness',))
        panel = PropertiesPanel()
        self.addCleanup(panel.close)
        panel.set_profile(p, {'demo-main', 'demo-side'})
        self.assertEqual(panel.output_selector.count(), 3)
        rows = property_rows(panel)
        self.assertEqual(rows['resolution'], '2560 × 1440')
        self.assertEqual(rows['brightness'], '65%')
        self.assertEqual(rows['hdr'], 'Disabled')
        self.assertEqual(panel.tree.editTriggers(), QAbstractItemView.EditTrigger.NoEditTriggers)
        panel.output_selector.setCurrentIndex(2)
        self.assertIn('Currently disconnected', panel.connection.text())
        rows = property_rows(panel)
        self.assertEqual(rows['enabled'], 'Disabled')
        self.assertEqual(rows['sharpness'], 'Unsupported')
        self.assertEqual(rows['hdr'], 'Disabled')
        panel.set_profile(p, None)
        self.assertEqual(panel.output_selector.currentData(), 'demo-tv')
        self.assertIn('Live connection unknown', panel.connection.text())

    def test_saved_profile_excludes_inactive_display_but_current_keeps_it(self):
        backend = DemoBackend()
        panel = PropertiesPanel()
        self.addCleanup(panel.close)
        panel.set_profile(capture('Desk', backend.outputs()), {'demo-main', 'demo-side', 'demo-tv'})
        self.assertEqual(panel.output_selector.count(), 2)
        self.assertEqual(panel.output_selector.itemText(0), 'DP-1')
        self.assertEqual(panel.output_selector.findData('demo-tv'), -1)
        panel.set_profile(capture_snapshot(backend.outputs()), {'demo-main', 'demo-side', 'demo-tv'})
        self.assertEqual(panel.output_selector.count(), 3)
        panel.output_selector.setCurrentIndex(2)
        self.assertIn('Currently disabled', panel.connection.text())
        self.assertEqual(property_rows(panel)['enabled'], 'Disabled')


class TestProfilePanelsIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.backend = DemoBackend()
        self.saved = [capture(n, self.backend.outputs()) for n in ('Desk', 'TV')]
        del self.saved[1].settings[0]
        self.saved[1].settings[0].follow_preferred_mode = True
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = ProfileRepository(Path(self.tmp.name) / 'profiles.json')
        self.repo.save(self.saved)
        self.w = Window(DisplayService(self.backend), self.repo, demo=True)
        self.w.select_number(2)
        self.addCleanup(self.w.close)

    def test_properties_stay_saved_when_current_changes(self):
        w = self.w
        self.backend.items[0].mode = self.backend.items[0].modes[1]
        self.backend.items[0].settings = replace(self.backend.items[0].settings, brightness=.2)
        w.refresh()
        w.tabs.setCurrentWidget(w.properties_panel)
        rows = property_rows(w.properties_panel)
        self.assertEqual(rows['resolution'], '2560 × 1440')
        self.assertEqual(rows['brightness'], '65%')
        w.select_number(1)
        rows = property_rows(w.properties_panel)
        self.assertEqual(rows['resolution'], '1920 × 1080')
        self.assertEqual(rows['brightness'], '20%')

    def test_open_diff_and_select_another_profile_read_fresh_without_writes(self):
        w = self.w
        raw = self.repo.path.read_bytes()
        self.backend.items[0].settings = replace(self.backend.items[0].settings, brightness=.2)
        with patch.object(self.backend, 'outputs', wraps=self.backend.outputs) as reads, \
             patch.object(self.backend, 'apply') as apply, patch.object(self.repo, 'save') as save:
            w.tabs.setCurrentWidget(w.diff_panel)
            reads.assert_called_once()
            brightness = next(c for c in w.diff_panel.changes if c.property_name == 'brightness')
            self.assertEqual(brightness.current_value, .2)
            self.assertEqual(brightness.target_value, .65)
            self.backend.items[0].settings = replace(self.backend.items[0].settings, brightness=.3)
            w.select_number(3)
            self.assertEqual(reads.call_count, 2)
            disable = next(c for c in w.diff_panel.changes if c.property_name == 'enabled')
            self.assertEqual(disable.output_name, 'DP-1')
            self.assertEqual(disable.kind, ChangeKind.CHANGED)
            self.assertFalse(any(c.property_name == 'brightness' and c.output_name == 'DP-1'
                                 for c in w.diff_panel.changes))
            self.assertEqual(w.selected().id, self.saved[1].id)
            apply.assert_not_called()
            save.assert_not_called()
        self.assertEqual(self.repo.path.read_bytes(), raw)

    def test_diff_filter_and_unavailable_current_clear_rows(self):
        w = self.w
        self.backend.items[0].settings = replace(self.backend.items[0].settings, brightness=.2)
        w.select_number(3)
        w.tabs.setCurrentWidget(w.diff_panel)
        panel = w.diff_panel
        self.assertTrue(panel.show_info.isEnabled())
        before = len(panel.changes)
        panel.show_info.setChecked(False)
        rows = [panel.tree.topLevelItem(i).child(j).data(0, Qt.ItemDataRole.UserRole)
                for i in range(panel.tree.topLevelItemCount())
                for j in range(panel.tree.topLevelItem(i).childCount())]
        self.assertLess(len(rows), before)
        self.assertTrue(all(c.kind != ChangeKind.INFORMATIONAL for c in rows))
        with patch.object(self.backend, 'outputs', side_effect=DisplayError('display unavailable')):
            self.assertFalse(w.refresh())
        self.assertEqual(panel.changes, [])
        self.assertEqual(panel.tree.topLevelItemCount(), 0)
        self.assertIn('unavailable', panel.summary.text())
        self.assertEqual(w.selected().id, self.saved[1].id)
        self.assertIn('Live connection unknown', w.properties_panel.connection.text())

    def test_current_diff_has_no_target(self):
        w = self.w
        w.tabs.setCurrentWidget(w.diff_panel)
        w.select_number(1)
        self.assertEqual(w.diff_panel.changes, [])
        self.assertIn('Select a saved profile', w.diff_panel.heading.text())


if __name__ == '__main__':
    unittest.main()
