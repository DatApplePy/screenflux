import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PyQt6.QtCore import QEvent, Qt
from PyQt6.QtGui import QKeyEvent
from PyQt6.QtWidgets import QApplication

from screenflux.backends.demo import DemoBackend
from screenflux.core.profile_manager import ProfileManager
from screenflux.core.quick_selection import QuickSelection, SelectionPhase
from screenflux.core.switch_transaction import SwitchResult, commit_switch
from screenflux.errors import DisplayError
from screenflux.gui.quick_switcher import QuickSwitcher
from screenflux.gui.quick_item_delegate import QuickRole
from screenflux.models.settings import QuickSwitcherSettings
from screenflux.gui.profile_icons import profile_icon
from screenflux.integrations.instance_lock import instance_lock
from screenflux.integrations.quick_launcher import _demo_profiles
from screenflux.repositories.profile_repository import ProfileRepository
from screenflux.services.display_service import DisplayService
from screenflux.services.profile_service import capture


class QuickFixture(unittest.TestCase):
    def setUp(self):
        self.backend = DemoBackend()
        self.manager = ProfileManager(DisplayService(self.backend), ProfileRepository(None))
        _demo_profiles(self.manager)
        self.state = self.manager.refresh()
        self.session = QuickSelection(self.state, self.manager.profiles)


class TestQuickSelection(QuickFixture):
    def test_active_initial_selection_and_wrap(self):
        s = self.session
        self.assertEqual(s.profiles[s.index].name, 'General')
        s.cycle()
        self.assertEqual(s.index, 0)  # ignores navigation before activation
        s.activate(True)
        s.cycle(-1)
        self.assertEqual(s.profiles[s.index].name, 'All displays')
        s.cycle()
        self.assertIsNone(s.release())

    def test_unmatched_current_and_missing_outputs(self):
        self.backend.items[0].position = (3, 5)
        self.backend.items[-1].connected = False
        state = self.manager.refresh()
        s = QuickSelection(state, self.manager.profiles)
        self.assertEqual([p.name for p in s.profiles], ['Current', 'General', 'Gaming'])
        s.activate(True)
        s.cycle(-1)
        self.assertEqual(s.release().name, 'Gaming')

    def test_persisted_order_survives_reload_and_topology_filter(self):
        with tempfile.TemporaryDirectory() as d:
            repo = ProfileRepository(Path(d) / 'profiles.json')
            repo.save(self.manager.profiles)
            manager = ProfileManager(DisplayService(self.backend), repo)
            general, gaming, tv, all_displays = manager.load()
            manager.reorder_profiles([tv.id, gaming.id, all_displays.id, general.id])
            restarted = ProfileManager(DisplayService(self.backend), repo)
            restarted.load()
            # Active General is the last row, not necessarily the first.
            s = QuickSelection(restarted.refresh(), restarted.profiles)
            self.assertEqual([p.id for p in s.profiles], [tv.id, gaming.id, all_displays.id, general.id])
            self.assertEqual(s.initial_index, 3)
            s.activate(True)
            s.cycle()
            self.assertEqual(s.release().id, tv.id)
            self.backend.items[-1].connected = False
            filtered = QuickSelection(restarted.refresh(), restarted.profiles)
            self.assertEqual([p.name for p in filtered.profiles], ['Gaming', 'General'])
            self.assertEqual(filtered.profiles[filtered.initial_index].id, general.id)
            self.assertEqual(filtered.initial_index, 1)
            filtered.activate(True)
            filtered.cycle()
            self.assertEqual(filtered.release().id, gaming.id)
            # Selecting and filtering do not change the stored order.
            self.assertEqual([p.id for p in repo.load()], [tv.id, gaming.id, all_displays.id, general.id])

    def test_profile_saved_without_tv_remains_selectable_and_matches_when_disabled(self):
        tv = self.backend.items[-1]
        tv.connected = False
        profile = capture('Without TV', self.backend.items)
        self.manager.profiles = [profile]
        tv.connected = True
        state = self.manager.refresh()
        self.assertEqual(state.active, profile)
        self.assertEqual(QuickSelection(state, [profile]).profiles, [profile])
        tv.enabled = True
        state = self.manager.refresh()
        self.assertIsNone(state.active)
        selection = QuickSelection(state, [profile])
        self.assertEqual([p.name for p in selection.profiles], ['Current', 'Without TV'])
        selection.activate(True)
        selection.cycle()
        self.assertEqual(commit_switch(self.manager, selection.release(), state.current, lambda: True), SwitchResult.KEPT)
        self.assertFalse(tv.enabled)
        self.assertEqual(self.manager.refresh().active, profile)

    def test_no_saved_profiles(self):
        s = QuickSelection(self.state, [])
        s.activate(True)
        s.cycle()
        self.assertIsNone(s.release())

    def test_target_exactly_once(self):
        s = self.session
        s.activate(True)
        s.cycle()
        self.assertEqual(s.release().name, 'Gaming')
        s.cycle()
        self.assertIsNone(s.release())

    def test_cancel_or_missing_meta(self):
        for activate in (True, False):
            s = QuickSelection(self.state, self.manager.profiles)
            s.activate(activate)
            s.cycle()
            s.cancel()
            self.assertIsNone(s.release())

    def test_release_before_activation(self):
        s = self.session
        self.assertIsNone(s.release())
        s.activate(True)
        self.assertEqual(s.phase, SelectionPhase.FINISHED)


