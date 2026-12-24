from __future__ import annotations

from dataclasses import replace

from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from ..errors import DisplayError
from ..models import Output, Profile, ProfileType
from ..repositories.profile_repository import ProfileRepository
from ..services.display_service import DisplayChange, DisplayService
from ..services.profile_service import can_apply, create_current_profile
from .confirm import Confirm
from .display_configurator import DisplayConfiguratorLauncher
from .preview import Preview


class Window(QDialog):
    """Orchestrate the Qt UI; delegate display and storage operations."""

    def __init__(self, service: DisplayService, repository: ProfileRepository, launcher=None, *, demo: bool = False):
        super().__init__()
        self.service = service
        self.repository = repository
        self.outputs: list[Output] = []
        self.profiles: list[Profile] = []
        self.current: Profile | None = None
        self.storage_available = True
        self.configurator_busy = False
        self.launcher = launcher if launcher is not None else (None if demo else DisplayConfiguratorLauncher(self))
        if self.launcher is not None:
            self.launcher.completed.connect(self._configurator_finished)

        self.setWindowTitle("ScreenSwitch")
        self.resize(760, 470)
        config_error = self._load_preferences()
        self._build_ui()
        self._connect_shortcuts()
        self.refresh()
        if config_error:
            self.status.setText(config_error)
        self.list.setFocus()

    def _load_preferences(self) -> str:
        try:
            self.profiles = self.repository.load()
        except (OSError, ValueError, TypeError, KeyError) as exc:
            self.storage_available = False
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
            "close the configurator, then use Save Current to create a profile."
        )
        self.config_button.clicked.connect(self.open_configurator)
        self.config_button.setEnabled(self.launcher is not None)
        header.insertWidget(header.count() - 1, self.config_button)

    def _build_body(self, root: QVBoxLayout) -> None:
        body = QHBoxLayout()
        root.addLayout(body, 1)
        body.setSpacing(16)
        left = QVBoxLayout()
        body.addLayout(left, 1)
        left.addWidget(QLabel("Profiles"))
        self.list = QListWidget()
        self.list.currentRowChanged.connect(self.selection_changed)
        self.list.itemActivated.connect(lambda _: self.apply())
        left.addWidget(self.list, 1)
        buttons = QHBoxLayout()
        left.addLayout(buttons)
        self.save_button = QPushButton("Save Current")
        self.save_button.clicked.connect(self.save_current)
        buttons.addWidget(self.save_button)
        self.delete = QPushButton("Delete profile")
        self.delete.clicked.connect(self.delete_current)
        buttons.addWidget(self.delete)

        right = QVBoxLayout()
        body.addLayout(right, 1)
        self.preview = Preview()
        right.addWidget(self.preview, 1)
        self.detail = QLabel()
        self.detail.setWordWrap(True)
        right.addWidget(self.detail)

    def _build_footer(self, root: QVBoxLayout) -> None:
        self.status = QLabel()
        self.status.setWordWrap(True)
        root.addWidget(self.status)
        footer = QHBoxLayout()
        root.addLayout(footer)
        footer.addWidget(QLabel("↑ ↓  Select     Enter  Apply     Esc  Close"))
        footer.addStretch()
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

    def persist(self, profiles: list[Profile]) -> bool:
        try:
            self.repository.save(profiles)
        except (OSError, ValueError, TypeError, KeyError) as exc:
            QMessageBox.warning(self, "Could not save profiles", str(exc))
            return False
        return True

    def refresh(self) -> bool:
        if self.configurator_busy:
            return False
        try:
            self.outputs = self.service.connected_outputs()
            self.current = create_current_profile(self.outputs)
        except DisplayError as exc:
            self.outputs = []
            self.current = None
            self.rebuild()
            self.status.setText(str(exc))
            self.save_button.setEnabled(False)
            return False

        self.rebuild()
        self.save_button.setEnabled(self.storage_available)
        count = sum(o.enabled for o in self.outputs)
        self.status.setText(
            f"{len(self.outputs)} connected displays · {count} currently active"
            if self.storage_available else "Profile storage unavailable; existing file is protected."
        )
        return True

    def visible_profiles(self) -> list[Profile]:
        return ([self.current] if self.current else []) + self.profiles

    def rebuild(self) -> None:
        self.list.clear()
        for i, profile in enumerate(self.visible_profiles()):
            self.list.addItem(f"{i + 1}. {profile.name}" if i < 9 else profile.name)
        if self.list.count():
            self.list.setCurrentRow(0)
        self.selection_changed()

    def select_number(self, n: int) -> None:
        if n <= self.list.count():
            self.list.setCurrentRow(n - 1)

    def selected(self) -> Profile | None:
        row = self.list.currentRow()
        profiles = self.visible_profiles()
        return profiles[row] if 0 <= row < len(profiles) else None

    def selection_changed(self) -> None:
        profile = self.selected()
        self.preview.set_profile(self.outputs, profile)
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
        self.delete.setEnabled(
            self.storage_available and profile is not None and profile.kind == ProfileType.CUSTOM
        )

    def save_current(self) -> None:
        if self.configurator_busy or not self.storage_available or not self.refresh():
            return
        snapshot = self.current
        snapshot = replace(snapshot, name="", kind=ProfileType.CUSTOM)
        self._save_snapshot(snapshot)

    def _save_snapshot(self, snapshot: Profile) -> None:
        try:
            name, ok = QInputDialog.getText(self, "Save profile", "Profile name:")
            name = name.strip()
            if not ok or not name:
                return
            if name.casefold() == "current":
                QMessageBox.warning(self, "Reserved name", "Current is reserved.")
                return
            profiles = list(self.profiles)
            if any(p.name == name for p in profiles):
                if (
                    QMessageBox.question(self, "Replace profile?", f"Replace {name}?")
                    != QMessageBox.StandardButton.Yes
                ):
                    return
                profiles = [p for p in profiles if p.name != name]
            snapshot.name = name
            profiles.append(snapshot)
            if not self.persist(profiles):
                return
            self.profiles = profiles
            self.rebuild()
            self.list.setCurrentRow(self.list.count() - 1)
        except DisplayError as exc:
            QMessageBox.warning(self, "Unable to save", str(exc))

    def delete_current(self) -> None:
        selected = self.selected()
        if self.configurator_busy or not self.storage_available or selected is None or selected.kind != ProfileType.CUSTOM:
            return
        i = self.profiles.index(selected)
        if 0 <= i < len(self.profiles):
            question = f"Delete {self.profiles[i].name}?"
            if (
                QMessageBox.question(self, "Delete profile?", question)
                == QMessageBox.StandardButton.Yes
            ):
                profiles = list(self.profiles)
                profiles.pop(i)
                if self.persist(profiles):
                    self.profiles = profiles
                    self.rebuild()

    def apply(self) -> None:
        profile = self.selected()
        if self.configurator_busy or not can_apply(profile, self.outputs):
            return
        try:
            change = self.service.prepare(profile)
        except DisplayError as exc:
            QMessageBox.warning(self, "Cannot capture current configuration", str(exc))
            return
        try:
            self.service.apply(change)
        except DisplayError as exc:
            self.restore(change, str(exc))
            self.refresh()
            return
        confirmation = Confirm(self)
        if confirmation.exec() == QDialog.DialogCode.Accepted:
            self.accept()
        else:
            self.restore(change)
            self.refresh()

    def restore(self, change: DisplayChange, reason: str = "") -> None:
        try:
            self.service.rollback(change)
        except DisplayError as exc:
            QMessageBox.critical(
                self,
                "Restore failed",
                f"{reason}\nCould not restore the previous display configuration: {exc}"
                "\nUse KDE Display Configuration to recover.",
            )
        else:
            if reason:
                QMessageBox.warning(
                    self,
                    "Profile failed",
                    f"{reason}\nPrevious configuration restored.",
                )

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
            QMessageBox.warning(self, 'Display Configurator', message or 'Could not open Display Configurator.')

    def reject(self) -> None:
        if not self.configurator_busy:
            super().reject()

    def closeEvent(self, event) -> None:
        if self.configurator_busy:
            event.ignore()
        else:
            super().closeEvent(event)
