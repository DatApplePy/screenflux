import json
import unittest
from copy import deepcopy
from dataclasses import asdict, replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from screenflux.backends.demo import DemoBackend
from screenflux.backends.kscreen_parser import merge_outputs, parse_json, parse_outputs
from screenflux.core.profile_manager import ProfileManager
from screenflux.repositories.profile_repository import ProfileRepository
from screenflux.services.display_service import DisplayService
from screenflux.services.profile_exchange import FORMAT, MAX_BYTES, VERSION, read_profile, write_profile
from screenflux.services.profile_service import capture, capture_snapshot


class TestProfileExchange(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.path = self.root / 'export.json'
        self.backend = DemoBackend()
        self.repo = ProfileRepository(self.root / 'profiles.json')
        self.manager = ProfileManager(DisplayService(self.backend), self.repo)
        self.profile = capture('General', self.backend.outputs())
        self.profile.icon = 'video-display'
        self.profile.description = 'Éjszakai beállítás'
        self.repo.save([self.profile])
        self.manager.load()
        self.manager.export_profile(self.profile.id, self.path)
        self.payload = json.loads(self.path.read_text())

    def write(self, payload):
        self.path.write_text(json.dumps(payload))

    def test_roundtrip_preserves_every_field_and_precision(self):
        self.assertEqual(self.payload['format'], FORMAT)
        self.assertEqual(self.payload['version'], VERSION)
        self.assertEqual(read_profile(self.path), self.profile)
        self.assertEqual(read_profile(self.path).settings[0].mode.refresh_rate, 165.0800018)
        self.assertIn('Éjszakai', self.path.read_text())
        self.assertNotIn('profiles', self.payload)

    def test_v1_exchange_import_drops_disabled_records_without_rewriting_source(self):
        legacy = self.profile.to_dict()
        legacy['settings'] = [asdict(s) for s in capture_snapshot(self.backend.outputs()).settings]
        self.write({'format': FORMAT, 'version': 1, 'profile': legacy})
        raw = self.path.read_bytes()
        self.assertEqual(read_profile(self.path), self.profile)
        self.assertEqual(self.path.read_bytes(), raw)
        self.assertEqual(len(read_profile(self.path).settings), 2)
        write_profile(self.path, read_profile(self.path), overwrite=True)
        record = json.loads(self.path.read_text())
        self.assertEqual(record['version'], 2)
        self.assertTrue(all('enabled' not in s for s in record['profile']['settings']))

    def test_legacy_exchange_rejects_required_mirror_to_disabled_output(self):
        legacy = self.profile.to_dict()
        legacy['settings'] = [asdict(s) for s in capture_snapshot(self.backend.outputs()).settings]
        legacy['settings'][0]['mirror_key'] = 'demo-tv'
        self.write({'format': FORMAT, 'version': 1, 'profile': legacy})
        with self.assertRaisesRegex(ValueError, 'mirror source'):
            read_profile(self.path)

    def test_migration_backup_is_protected_from_export(self):
        backup = self.repo.migration_backup
        backup.write_bytes(b'original')
        with self.assertRaises(ValueError):
            self.manager.export_profile(self.profile.id, backup, overwrite=True)
        self.assertEqual(backup.read_bytes(), b'original')

    def test_real_fixture_roundtrip(self):
        fixtures = Path(__file__).parent / 'fixtures'
        outputs = merge_outputs(parse_outputs((fixtures / 'three_monitors.txt').read_text()),
                                parse_json((fixtures / 'three_monitors.json').read_text()))
        profile = capture('Actual', outputs)
        write_profile(self.path, profile, overwrite=True)
        self.assertEqual(read_profile(self.path), profile)

    def test_import_preserves_uuid_and_metadata_without_hardware_queries(self):
        incoming = capture('TV', self.backend.outputs())
        incoming.settings[0].key = 'foreign-monitor'
        incoming.settings[0].properties = replace(incoming.settings[0].properties, icc_profile='/missing/monitor.icc')
        incoming.icon = 'video-television'
        incoming.description = 'Other hardware'
        write_profile(self.path, incoming, overwrite=True)
        with patch.object(self.backend, 'outputs') as outputs, patch.object(self.backend, 'apply') as apply:
            imported = self.manager.import_profile(self.manager.read_import(self.path), 'Television')
            outputs.assert_not_called()
            apply.assert_not_called()
        self.assertEqual(imported, replace(incoming, name='Television'))
        self.assertEqual(self.repo.load(), [self.profile, imported])
        self.assertIsNot(imported.settings, incoming.settings)

    def test_name_and_uuid_collisions_are_non_destructive(self):
        raw = self.repo.path.read_bytes()
        for name, copy in [('general', True), ('CURRENT', True), ('Other', False)]:
            with self.subTest(name=name, copy=copy), self.assertRaises(ValueError):
                self.manager.import_profile(read_profile(self.path), name, as_copy=copy)
        self.assertEqual(self.repo.path.read_bytes(), raw)
        self.assertEqual(self.manager.profiles, [self.profile])
        imported = self.manager.import_profile(read_profile(self.path), 'Copy', as_copy=True)
        self.assertNotEqual(imported.id, self.profile.id)
        self.assertEqual(imported.settings, self.profile.settings)
        self.assertEqual(imported.icon, self.profile.icon)
        self.assertEqual(imported.description, self.profile.description)
        self.assertEqual(self.repo.load(), [self.profile, imported])

    def test_rejects_bad_envelopes(self):
        for payload in ({}, [], dict(self.payload, version=True), dict(self.payload, version=99),
                        dict(self.payload, format='other'), {'schema_version': 2, 'profiles': []},
                        dict(self.payload, extra='unknown')):
            with self.subTest(payload=payload):
                self.write(payload)
                with self.assertRaises(ValueError):
                    read_profile(self.path)

    def test_malformed_nested_fields_rejected_without_repository_write(self):
        changes = [
            ('name', 'Current'), ('id', 'bad'), ('icon', 4), ('description', {}),
            ('settings', []), ('settings', [{}]),
        ]
        for key, value in changes:
            payload = deepcopy(self.payload)
            payload['profile'][key] = value
            self.write(payload)
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                self.manager.read_import(self.path)
        for key, value in [('enabled', 1), ('priority', True), ('scale', 0), ('scale', 1e-300),
                           ('position', [0]), ('rotation', 17), ('mode', None), ('name', 'DP.1'),
                           ('mode', {'id': '1', 'width': True, 'height': 1080,
                                     'refresh_rate': 60, 'preferred': False}),
                           ('mirror_key', 'missing'), ('capabilities', {})]:
            payload = deepcopy(self.payload)
            payload['profile']['settings'][0][key] = value
            self.write(payload)
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                self.manager.read_import(self.path)
        for key, value in [('brightness', 2), ('hdr', 'false'), ('vrr_policy', []),
                           ('max_bpc', 3), ('min_brightness_override', -.5)]:
            payload = deepcopy(self.payload)
            payload['profile']['settings'][0]['properties'][key] = value
            self.write(payload)
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                self.manager.read_import(self.path)
        self.assertEqual(self.repo.load(), [self.profile])

    def test_invalid_topologies_rejected(self):
        for mutate in (
            lambda s: s.append(deepcopy(s[0])),
            lambda s: [v.update(enabled=False) for v in s],
            lambda s: s[0].update(mirror_key=s[0]['key']),
            lambda s: s[0].update(mirror_key='demo-tv'),
            lambda s: (s[0].update(mirror_key=s[1]['key']), s[1].update(mirror_key=s[0]['key'])),
        ):
            payload = deepcopy(self.payload)
            mutate(payload['profile']['settings'])
            self.write(payload)
            with self.assertRaises(ValueError):
                read_profile(self.path)

    def test_invalid_json_and_size_limits(self):
        for raw in (b'{', b'\xff', b'{"a":1,"a":2}', b'{"x": NaN}',
                    b'[' * 5000 + b']' * 5000, b' ' * (MAX_BYTES + 1)):
            self.path.write_bytes(raw)
            with self.subTest(raw=raw[:12]), self.assertRaises(ValueError):
                read_profile(self.path)

    def test_failed_import_save_leaves_state_unchanged(self):
        raw = self.repo.path.read_bytes()
        with patch.object(self.repo, 'save', side_effect=OSError('disk error')):
            with self.assertRaises(OSError):
                self.manager.import_profile(read_profile(self.path), 'Copy', as_copy=True)
        self.assertEqual(self.repo.path.read_bytes(), raw)
        self.assertEqual(self.manager.profiles, [self.profile])

    def test_export_never_overwrites_without_authorization_or_active_store(self):
        raw = self.path.read_bytes()
        with self.assertRaises(FileExistsError):
            self.manager.export_profile(self.profile.id, self.path)
        self.assertEqual(self.path.read_bytes(), raw)
        with self.assertRaises(ValueError):
            self.manager.export_profile(self.profile.id, self.repo.path, overwrite=True)
        alias = self.root / 'alias.json'
        alias.symlink_to(self.repo.path)
        with self.assertRaises(ValueError):
            self.manager.export_profile(self.profile.id, alias, overwrite=True)
        self.assertEqual(self.repo.load(), [self.profile])
        self.manager.rename_profile(self.profile.id, 'Renamed')
        self.manager.export_profile(self.profile.id, self.path, overwrite=True)
        self.assertEqual(read_profile(self.path).name, 'Renamed')

    def test_export_cannot_overwrite_user_settings(self):
        from screenflux.models.settings import Settings
        from screenflux.repositories.settings_repository import SettingsRepository
        settings = SettingsRepository(self.root / 'settings.json')
        settings.save(Settings())
        raw = settings.path.read_bytes()
        alias = self.root / 'settings-alias.json'
        alias.symlink_to(settings.path)
        for destination in (settings.path, alias):
            with self.subTest(destination=destination):
                with self.assertRaisesRegex(ValueError, 'user settings'):
                    self.manager.export_profile(self.profile.id, destination, overwrite=True)
        self.assertEqual(settings.path.read_bytes(), raw)

    def test_failed_export_cleans_temp_and_preserves_existing_file(self):
        raw = self.path.read_bytes()
        with patch('screenflux.storage.os.replace', side_effect=OSError('disk error')):
            with self.assertRaises(OSError):
                self.manager.export_profile(self.profile.id, self.path, overwrite=True)
        self.assertEqual(self.path.read_bytes(), raw)
        self.assertFalse(list(self.root.glob('.screenflux-*')))

    def test_current_and_invalid_profile_cannot_export_or_import(self):
        current = capture_snapshot(self.backend.outputs())
        for profile in (current, replace(self.profile, settings=[])):
            with self.assertRaises(ValueError):
                write_profile(self.path, profile, overwrite=True)
            with self.assertRaises(ValueError):
                self.manager.import_profile(profile, 'Other')
        with self.assertRaises(ValueError):
            self.manager.export_profile(None, self.path)
        self.assertEqual(read_profile(self.path), self.profile)
