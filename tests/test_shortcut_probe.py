import os
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PyQt6.QtCore import QEvent, Qt
from PyQt6.QtGui import QKeyEvent
from PyQt6.QtWidgets import QApplication
from screenflux.shortcut_probe import ShortcutProbe


class TestShortcutProbe(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.log = []
        self.probe = ShortcutProbe(self.log.append)
        self.addCleanup(self.probe.close)
        self.addCleanup(self.probe.timeout.stop)

    def press(self, key, modifiers=Qt.KeyboardModifier.MetaModifier, repeat=False):
        self.probe.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, key, modifiers, '', repeat))

    def test_cycle_and_release(self):
        self.press(Qt.Key.Key_P)
        self.assertEqual(self.probe.list.currentRow(), 1)
        self.press(Qt.Key.Key_P, repeat=True)
        self.assertEqual(self.probe.list.currentRow(), 1)
        self.probe.forwarded()
        self.assertEqual(self.probe.list.currentRow(), 2)
        self.press(Qt.Key.Key_P, Qt.KeyboardModifier.MetaModifier | Qt.KeyboardModifier.ShiftModifier)
        self.assertEqual(self.probe.list.currentRow(), 1)
        self.probe.keyReleaseEvent(QKeyEvent(QEvent.Type.KeyRelease, Qt.Key.Key_Meta, Qt.KeyboardModifier.NoModifier))
        self.assertTrue(self.probe.finished_session)
        self.assertIn('Meta released; simulated selection=Gaming', self.log)

    def test_wrap_and_cancel(self):
        self.press(Qt.Key.Key_P, Qt.KeyboardModifier.MetaModifier | Qt.KeyboardModifier.ShiftModifier)
        self.assertEqual(self.probe.list.currentRow(), 3)
        self.press(Qt.Key.Key_Escape)
        self.assertTrue(self.probe.finished_session)
        self.assertIn('Esc; cancelled', self.log)