class TestSwitchTransaction(QuickFixture):
    def setUp(self):
        super().setUp()
        self.target = self.manager.profiles[1]

    def enabled(self):
        return {o.name for o in self.backend.outputs() if o.enabled}

    def test_keep(self):
        self.assertEqual(commit_switch(self.manager, self.target, self.state.current, lambda: True),
                         SwitchResult.KEPT)
        self.assertEqual(self.enabled(), {'DP-1'})

    def test_reject_restores(self):
        self.assertEqual(commit_switch(self.manager, self.target, self.state.current, lambda: False),
                         SwitchResult.REVERTED)
        self.assertEqual(self.enabled(), {'DP-1', 'DP-2'})

    def test_apply_failure_attempts_rollback(self):
        apply = self.manager.apply
        def fail(change):
            apply(change)
            raise DisplayError('readback mismatch')
        with patch.object(self.manager, 'apply', side_effect=fail):
            with self.assertRaisesRegex(DisplayError, 'Previous configuration restored'):
                commit_switch(self.manager, self.target, self.state.current, lambda: True)
        self.assertEqual(self.enabled(), {'DP-1', 'DP-2'})

    def test_confirmation_exception_restores(self):
        with self.assertRaisesRegex(DisplayError, 'Previous configuration restored'):
            commit_switch(self.manager, self.target, self.state.current, Mock(side_effect=RuntimeError('dialog failed')))
        self.assertEqual(self.enabled(), {'DP-1', 'DP-2'})

    def test_rollback_failure_reported(self):
        with patch.object(self.manager, 'rollback', side_effect=DisplayError('gone')):
            with self.assertRaisesRegex(DisplayError, 'Could not restore'):
                commit_switch(self.manager, self.target, self.state.current, lambda: False)

    def test_external_change_during_selection_does_not_apply(self):
        self.backend.items[0].position = (9, 10)
        with patch.object(self.manager, 'apply') as apply:
            with self.assertRaisesRegex(DisplayError, 'changed while selecting'):
                commit_switch(self.manager, self.target, self.state.current, lambda: True)
            apply.assert_not_called()

    def test_disabled_output_hotplug_during_selection_still_cancels(self):
        self.backend.items[-1].connected = False
        with patch.object(self.manager, 'apply') as apply:
            with self.assertRaisesRegex(DisplayError, 'changed while selecting'):
                commit_switch(self.manager, self.target, self.state.current, lambda: True)
            apply.assert_not_called()

    def test_new_inactive_output_during_selection_still_cancels(self):
        tv = self.backend.items[-1]
        tv.connected = False
        original = self.manager.refresh().current
        tv.connected = True
        with patch.object(self.manager, 'apply') as apply:
            with self.assertRaisesRegex(DisplayError, 'changed while selecting'):
                commit_switch(self.manager, self.target, original, lambda: True)
            apply.assert_not_called()

    def test_same_configuration_without_disabled_output_no_write(self):
        self.backend.items[-1].connected = False
        original = self.manager.refresh().current
        confirm = Mock()
        with patch.object(self.manager, 'apply') as apply:
            self.assertEqual(commit_switch(self.manager, self.manager.profiles[0],
                                           original, confirm), SwitchResult.UNCHANGED)
            apply.assert_not_called()
            confirm.assert_not_called()

    def test_same_configuration_no_apply_or_confirmation(self):
        confirm = Mock()
        with patch.object(self.manager, 'apply') as apply:
            self.assertEqual(commit_switch(self.manager, self.manager.profiles[0],
                                           self.state.current, confirm), SwitchResult.UNCHANGED)
            apply.assert_not_called()
            confirm.assert_not_called()


