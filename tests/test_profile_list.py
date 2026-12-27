import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PyQt6.QtCore import QMimeData, QPoint, QPointF, Qt
from PyQt6.QtGui import QContextMenuEvent
from PyQt6.QtTest import QSignalSpy, QTest
from PyQt6.QtWidgets import QApplication, QMenu, QMessageBox

from screenflux.backends.demo import DemoBackend
from screenflux.gui.profiles import ProfileListModel, ProfileListView, ProfileRole
from screenflux.gui.profiles.item_delegate import ProfileItemDelegate
from screenflux.gui.window import Window
from screenflux.models.profile_diff import ChangeKind
from screenflux.repositories.profile_repository import ProfileRepository
from screenflux.services.display_service import DisplayService
from screenflux.services.profile_service import capture, create_current_profile


class TestProfileListModel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        backend = DemoBackend()
        self.current = create_current_profile(backend.outputs())
        self.saved = [capture(name, backend.outputs()) for name in ('General', 'Gaming', 'TV')]
        self.model = ProfileListModel()
        self.model.set_profiles(self.current, self.saved, self.saved[0].id)

    def test_roles_and_current_flags(self):
        model = self.model
        current = model.index(0, 0)
        general = model.index(1, 0)
        self.assertEqual(model.rowCount(), 4)
        self.assertEqual(current.data(), 'Current')
        self.assertIsNone(current.data(ProfileRole.ID))
        self.assertFalse(current.data(ProfileRole.MANAGEABLE))
        self.assertFalse(model.flags(current) & Qt.ItemFlag.ItemIsDragEnabled)
        self.assertFalse(current.data(ProfileRole.ACTIVE))
        self.assertEqual(general.data(ProfileRole.ID), self.saved[0].id)
        self.assertTrue(general.data(ProfileRole.ACTIVE))
        self.assertTrue(model.flags(general) & Qt.ItemFlag.ItemIsDragEnabled)
        self.assertEqual(general.data(ProfileRole.DISPLAY_COUNT), 2)
        self.assertFalse(general.data(Qt.ItemDataRole.DecorationRole).isNull())
        self.assertEqual(general.data(ProfileRole.SHORTCUT), 2)

    def test_moves_use_visual_insertion_boundaries(self):
        a, b, c = [p.id for p in self.saved]
        model = self.model
        self.assertEqual(model.order_for_move(a, 4), [b, c, a])
        self.assertEqual(model.order_for_move(c, 1), [c, a, b])
        self.assertEqual(model.order_for_move(b, 4), [a, c, b])
        self.assertEqual(model.order_for_move(a, 3), [b, a, c])
        for profile_id, before in [(a, 0), (a, 1), (a, 2), (c, 5), (None, 3), ('missing', 2)]:
            with self.subTest(profile_id=profile_id, before=before):
                self.assertIsNone(model.order_for_move(profile_id, before))
        self.assertEqual([model.index(i, 0).data() for i in range(4)],
                         ['Current', 'General', 'Gaming', 'TV'])

    def test_no_current_and_read_only(self):
        model = self.model
        a, b, c = [p.id for p in self.saved]
        model.set_profiles(None, self.saved, None)
        self.assertEqual(model.order_for_move(c, 0), [c, a, b])
        model.set_profiles(self.current, self.saved, a, editable=False)
        self.assertFalse(model.index(1, 0).data(ProfileRole.MANAGEABLE))
        self.assertIsNone(model.order_for_move(a, 4))


