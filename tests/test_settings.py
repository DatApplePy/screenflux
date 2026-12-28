import json
import stat
import unittest
from dataclasses import FrozenInstanceError, replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from screenflux.models.settings import (
    ConfirmationSettings, LoggingSettings, QuickSwitcherSettings, Settings,
)
from screenflux.repositories.settings_repository import (
    MAX_SETTINGS_BYTES, SCHEMA_VERSION, SETTINGS, SettingsRepository,
)
from screenflux.repositories.profile_repository import CONFIG


class TestSettings(unittest.TestCase):
    def test_defaults(self):
        settings = Settings()
        self.assertEqual(settings.to_dict(), {
            'confirmation': {'enabled': True, 'timeout': 15},
            'quick_switcher': {
                'show_display_count': True,
                'show_keyboard_hints': True,
                'show_incompatible_profiles': False,
            },
            'logging': {'level': 'INFO'},
        })
        self.assertEqual(Settings.from_dict(settings.to_dict()), settings)

    def test_confirmation_validation(self):
        for timeout in (5, 15, 30):
            for enabled in (True, False):
                self.assertEqual(ConfirmationSettings(enabled, timeout).timeout, timeout)
        for timeout in (4, 31, 0, -1, True, 15.0, '15', None):
            with self.subTest(timeout=timeout), self.assertRaises(ValueError):
                ConfirmationSettings(timeout=timeout)
            with self.subTest(disabled_timeout=timeout), self.assertRaises(ValueError):
                ConfirmationSettings(enabled=False, timeout=timeout)
        for enabled in (0, 1, 'false', None):
            with self.subTest(enabled=enabled), self.assertRaises(ValueError):
                ConfirmationSettings(enabled=enabled)

    def test_toggle_preserves_timeout(self):
        original = ConfirmationSettings(timeout=22)
        disabled = replace(original, enabled=False)
        self.assertEqual(disabled.timeout, 22)
        self.assertEqual(replace(disabled, enabled=True), original)

    def test_quick_switcher_validation(self):
        for field in ('show_display_count', 'show_keyboard_hints', 'show_incompatible_profiles'):
            for value in (0, 1, 'true', [], None):
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    QuickSwitcherSettings(**{field: value})

    def test_logging_validation(self):
        for level in ('DEBUG', 'INFO', 'WARNING', 'ERROR'):
            self.assertEqual(LoggingSettings(level).level, level)
        for level in ('debug', 'CRITICAL', 'TRACE', '', None, 10, []):
            with self.subTest(level=level), self.assertRaises(ValueError):
                LoggingSettings(level)

    def test_immutable_typed_sections(self):
        settings = Settings()
        with self.assertRaises(FrozenInstanceError):
            settings.confirmation.enabled = False
        for section in ('confirmation', 'quick_switcher', 'logging'):
            with self.subTest(section=section), self.assertRaises(ValueError):
                Settings(**{section: {}})

    def test_invalid_shapes(self):
        for section, field in (('confirmation', 'timeout'),
                               ('quick_switcher', 'show_display_count'),
                               ('logging', 'level')):
            with self.subTest(section=section):
                data = Settings().to_dict()
                del data[section][field]
                with self.assertRaises(ValueError):
                    Settings.from_dict(data)
                data = Settings().to_dict()
                data[section]['unexpected'] = True
                with self.assertRaises(ValueError):
                    Settings.from_dict(data)
                data[section] = []
                with self.assertRaises(ValueError):
                    Settings.from_dict(data)
        for data in ({}, None, [], dict(Settings().to_dict(), rollback=False)):
            with self.subTest(data=data), self.assertRaises(ValueError):
                Settings.from_dict(data)


class TestSettingsRepository(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.path = self.root / 'screenflux' / 'settings.json'
        self.repo = SettingsRepository(self.path)

    def test_default_path_is_separate(self):
        self.assertEqual(SETTINGS, CONFIG.with_name('settings.json'))
        self.assertNotEqual(SETTINGS, CONFIG)
        self.assertNotEqual(SETTINGS, CONFIG.with_name('state.json'))

    def test_missing_file_does_not_create_directory(self):
        self.assertEqual(self.repo.load(), Settings())
        self.assertFalse(self.path.parent.exists())

    def test_roundtrip_preserves_other_files(self):
        self.path.parent.mkdir()
        other_paths = [self.path.with_name(name) for name in ('profiles.json', 'state.json')]
        for path in other_paths:
            path.write_bytes(b'unchanged')
        settings = Settings(ConfirmationSettings(False, 30),
                            QuickSwitcherSettings(False, False, True),
                            LoggingSettings('DEBUG'))
        self.repo.save(settings)
        self.assertEqual(SettingsRepository(self.path).load(), settings)
        self.assertEqual(json.loads(self.path.read_text()),
                         {'schema_version': SCHEMA_VERSION, **settings.to_dict()})
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)
        self.repo.save(Settings())
        self.assertEqual(self.repo.load(), Settings())
        self.assertEqual(set(self.path.parent.iterdir()), {self.path, *other_paths})
        for path in other_paths:
            self.assertEqual(path.read_bytes(), b'unchanged')

    def test_demo_is_in_memory_and_isolated(self):
        demo = SettingsRepository(None)
        new_settings = Settings(confirmation=ConfirmationSettings(False, 5))
        demo.save(new_settings)
        self.assertEqual(demo.load(), new_settings)
        self.assertEqual(SettingsRepository(None).load(), Settings())
        self.assertFalse(self.path.parent.exists())

    def test_invalid_existing_files_are_never_overwritten(self):
        self.path.parent.mkdir()
        valid = {'schema_version': SCHEMA_VERSION, **Settings().to_dict()}
        invalid_json = [
            b'{broken', b'\xff', b'[]', b'{}', b' ' * (MAX_SETTINGS_BYTES + 1),
            b'{"schema_version":1,"schema_version":1}',
            b'{"schema_version":NaN}',
        ]
        for data in (dict(valid, schema_version=2), dict(valid, schema_version=True),
                     dict(valid, schema_version=1.0), dict(valid, rollback=False),
                     dict(valid, confirmation={'enabled': False, 'timeout': 31}),
                     dict(valid, confirmation={'enabled': 'false', 'timeout': 15}),
                     dict(valid, logging={'level': 'TRACE'}),
                     dict(valid, quick_switcher={'show_display_count': True})):
            invalid_json.append(json.dumps(data).encode())
        for raw in invalid_json:
            with self.subTest(raw=raw[:150]):
                self.path.write_bytes(raw)
                with self.assertRaises(ValueError):
                    self.repo.load()
                with self.assertRaises(ValueError):
                    self.repo.save(Settings())
                self.assertEqual(self.path.read_bytes(), raw)

    def test_invalid_save_does_not_create_file(self):
        with self.assertRaises(ValueError):
            self.repo.save({})
        self.assertFalse(self.path.parent.exists())

    def test_atomic_save_failure_preserves_existing_file(self):
        self.repo.save(Settings())
        before = self.path.read_bytes()
        new_settings = Settings(confirmation=ConfirmationSettings(False, 30))
        with patch('screenflux.storage.os.replace', side_effect=OSError('disk error')):
            with self.assertRaises(OSError):
                self.repo.save(new_settings)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])
