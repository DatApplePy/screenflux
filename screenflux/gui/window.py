from __future__ import annotations

import logging
import re
from collections.abc import Callable
from pathlib import Path

from PyQt6.QtCore import QSignalBlocker, Qt
from PyQt6.QtGui import QIcon, QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMenu,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..core.profile_manager import ProfileManager
from ..core.switch_transaction import RollbackError, SwitchResult, commit_switch
from ..errors import DisplayError
from ..models import DisplayConfiguration, DisplaySnapshot, Output, Profile, ProfileType
from ..models.settings import Settings
from ..repositories.profile_repository import ProfileRepository
from ..repositories.settings_repository import SettingsRepository, settings_path_for
from ..services.display_service import DisplayService
from ..services.profile_service import can_apply
from .confirm import confirmation_for_switch
from .dialogs.icon_picker import IconPickerDialog
from .dialogs.profile_rename import ProfileRenameDialog
from .dialogs.profile_import import ProfileImportDialog
from .dialogs.settings_dialog import SettingsDialog
from .display_configurator import DisplayConfiguratorLauncher
from .feedback import show_failure
from .panels.profile_diff import ProfileDiffPanel
from .panels.properties import PropertiesPanel
from .preview import Preview
from .profiles import ProfileListView
from .widgets import ElidedLabel


logger = logging.getLogger(__name__)