class TestQuickWidget(QuickFixture):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        super().setUp()
        self.modifiers = Qt.KeyboardModifier.MetaModifier
        self.widget = QuickSwitcher(self.session, lambda _: None, modifier_query=lambda: self.modifiers)
        self.results = []
        self.widget.resolved.connect(lambda target, reason: self.results.append((target, reason)))
        self.addCleanup(self.widget.close)

    def activate(self):
        self.widget.event(QEvent(QEvent.Type.WindowActivate))

    def press(self, key, modifiers=Qt.KeyboardModifier.MetaModifier, repeat=False):
        self.widget.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, key, modifiers, '', repeat))

    def release(self):
        self.modifiers = Qt.KeyboardModifier.NoModifier
        self.widget.keyReleaseEvent(QKeyEvent(QEvent.Type.KeyRelease, Qt.Key.Key_Meta, self.modifiers))

    def test_forward_and_release(self):
        self.activate()
        self.widget.forwarded()
        self.assertEqual(self.widget.list.currentRow(), 1)
        self.release()
        self.widget.forwarded()
        self.release()
        self.assertEqual(len(self.results), 1)
        self.assertEqual(self.results[0][0].name, 'Gaming')

    def test_icons_use_shared_resolver_with_default_and_unknown_names(self):
        self.backend.items[0].position = (9, 10)  # unmatched Current
        self.manager.profiles[1].icon = 'screenflux-not-installed-test-icon'
        self.manager.profiles[2].icon = None
        self.manager.profiles[3].icon = '/tmp/not-a-theme-icon.svg'
        selection = QuickSelection(self.manager.refresh(), self.manager.profiles)
        with patch('screenflux.gui.quick_switcher.profile_icon', wraps=profile_icon) as resolve:
            widget = QuickSwitcher(selection, lambda _: None)
        self.addCleanup(widget.close)
        self.assertEqual(resolve.call_args_list, [call(p.icon) for p in selection.profiles])
        self.assertEqual(widget.list.count(), len(selection.profiles))
        self.assertEqual(widget.list.item(0).text(), 'Current')
        self.assertTrue(widget.list.item(0).data(QuickRole.ACTIVE))
        for row, profile in enumerate(selection.profiles):
            self.assertFalse(widget.list.item(row).icon().isNull())
            self.assertEqual(widget.list.item(row).text(), profile.name)

    def test_icon_rows_keep_initial_marker_and_navigation_order(self):
        general, gaming, tv, all_displays = self.manager.profiles
        self.backend.items[-1].connected = False
        state = self.manager.refresh()
        s = QuickSelection(state, [tv, gaming, all_displays, general])
        widget = QuickSwitcher(s, lambda _: None, modifier_query=lambda: self.modifiers)
        self.addCleanup(widget.close)
        self.assertEqual([widget.list.item(i).text().strip() for i in range(widget.list.count())],
                         ['Gaming', 'General'])
        self.assertEqual(widget.list.currentRow(), 1)
        widget.event(QEvent(QEvent.Type.WindowActivate))
        widget.forwarded()
        self.assertEqual(widget.list.currentRow(), 0)
        self.assertTrue(widget.list.item(1).data(QuickRole.ACTIVE))
        self.assertFalse(widget.list.item(0).data(QuickRole.ACTIVE))
        self.assertFalse(widget.list.item(0).icon().isNull())
        widget.cycle(-1)
        self.assertEqual(widget.list.currentRow(), 1)

    def test_incompatible_rows_are_visible_but_never_selectable(self):
        general, gaming, tv, all_displays = self.manager.profiles
        self.backend.items[-1].connected = False
        selection = QuickSelection(self.manager.refresh(), [tv, gaming, all_displays, general])
        widget = QuickSwitcher(selection, lambda _: None,
                               settings=QuickSwitcherSettings(show_incompatible_profiles=True),
                               modifier_query=lambda: self.modifiers)
        self.addCleanup(widget.close)
        self.assertEqual([widget.list.item(i).text() for i in range(widget.list.count())],
                         ['TV', 'Gaming', 'All displays', 'General'])
        self.assertEqual(widget.list.currentRow(), 3)
        self.assertTrue(widget.list.item(3).data(QuickRole.ACTIVE))
        for row in (0, 2):
            item = widget.list.item(row)
            self.assertFalse(item.data(QuickRole.APPLICABLE))
            self.assertFalse(item.flags() & Qt.ItemFlag.ItemIsEnabled)
            self.assertFalse(item.flags() & Qt.ItemFlag.ItemIsSelectable)
        widget.event(QEvent(QEvent.Type.WindowActivate))
        widget.forwarded()
        self.assertEqual(widget.list.currentRow(), 1)
        widget.cycle(-1)
        self.assertEqual(widget.list.currentRow(), 3)
        widget.cycle(-1)
        self.assertEqual(widget.list.currentRow(), 1)
        results = []
        widget.resolved.connect(lambda target, _: results.append(target))
        self.modifiers = Qt.KeyboardModifier.NoModifier
        widget.keyReleaseEvent(QKeyEvent(QEvent.Type.KeyRelease, Qt.Key.Key_Meta, self.modifiers))
        self.assertEqual(results, [gaming])

    def test_only_incompatible_profiles_leave_current_as_only_target(self):
        self.backend.items[-1].connected = False
        state = self.manager.refresh()
        selection = QuickSelection(state, [self.manager.profiles[2]])
        widget = QuickSwitcher(selection, lambda _: None,
                               settings=QuickSwitcherSettings(show_incompatible_profiles=True),
                               modifier_query=lambda: self.modifiers)
        self.addCleanup(widget.close)
        self.assertEqual([widget.list.item(i).text() for i in range(widget.list.count())],
                         ['Current', 'TV'])
        self.assertTrue(widget.list.item(0).data(QuickRole.ACTIVE))
        widget.event(QEvent(QEvent.Type.WindowActivate))
        widget.cycle()
        self.assertEqual(widget.list.currentRow(), 0)
        self.assertIsNone(selection.release())

    def test_display_count_and_hints_preferences(self):
        self.assertEqual(self.widget.list.item(0).data(QuickRole.DISPLAY_COUNT), 2)
        self.assertEqual(self.widget.list.item(1).data(QuickRole.DISPLAY_COUNT), 1)
        self.assertIn('Active profile', self.widget.list.item(0).data(Qt.ItemDataRole.AccessibleDescriptionRole))
        self.assertIn('2 active displays', self.widget.list.item(0).data(Qt.ItemDataRole.AccessibleDescriptionRole))
        self.assertFalse(self.widget.hints.isHidden())
        compact = QuickSwitcher(self.session, lambda _: None,
                                settings=QuickSwitcherSettings(False, False, False))
        self.addCleanup(compact.close)
        self.assertTrue(compact.hints.isHidden())
        self.assertLess(compact.list.sizeHintForRow(0), self.widget.list.sizeHintForRow(0))
        self.assertNotIn('display', compact.list.item(0).data(Qt.ItemDataRole.AccessibleDescriptionRole))

    def test_long_list_scrolls_to_active_and_highlighted_rows(self):
        # Put the active profile last, so startup and forward wrap must scroll.
        profiles = [capture(f'Long profile {i} ' + 'name ' * 60, self.backend.outputs())
                    for i in range(24)]
        active = self.state.active
        selection = QuickSelection(self.state, [*profiles, active])
        widget = QuickSwitcher(selection, lambda _: None, modifier_query=lambda: self.modifiers)
        self.addCleanup(widget.close)
        widget.show()
        for _ in range(3):
            self.app.processEvents()
        widget._sync_highlight()
        self.app.processEvents()
        self.assertGreater(widget.list.verticalScrollBar().maximum(), 0)
        self.assertTrue(widget.list.viewport().rect().contains(
            widget.list.visualItemRect(widget.list.currentItem())))
        widget.event(QEvent(QEvent.Type.WindowActivate))
        widget.cycle()
        self.app.processEvents()
        self.assertEqual(widget.list.currentRow(), 0)
        self.assertTrue(widget.list.viewport().rect().contains(
            widget.list.visualItemRect(widget.list.currentItem())))
        self.assertEqual(widget.list.item(0).text(), profiles[0].name)
        self.assertLessEqual(widget.width(), 520)
        self.assertFalse(widget.grab().isNull())

    def test_reverse_repeat_and_unchanged(self):
        self.activate()
        self.widget.forwarded()
        self.press(Qt.Key.Key_P, Qt.KeyboardModifier.MetaModifier | Qt.KeyboardModifier.ShiftModifier)
        self.press(Qt.Key.Key_P, repeat=True)
        self.release()
        self.assertIsNone(self.results[0][0])

    def test_fast_release_before_activation(self):
        self.modifiers = Qt.KeyboardModifier.NoModifier
        self.activate()
        self.widget._verify_activation()  # delayed check
        self.assertIsNone(self.results[0][0])
        self.assertIn('activation', self.results[0][1])

    def test_focus_loss_cancels_even_if_changed(self):
        self.activate()
        self.widget.forwarded()
        self.widget.event(QEvent(QEvent.Type.WindowDeactivate))
        self.release()
        self.assertEqual(len(self.results), 1)
        self.assertIsNone(self.results[0][0])

    def test_missed_release_cancels(self):
        self.activate()
        self.widget.forwarded()
        self.modifiers = Qt.KeyboardModifier.NoModifier
        self.widget._check_modifiers()
        self.widget._check_modifiers()
        self.assertIsNone(self.results[0][0])

    def test_forward_after_meta_release_ignored(self):
        self.activate()
        self.modifiers = Qt.KeyboardModifier.NoModifier
        self.widget.forwarded()
        self.release()
        self.assertIsNone(self.results[0][0])

    def test_escape_cancels(self):
        self.activate()
        self.widget.forwarded()
        self.press(Qt.Key.Key_Escape)
        self.assertIsNone(self.results[0][0])


class TestSharedLock(unittest.TestCase):
    def test_manager_and_switcher_use_same_exclusive_lock(self):
        with tempfile.TemporaryDirectory() as d:
            runtime = Path(d)
            first, second = instance_lock(runtime), instance_lock(runtime)
            self.assertTrue(first.tryLock(0))
            try:
                self.assertFalse(second.tryLock(0))
            finally:
                first.unlock()
            self.assertTrue(second.tryLock(0))
            second.unlock()
