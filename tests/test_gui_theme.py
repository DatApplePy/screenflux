"""Offscreen checks for theme roles and logical widget geometry."""
import os
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QPalette
from PyQt6.QtWidgets import QApplication

from screenflux.backends.demo import DemoBackend
from screenflux.core.profile_manager import ProfileManager
from screenflux.core.quick_selection import QuickSelection
from screenflux.gui.confirm import Confirm
from screenflux.gui.dialogs.icon_picker import IconPickerDialog
from screenflux.gui.preview import Preview, display_colors, fitted_lines
from screenflux.gui.quick_switcher import QuickSwitcher
from screenflux.gui.window import Window
from screenflux.integrations.quick_launcher import _demo_profiles
from screenflux.repositories.profile_repository import ProfileRepository
from screenflux.services.display_service import DisplayService
from screenflux.services.profile_service import capture


class TestGUITheme(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        font = self.app.font()
        self.addCleanup(self.app.setFont, font)

    def set_font(self, points):
        font = QFont(self.app.font())
        font.setPointSize(points)
        self.app.setFont(font)
        self.app.processEvents()

    def show(self, widget):
        self.addCleanup(widget.close)
        widget.show()
        self.app.processEvents()
        return widget

    def test_long_profile_headings_do_not_expand_manager(self):
        self.set_font(22)
        backend = DemoBackend()
        window = self.show(Window(DisplayService(backend), ProfileRepository(None), demo=True))
        short = capture('General', backend.outputs())
        long = capture('A very long <profile> name ' * 25, backend.outputs())
        window.profiles = [short, long]
        window.rebuild()
        window.select_number(2)
        self.app.processEvents()
        width = window.width()
        for tab in (0, 1, 2):
            window.tabs.setCurrentIndex(tab)
            window.select_number(3)
            self.app.processEvents()
            self.assertLessEqual(window.width(), width)
        for panel in (window.properties_panel, window.diff_panel):
            self.assertIn(long.name, panel.heading.accessibleName())
            self.assertIn('&lt;profile&gt;', panel.heading.toolTip())

    def test_preview_details_elide_without_overlapping_preview(self):
        for points in (10, 22):
            with self.subTest(points=points):
                self.set_font(points)
                window = self.show(Window(DisplayService(DemoBackend()),
                                          ProfileRepository(None), demo=True))
                original = window.detail.text()
                window.resize(1, 1)
                self.app.processEvents()
                detail = window.detail
                self.assertLess(window.preview.geometry().bottom(), detail.geometry().top())
                self.assertGreaterEqual(detail.height(), detail.sizeHint().height())
                self.assertLessEqual(detail.geometry().bottom(), detail.parentWidget().rect().bottom())
                lines = detail.elided_lines(detail.contentsRect().width())
                self.assertEqual(len(lines), len(original.splitlines()))
                self.assertTrue(all(detail.fontMetrics().horizontalAdvance(line) <= detail.width()
                                    for line in lines))
                if points == 22:
                    self.assertTrue(any(line.endswith('…') for line in lines))
                self.assertEqual(detail.text(), original)
                self.assertEqual(detail.accessibleName(), original)
                self.assertIn('DP-1', detail.toolTip())
                self.assertIn('DP-2', detail.toolTip())
                # Growing the window restores the original lines automatically.
                detail_lines = detail.elided_lines(max(detail.fontMetrics().horizontalAdvance(line)
                                                       for line in original.splitlines()) + 10)
                self.assertEqual(detail_lines, original.splitlines())
                window.close()

    def test_confirmation_message_fits_large_fonts(self):
        for points in (10, 16, 22):
            with self.subTest(points=points):
                self.set_font(points)
                dialog = self.show(Confirm(None, 30))
                label = dialog.countdown
                self.assertGreaterEqual(label.height(), label.heightForWidth(label.width()))
                dialog.remaining = 9
                dialog.update_text()
                self.app.processEvents()
                self.assertGreaterEqual(label.height(), label.heightForWidth(label.width()))
                dialog.close()

    def test_icon_picker_grid_accommodates_font_and_icon(self):
        for points in (10, 16, 22):
            with self.subTest(points=points):
                self.set_font(points)
                dialog = self.show(IconPickerDialog('General', None))
                choices = dialog.choices
                grid = choices.gridSize()
                metrics = choices.fontMetrics()
                self.assertGreaterEqual(grid.height(), choices.iconSize().height() + metrics.height())
                for i in range(choices.count()):
                    self.assertGreaterEqual(grid.width(), metrics.horizontalAdvance(choices.item(i).text()))
                dialog.close()

    def test_quick_switcher_hint_and_rows_fit_large_font(self):
        self.set_font(22)
        manager = ProfileManager(DisplayService(DemoBackend()), ProfileRepository(None))
        _demo_profiles(manager)
        selection = QuickSelection(manager.refresh(), manager.profiles)
        popup = self.show(QuickSwitcher(selection, log=lambda _: None,
                                        modifier_query=lambda: Qt.KeyboardModifier.MetaModifier))
        self.assertLessEqual(popup.width(), 520)
        self.assertGreaterEqual(popup.hints.height(), popup.hints.heightForWidth(popup.hints.width()))
        self.assertGreaterEqual(popup.list.sizeHintForRow(0), popup.list.fontMetrics().height() * 2)
        self.assertEqual(popup.grab().devicePixelRatio(), popup.devicePixelRatio())

    def test_preview_uses_matching_palette_roles(self):
        role = QPalette.ColorRole
        backend = DemoBackend()
        preview = self.show(Preview())
        preview.set_profile(backend.outputs(), capture('General', backend.outputs()))
        for background, alternate, foreground, accent, accent_text, expected in (
            ('#ffffff', '#ffffff', '#202020', '#ffed90', '#202020', '#f2f2f2'),
            ('#fafafa', '#f5f5f5', '#202020', '#ffed90', '#202020', '#e9e9e9'),
            ('#202020', '#202020', '#f0f0f0', '#183e80', '#ffffff', '#2b2b2b'),
            ('#202020', '#282c30', '#f0f0f0', '#183e80', '#ffffff', '#33373a'),
            ('#000000', '#000000', '#f0f0f0', '#183e80', '#ffffff', '#0d0d0d'),
        ):
            with self.subTest(background=background):
                palette = QPalette()
                palette.setColor(role.Base, QColor(background))
                palette.setColor(role.AlternateBase, QColor(alternate))
                palette.setColor(role.Text, QColor(foreground))
                palette.setColor(role.Highlight, QColor(accent))
                palette.setColor(role.HighlightedText, QColor(accent_text))
                preview.setPalette(palette)
                self.assertEqual(display_colors(preview.palette(), True)[:2],
                                 (QColor(accent), QColor(accent_text)))
                fill, text, border = display_colors(preview.palette(), False)
                self.assertEqual(fill.name(), expected)
                self.assertEqual(text, QColor(foreground))
                self.assertEqual(border, palette.color(role.Mid))
                self.assertGreater(abs(fill.lightnessF() - QColor(background).lightnessF()),
                                   abs(QColor(alternate).lightnessF() - QColor(background).lightnessF()))
                self.assertFalse(preview.grab().isNull())

    def test_preview_labels_fit_or_are_available_as_description(self):
        self.set_font(22)
        metrics = QFontMetrics(self.app.font())
        lines = ['DP-1', 'Primary', 'Not connected']
        self.assertEqual(fitted_lines(lines, metrics, QRectF(0, 0, 100, 1)), [])
        fitted = fitted_lines(lines, metrics, QRectF(0, 0, 80, metrics.height()))
        self.assertEqual(len(fitted), 1)
        self.assertLessEqual(metrics.horizontalAdvance(fitted[0]), 80)

        backend = DemoBackend()
        profile = capture('General', backend.outputs())
        backend.items[0].connected = False
        preview = self.show(Preview())
        preview.set_profile(backend.outputs(), profile)
        self.assertIn('DP-1', preview.accessibleDescription())
        self.assertIn('Primary', preview.accessibleDescription())
        self.assertIn('Not connected', preview.accessibleDescription())
        self.assertIn('Not connected', preview.toolTip())
        self.assertFalse(preview.grab().isNull())
