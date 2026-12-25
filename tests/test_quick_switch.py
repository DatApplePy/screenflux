import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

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
from screenflux.integrations.instance_lock import instance_lock
from screenflux.integrations.quick_launcher import _demo_profiles
from screenflux.repositories.profile_repository import ProfileRepository
from screenflux.services.display_service import DisplayService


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