class Window(QDialog):
    """Orchestrate the Qt UI; delegate display and storage operations."""

    def __init__(self, service: DisplayService, repository: ProfileRepository, launcher=None, *,
                 demo: bool = False, on_logging_changed: Callable[[str], None] | None = None):
        super().__init__()
        self.manager = ProfileManager(service, repository)
        self.on_logging_changed = on_logging_changed
        self.settings_repository = SettingsRepository(
            None if demo else settings_path_for(repository.path))
        self.outputs: list[Output] = []
        self.current: DisplaySnapshot | None = None
        self.storage_available = True
        self.configurator_busy = False
        self.launcher = launcher if launcher is not None else (None if demo else DisplayConfiguratorLauncher(self))
        if self.launcher is not None:
            self.launcher.completed.connect(self._configurator_finished)

        self.setWindowTitle("ScreenFlux")
        self.resize(1050, 600)
        config_error = self._load_profiles()
        self._build_ui()
        self._connect_shortcuts()
        self.refresh()
        if config_error:
            self.status.setText(config_error)
        self.list.setFocus()

    def _load_profiles(self) -> str:
        try:
            self.manager.load()
        except (OSError, ValueError, TypeError, KeyError) as exc:
            self.storage_available = False
            logger.error('Could not read profiles %s: %s', self.manager.repository.path, exc)
            logger.debug('Profile storage failure details', exc_info=True)
            return f"Could not read profiles: {exc}"
        return ""

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 18)
        root.setSpacing(12)
        self._build_header(root)
        self._build_body(root)
        self._build_footer(root)

    def _build_header(self, root: QVBoxLayout) -> None:
        header = QHBoxLayout()
        root.addLayout(header)
        title = QLabel("Switch displays")
        font = title.font()
        font.setPointSize(20)
        font.setBold(True)
        title.setFont(font)
        header.addWidget(title)
        header.addStretch()
        refresh = QPushButton("Refresh")
        refresh.clicked.connect(self.refresh)
        header.addWidget(refresh)

        self.config_button = QPushButton("Display Configuration")
        self.config_button.setToolTip(
            "Open KDE Display Configuration to modify Current. Apply your changes and "
            "close the configurator, then use Save Current to create a profile or "
            "Update from Current in a saved profile's menu."
        )
        self.config_button.clicked.connect(self.open_configurator)
        self.config_button.setEnabled(self.launcher is not None)
        header.insertWidget(header.count() - 1, self.config_button)

        self.settings_button = QPushButton(QIcon.fromTheme('preferences-system'), 'Settings')
        self.settings_button.setToolTip('Configure ScreenFlux preferences.')
        self.settings_button.clicked.connect(self.open_settings)
        header.addWidget(self.settings_button)

    def _build_body(self, root: QVBoxLayout) -> None:
        body = QHBoxLayout()
        root.addLayout(body, 1)
        body.setSpacing(16)
        left = QVBoxLayout()
        body.addLayout(left, 1)
        left.addWidget(QLabel("Profiles"))
        self.list = ProfileListView(self)
        self.list.selectionModel().currentChanged.connect(self._profile_selection_changed)
        self.list.doubleClicked.connect(lambda _: self.apply())
        self.list.apply_requested.connect(self.apply)
        self.list.menu_requested.connect(self.open_profile_menu)
        self.list.reorder_requested.connect(self.reorder_profiles)
        left.addWidget(self.list, 1)
        buttons = QHBoxLayout()
        left.addLayout(buttons)
        self.save_button = QPushButton("Save Current")
        self.save_button.clicked.connect(self.save_current)
        buttons.addWidget(self.save_button)
        self.import_button = QPushButton("Import profile…")
        self.import_button.setToolTip("Import a saved profile from a ScreenFlux JSON file without applying it.")
        self.import_button.clicked.connect(self.import_profile)
        self.import_button.setEnabled(self.storage_available)
        buttons.addWidget(self.import_button)

        right = QVBoxLayout()
        body.addLayout(right, 2)
        self.tabs = QTabWidget()
        layout_panel = QWidget()
        preview_layout = QVBoxLayout(layout_panel)
        preview_layout.setContentsMargins(0, 4, 0, 0)
        self.preview = Preview()
        preview_layout.addWidget(self.preview, 1)
        self.detail = ElidedLabel(multiline=True)
        preview_layout.addWidget(self.detail)
        self.properties_panel = PropertiesPanel()
        self.diff_panel = ProfileDiffPanel()
        self.tabs.addTab(layout_panel, "Layout")
        self.tabs.addTab(self.properties_panel, "Properties")
        self.tabs.addTab(self.diff_panel, "Diff")
        self.tabs.currentChanged.connect(self._profile_selection_changed)
        right.addWidget(self.tabs, 1)

    def _build_footer(self, root: QVBoxLayout) -> None:
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        root.addWidget(self.status)
        footer = QHBoxLayout()
        root.addLayout(footer)
        keyboard_hint = QLabel("↑ ↓  Select     Enter  Apply     Esc  Close")
        keyboard_hint.setWordWrap(True)
        footer.addWidget(keyboard_hint, 1)
        close = QPushButton("Close")
        close.clicked.connect(self.reject)
        footer.addWidget(close)
        self.apply_button = QPushButton("Apply profile")
        self.apply_button.setDefault(True)
        self.apply_button.clicked.connect(self.apply)
        footer.addWidget(self.apply_button)

    def _connect_shortcuts(self) -> None:
        self.shortcuts = []
        for n in range(1, 10):
            shortcut = QShortcut(QKeySequence(str(n)), self)
            shortcut.activated.connect(lambda n=n: self.select_number(n))
            self.shortcuts.append(shortcut)

    @property
    def profiles(self) -> list[Profile]:
        return self.manager.profiles

    @profiles.setter
    def profiles(self, value: list[Profile]) -> None:
        self.manager.profiles = value

    def refresh(self) -> bool:
        if self.configurator_busy:
            return False
        try:
            state = self.manager.refresh()
            self.outputs = state.outputs
            self.current = state.current
        except DisplayError as exc:
            self.outputs = []
            self.current = None
            self._render_profiles(None)
            logger.error('Could not refresh displays: %s', exc)
            logger.debug('Display refresh failure details', exc_info=True)
            self.status.setText(f'Could not read displays: {exc}')
            self.save_button.setEnabled(False)
            return False

        self._render_profiles(state.active)
        self.save_button.setEnabled(self.storage_available)
        count = sum(o.enabled for o in self.outputs)
        self.status.setText(
            f"{len(self.outputs)} connected displays · {count} currently active"
            if self.storage_available else "Profile storage unavailable; existing file is protected."
        )
        if self.manager.state_warning:
            self.status.setText(f"{self.status.text()} · {self.manager.state_warning}")
        return True

    def rebuild(self) -> None:
        self._render_profiles(self.manager.matching_profile(self.outputs))

    def _render_profiles(self, active: Profile | None) -> None:
        selected = self.selected()
        model = self.list.profile_model
        with QSignalBlocker(self.list.selectionModel()):
            model.set_profiles(self.current, self.profiles, active.id if active else None,
                               editable=self.storage_available)
            index = model.index_for_id(selected.id if selected else None)
            if not index.isValid():
                index = model.index(0, 0)
            self.list.setCurrentIndex(index)
        self.selection_changed()

    def select_number(self, n: int) -> None:
        index = self.list.profile_model.index(n - 1, 0)
        if index.isValid():
            self.list.setCurrentIndex(index)

    def selected(self) -> DisplayConfiguration | None:
        return self.list.profile_model.profile_at(self.list.currentIndex())

    def _profile_selection_changed(self, *_):
        profile = self.selected()
        if (self.tabs.currentWidget() is self.diff_panel and profile is not None
                and profile.kind == ProfileType.CUSTOM and not self.configurator_busy):
            # Opening Diff or choosing another profile on that tab starts a
            # fresh read. rebuild() refreshes the panels directly, so no loop.
            self.refresh()
        else:
            self.selection_changed()

    def selection_changed(self) -> None:
        profile = self.selected()
        self.preview.set_profile(self.outputs, profile)
        connected = {o.key for o in self.outputs if o.connected} if self.current is not None else None
        self.properties_panel.set_profile(profile, connected)
        self.diff_panel.set_profiles(self.current, profile, self.outputs)
        active = [s for s in profile.settings if s.enabled] if profile else []
        names = {s.key: s.name for s in active}
        self.detail.setText(
            "\n".join(
                f"{s.name}: {s.mode or 'default mode'}"
                + f" · Priority {s.priority}"
                + (f" · {s.properties.brightness:.0%} brightness" if s.properties.brightness is not None else "")
                + (f" · Mirrors {names.get(s.mirror_key, s.mirror_key)}" if s.mirror_key else "")
                for s in active
            )
        )
        self.apply_button.setEnabled(can_apply(profile, self.outputs))

    def save_current(self) -> None:
        if self.configurator_busy or not self.storage_available:
            return
        try:
            name, ok = QInputDialog.getText(self, "Save profile", "Profile name:")
            name = name.strip()
            if not ok or not name:
                return
            if name.casefold() == "current":
                QMessageBox.warning(self, "Reserved name", "Current is reserved.")
                return
            if not self.refresh():
                return
            created = self.manager.create_profile(self.current, name)
            self.rebuild()
            self.list.setCurrentIndex(self.list.profile_model.index_for_id(created.id))
        except (DisplayError, OSError, ValueError, TypeError, KeyError) as exc:
            show_failure(self, "Unable to save", exc)

    def _editable_profile(self, profile_id: str) -> Profile | None:
        if self.configurator_busy or not self.storage_available:
            return None
        return next((p for p in self.profiles if p.id == profile_id and p.kind == ProfileType.CUSTOM), None)

    def open_profile_menu(self, profile_id: str, position) -> None:
        if self._editable_profile(profile_id) is None:
            return
        menu = QMenu(self)
        for label, handler in (
            ("Rename…", self.rename_profile),
            ("Update from Current…", self.update_profile),
            ("Change icon…", self.change_profile_icon),
            ("Edit description…", self.edit_profile_description),
        ):
            action = menu.addAction(label)
            action.triggered.connect(lambda checked=False, callback=handler: callback(profile_id))
        menu.addAction("Export…", lambda: self.export_profile(profile_id))
        menu.addSeparator()
        menu.addAction("Delete profile", lambda: self.delete_profile(profile_id))
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(position)

    def rename_profile(self, profile_id: str) -> None:
        profile = self._editable_profile(profile_id)
        if profile is None:
            return
        dialog = ProfileRenameDialog(profile.name,
                                     lambda name: self.manager.validate_name(name, excluding=profile_id), self)
        try:
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            profile = self._editable_profile(profile_id)
            if profile is None or dialog.validated_name == profile.name:
                return
            self.manager.rename_profile(profile_id, dialog.validated_name)
        except (OSError, ValueError, TypeError, KeyError) as exc:
            show_failure(self, "Could not rename profile", exc)
            return
        finally:
            dialog.deleteLater()
        self.rebuild()

    def update_profile(self, profile_id: str) -> None:
        profile = self._editable_profile(profile_id)
        if profile is None:
            return
        answer = QMessageBox.question(
            self, "Update profile?",
            f"Replace the saved display configuration of {profile.name} with Current?\n\n"
            "The current live configuration will be captured after confirmation. "
            "Your displays, profile name, icon, description and list position will not be changed.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes or self._editable_profile(profile_id) is None:
            return
        try:
            self.manager.update_profile(profile_id)
        except (DisplayError, OSError, ValueError, TypeError, KeyError) as exc:
            show_failure(self, "Could not update profile", exc)
            return
        # Refresh the live snapshot and active marker independently of the
        # newly stored configuration. The Core captured fresh state itself.
        self.refresh()

    def change_profile_icon(self, profile_id: str) -> None:
        profile = self._editable_profile(profile_id)
        if profile is None:
            return
        dialog = IconPickerDialog(profile.name, profile.icon, self)
        try:
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            profile = self._editable_profile(profile_id)
            if profile is None or dialog.selected_icon == profile.icon:
                return
            self.manager.update_metadata(profile_id, icon=dialog.selected_icon, description=profile.description)
        except (OSError, ValueError, TypeError, KeyError) as exc:
            show_failure(self, "Could not change profile icon", exc)
            return
        finally:
            dialog.deleteLater()
        self.rebuild()

    def edit_profile_description(self, profile_id: str) -> None:
        profile = self._editable_profile(profile_id)
        if profile is None:
            return
        text, ok = QInputDialog.getMultiLineText(self, "Edit description", "Description (optional):",
                                                profile.description or "")
        if not ok:
            return
        description = text.strip() or None
        profile = self._editable_profile(profile_id)
        if profile is None or description == profile.description:
            return
        try:
            self.manager.update_metadata(profile_id, icon=profile.icon, description=description)
        except (OSError, ValueError, TypeError, KeyError) as exc:
            show_failure(self, "Could not edit profile description", exc)
            return
        self.rebuild()

    def import_profile(self) -> None:
        if self.configurator_busy or not self.storage_available:
            return
        path, _ = QFileDialog.getOpenFileName(self, "Import profile", "", "ScreenFlux profiles (*.json);;All files (*)")
        if not path:
            return
        try:
            profile = self.manager.read_import(Path(path))
            dialog = ProfileImportDialog(profile, self.manager.validate_name,
                                         as_copy=self.manager.has_profile_id(profile.id), parent=self)
            try:
                if dialog.exec() != QDialog.DialogCode.Accepted:
                    return
                if self.configurator_busy or not self.storage_available:
                    return
                imported = self.manager.import_profile(profile, dialog.validated_name, as_copy=dialog.as_copy)
            finally:
                dialog.deleteLater()
        except (OSError, ValueError, TypeError, KeyError) as exc:
            show_failure(self, "Could not import profile", exc)
            return
        self.rebuild()
        self.list.setCurrentIndex(self.list.profile_model.index_for_id(imported.id))
        self.status.setText("Profile imported. Displays unchanged.")

    def export_profile(self, profile_id: str) -> None:
        profile = self._editable_profile(profile_id)
        if profile is None:
            return
        filename = re.sub(r'[^\w.-]+', '_', profile.name).strip('._') or 'profile'
        path, _ = QFileDialog.getSaveFileName(
            self, "Export profile", f"{filename}.screenflux.json", "ScreenFlux profiles (*.json)",
            options=QFileDialog.Option.DontConfirmOverwrite)
        if not path:
            return
        destination = Path(path)
        if not destination.suffix:
            destination = destination.with_suffix('.json')
        overwrite = destination.exists() or destination.is_symlink()
        if overwrite and QMessageBox.question(
                self, "Replace file?", "The selected export file already exists. Replace it?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        if self._editable_profile(profile_id) is None:
            return
        try:
            self.manager.export_profile(profile_id, destination, overwrite=overwrite)
        except (OSError, ValueError, TypeError, KeyError) as exc:
            show_failure(self, "Could not export profile", exc)
            return
        self.status.setText("Profile exported. Displays unchanged.")

    def delete_profile(self, profile_id: str) -> None:
        profile = self._editable_profile(profile_id)
        if profile is None:
            return
        if QMessageBox.question(self, "Delete profile?", f"Delete {profile.name}?") != QMessageBox.StandardButton.Yes:
            return
        try:
            self.manager.delete(profile_id)
        except (OSError, ValueError, TypeError, KeyError) as exc:
            show_failure(self, "Could not delete profile", exc)
            return
        self.rebuild()
        if self.manager.state_warning:
            QMessageBox.warning(self, "Application state", self.manager.state_warning)

    def reorder_profiles(self, ordered_ids: list[str]) -> None:
        if self.configurator_busy or not self.storage_available:
            return
        try:
            self.manager.reorder_profiles(ordered_ids)
        except (OSError, ValueError, TypeError, KeyError) as exc:
            show_failure(self, "Could not reorder profiles", exc)
            return
        self.rebuild()

    def apply(self) -> None:
        profile = self.selected()
        if self.configurator_busy or not can_apply(profile, self.outputs):
            return
        try:
            confirm = confirmation_for_switch(self.settings_repository, self)
            result = commit_switch(self.manager, profile, None, confirm)
        except RollbackError as exc:
            show_failure(self, "Restore failed", exc, critical=True)
            self.refresh()
            return
        except DisplayError as exc:
            show_failure(self, "Profile failed", exc)
            self.refresh()
            return
        except Exception as exc:
            show_failure(self, "Unexpected profile switch failure", exc, critical=True,
                         hint='Check the current display configuration before trying again.')
            self.refresh()
            return
        self.refresh()
        if result is not SwitchResult.REVERTED:
            if self.manager.state_warning:
                QMessageBox.warning(self, "Application state", self.manager.state_warning)
            self.accept()

    def open_settings(self) -> None:
        if self.configurator_busy:
            return
        try:
            settings = self.settings_repository.load()
        except (OSError, ValueError) as exc:
            show_failure(
                self, 'Could not read settings', exc,
                hint=('The existing settings file will not be overwritten. '
                      f'Check or move the file before reopening Settings:\n{self.settings_repository.path}'),
            )
            return

        dialog = SettingsDialog(settings, self._save_settings, self)
        try:
            if dialog.exec() == QDialog.DialogCode.Accepted:
                self.status.setText('Settings saved. Displays unchanged.')
        finally:
            dialog.deleteLater()

    def _save_settings(self, settings: Settings) -> None:
        self.settings_repository.save(settings)
        if self.on_logging_changed is not None:
            self.on_logging_changed(settings.logging.level)
        logger.info('Settings saved; configured log level=%s', settings.logging.level)

    def open_configurator(self) -> None:
        if self.configurator_busy or self.launcher is None:
            return
        self.configurator_busy = True
        self.status.setText('Display Configurator is open…')
        self.setEnabled(False)
        self.launcher.start()

    def _configurator_finished(self, success: bool, message: str) -> None:
        if not self.configurator_busy:
            return
        self.configurator_busy = False
        self.refresh()
        self.setEnabled(True)
        if not success:
            show_failure(self, 'Display Configurator', message or 'Could not open Display Configurator.')

    def reject(self) -> None:
        if not self.configurator_busy:
            super().reject()

    def closeEvent(self, event) -> None:
        if self.configurator_busy:
            event.ignore()
        else:
            super().closeEvent(event)