class TestProfileListView(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        backend = DemoBackend()
        self.current = create_current_profile(backend.outputs())
        self.saved = [capture(name, backend.outputs()) for name in ('General', 'Gaming', 'TV')]
        self.view = ProfileListView()
        self.view.profile_model.set_profiles(self.current, self.saved, self.saved[0].id)
        self.view.resize(310, 260)
        self.view.show()
        self.app.processEvents()
        self.addCleanup(self.view.close)

    def test_overflow_click_targets_row_without_activation(self):
        menu = QSignalSpy(self.view.menu_requested)
        activated = QSignalSpy(self.view.doubleClicked)
        applied = QSignalSpy(self.view.apply_requested)
        index = self.view.model().index(2, 0)
        point = ProfileItemDelegate.menu_rect(self.view.visualRect(index)).center()
        QTest.mouseClick(self.view.viewport(), Qt.MouseButton.LeftButton, pos=point)
        self.assertEqual(len(menu), 1)
        self.assertEqual(menu[0][0], self.saved[1].id)
        self.assertEqual(self.view.currentIndex(), index)
        QTest.mouseDClick(self.view.viewport(), Qt.MouseButton.LeftButton, pos=point)
        self.assertEqual(len(activated), 0)
        self.assertEqual(len(applied), 0)

    def test_keyboard_menu_and_current_is_pinned(self):
        menu = QSignalSpy(self.view.menu_requested)
        self.view.setCurrentIndex(self.view.model().index(0, 0))
        QTest.keyClick(self.view, Qt.Key.Key_F10, Qt.KeyboardModifier.ShiftModifier)
        self.assertEqual(len(menu), 0)
        self.view.setCurrentIndex(self.view.model().index(1, 0))
        QTest.keyClick(self.view, Qt.Key.Key_F10, Qt.KeyboardModifier.ShiftModifier)
        self.assertEqual(len(menu), 1)
        self.assertEqual(menu[0][0], self.saved[0].id)

    def test_context_menu_targets_row_under_cursor(self):
        menu = QSignalSpy(self.view.menu_requested)
        index = self.view.model().index(3, 0)
        pos = self.view.visualRect(index).center()
        self.view.contextMenuEvent(QContextMenuEvent(QContextMenuEvent.Reason.Mouse, pos,
                                                    self.view.viewport().mapToGlobal(pos)))
        self.assertEqual(len(menu), 1)
        self.assertEqual(menu[0][0], self.saved[2].id)

    def test_keyboard_reorder_and_apply_are_separate(self):
        moves = QSignalSpy(self.view.reorder_requested)
        applied = QSignalSpy(self.view.apply_requested)
        self.view.setCurrentIndex(self.view.model().index(1, 0))
        QTest.keyClick(self.view, Qt.Key.Key_Up, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(len(moves), 0)
        QTest.keyClick(self.view, Qt.Key.Key_Down, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(len(moves), 1)
        self.assertEqual(moves[0][0], [self.saved[1].id, self.saved[0].id, self.saved[2].id])
        self.assertEqual(len(applied), 0)
        QTest.keyClick(self.view, Qt.Key.Key_Return)
        self.assertEqual(len(applied), 1)

    def test_drop_handler_rejects_external_drag_and_pinned_boundary(self):
        moves = QSignalSpy(self.view.reorder_requested)
        mime = QMimeData()
        mime.setData(self.view.MIME, self.saved[2].id.encode('ascii'))
        drop = Mock()
        drop.mimeData.return_value = mime
        drop.source.return_value = object()
        row = self.view.visualRect(self.view.model().index(1, 0))
        drop.position.return_value = QPointF(row.topLeft())
        self.view.dropEvent(drop)
        drop.ignore.assert_called_once()
        self.assertEqual(len(moves), 0)
        drop.reset_mock()
        drop.source.return_value = self.view
        current_rect = self.view.visualRect(self.view.model().index(0, 0))
        drop.position.return_value = QPointF(current_rect.topLeft())
        self.view.dropEvent(drop)
        drop.ignore.assert_called_once()
        self.assertEqual(len(moves), 0)
        drop.reset_mock()
        drop.position.return_value = QPointF(row.topLeft() + QPoint(5, 2))
        self.view.dropEvent(drop)
        drop.accept.assert_called_once()
        self.assertEqual(moves[0][0], [self.saved[2].id, self.saved[0].id, self.saved[1].id])
        # Only the receiving Core may change the actual rows.
        self.assertEqual(self.view.model().index(1, 0).data(), 'General')


class TestProfileListIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.backend = DemoBackend()
        self.saved = [capture(name, self.backend.outputs()) for name in ('General', 'Gaming', 'TV')]
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = ProfileRepository(Path(self.tmp.name) / 'profiles.json')
        self.repo.save(self.saved)
        self.window = Window(DisplayService(self.backend), self.repo, demo=True)
        self.window.show()
        self.app.processEvents()
        self.addCleanup(self.window.close)

    def visible_names(self):
        m = self.window.list.model()
        return [m.index(i, 0).data() for i in range(m.rowCount())]

    def test_reorder_persists_preserves_selection_and_updates_active(self):
        w = self.window
        w.select_number(2)
        self.assertEqual(w.selected().id, self.saved[0].id)
        QTest.keyClick(w.list, Qt.Key.Key_Down, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(self.visible_names(), ['Current', 'Gaming', 'General', 'TV'])
        self.assertEqual(self.repo.load(), [self.saved[1], self.saved[0], self.saved[2]])
        self.assertEqual(w.selected().id, self.saved[0].id)
        self.assertTrue(w.list.model().index(1, 0).data(ProfileRole.ACTIVE))
        self.assertTrue(w.refresh())
        self.assertEqual(w.selected().id, self.saved[0].id)

    def test_refresh_and_switch_keep_active_marker_without_disabled_tv(self):
        w = self.window
        self.saved[1].settings[1].enabled = False
        self.saved[2].settings[-1].enabled = True
        self.repo.save(self.saved)
        w.manager.load()
        self.backend.items[-1].connected = False
        raw = self.repo.path.read_bytes()
        self.assertTrue(w.refresh())
        model = w.list.profile_model
        self.assertTrue(model.index_for_id(self.saved[0].id).data(ProfileRole.ACTIVE))
        w.manager.apply(w.manager.prepare_switch(self.saved[1]))
        self.assertTrue(w.refresh())
        self.assertTrue(model.index_for_id(self.saved[1].id).data(ProfileRole.ACTIVE))
        self.assertFalse(model.index_for_id(self.saved[0].id).data(ProfileRole.ACTIVE))
        w.select_number(3)
        w.tabs.setCurrentWidget(w.diff_panel)
        self.assertEqual(w.selected().id, self.saved[1].id)
        self.assertTrue(any(c.output_name == 'HDMI-A-1' and c.property_name == 'connection'
                            for c in w.diff_panel.changes))
        self.assertTrue(all(c.kind is ChangeKind.INFORMATIONAL for c in w.diff_panel.changes))
        self.assertEqual(self.repo.path.read_bytes(), raw)

    def test_omitted_active_output_is_applicable_and_diff_explains_disable(self):
        w = self.window
        tv = self.backend.items[-1]
        tv.connected = False
        profile = capture('Without TV', self.backend.items)
        self.repo.save([profile])
        w.manager.load()
        tv.connected = tv.enabled = True
        raw = self.repo.path.read_bytes()
        self.assertTrue(w.refresh())
        w.select_number(2)
        w.tabs.setCurrentWidget(w.diff_panel)
        self.assertTrue(w.apply_button.isEnabled())
        self.assertTrue(any(c.output_key == tv.key and c.property_name == 'enabled' and
                            c.kind == ChangeKind.CHANGED and c.target_value is False
                            for c in w.diff_panel.changes))
        w.manager.apply(w.manager.prepare_switch(profile))
        self.assertTrue(w.refresh())
        self.assertFalse(tv.enabled)
        self.assertTrue(w.list.profile_model.index_for_id(profile.id).data(ProfileRole.ACTIVE))
        self.assertTrue(all(c.kind == ChangeKind.INFORMATIONAL for c in w.diff_panel.changes))
        self.assertEqual(self.repo.path.read_bytes(), raw)

    def test_failed_reorder_does_not_change_visual_order(self):
        w = self.window
        w.select_number(2)
        before = self.visible_names()
        with patch.object(self.repo, 'save', side_effect=OSError('disk error')), \
             patch('screenflux.gui.window.QMessageBox.warning') as warning, \
             patch.object(self.backend, 'apply') as apply:
            QTest.keyClick(w.list, Qt.Key.Key_Down, Qt.KeyboardModifier.ControlModifier)
            warning.assert_called_once()
            apply.assert_not_called()
        self.assertEqual(self.visible_names(), before)
        self.assertEqual(self.repo.load(), self.saved)
        self.assertEqual(w.selected().id, self.saved[0].id)

    def test_menu_delete_uses_requested_id_not_later_selection(self):
        w = self.window
        with patch.object(QMenu, 'popup'):
            w.open_profile_menu(self.saved[1].id, QPoint())
        menu = w.findChild(QMenu)
        self.assertIsNotNone(menu)
        w.select_number(4)
        with patch('screenflux.gui.window.QMessageBox.question', return_value=QMessageBox.StandardButton.Yes):
            next(action for action in menu.actions() if action.text() == 'Delete profile').trigger()
        self.assertEqual(self.visible_names(), ['Current', 'General', 'TV'])
        self.assertEqual(self.repo.load(), [self.saved[0], self.saved[2]])
        self.assertEqual(w.selected().id, self.saved[2].id)

    def test_current_menu_and_blocked_storage_not_available(self):
        w = self.window
        w.open_profile_menu(None, QPoint())
        self.assertIsNone(w.findChild(QMenu))
        w.storage_available = False
        w.rebuild()
        self.assertFalse(w.list.model().index(1, 0).data(ProfileRole.MANAGEABLE))
        w.reorder_profiles([p.id for p in reversed(self.saved)])
        self.assertEqual(self.repo.load(), self.saved)


if __name__ == '__main__':
    unittest.main()
