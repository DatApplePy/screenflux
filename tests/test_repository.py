import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import UUID

from screenflux.backends.demo import DemoBackend
from screenflux.repositories.profile_repository import ProfileRepository, SCHEMA_VERSION
from screenflux.services.profile_service import capture, create_current_profile


class TestRepository(unittest.TestCase):
    def test_schema_roundtrip(self):
        outputs = DemoBackend().outputs()
        profile = capture('Desk', outputs)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'profiles.json'
            repo = ProfileRepository(path)
            repo.save([profile, create_current_profile(outputs)])
            self.assertEqual(repo.load(), [profile])
            self.assertEqual(json.loads(path.read_text())['schema_version'], SCHEMA_VERSION)
            self.assertFalse(path.with_suffix('.tmp').exists())

    def test_missing_config_starts_empty(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'profiles.json'
            repo = ProfileRepository(path)
            self.assertEqual(repo.load(), [])
            self.assertFalse(path.exists())

    def test_unsupported_schemas_protected(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'profiles.json'
            for data in (
                {'schema_version': 42, 'profiles': []},
                {'schema_version': True, 'profiles': []},
                {'profiles': [{'name': 'old'}]},
                {'primary': 'old', 'profiles': [], 'extended_layouts': {}},
            ):
                with self.subTest(data=data):
                    raw = json.dumps(data)
                    path.write_text(raw)
                    repo = ProfileRepository(path)
                    with self.assertRaises(ValueError):
                        repo.load()
                    with self.assertRaises(ValueError):
                        repo.save([])
                    self.assertEqual(path.read_text(), raw)

    def test_demo_repository_does_not_persist(self):
        repo = ProfileRepository(None)
        repo.save([capture('Desk', DemoBackend().outputs())])
        self.assertEqual(repo.load(), [])

    def test_corrupt_json_not_modified(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'profiles.json'
            path.write_text('{broken')
            with self.assertRaises(ValueError):
                ProfileRepository(path).save([])
            self.assertEqual(path.read_text(), '{broken')

    def test_repository_only_uses_configured_path(self):
        profile = capture('Desk', DemoBackend().outputs())
        with tempfile.TemporaryDirectory() as d:
            old = Path(d) / 'screenswitch' / 'profiles.json'
            new = Path(d) / 'screenflux' / 'profiles.json'
            ProfileRepository(old).save([profile])
            old_bytes = old.read_bytes()
            repo = ProfileRepository(new)
            self.assertEqual(repo.load(), [])
            self.assertFalse(new.exists())
            repo.save([])
            self.assertEqual(repo.load(), [])
            self.assertEqual(old.read_bytes(), old_bytes)
            self.assertTrue(new.exists())

    def test_v1_upgraded_once_preserves_profiles_and_order(self):
        profiles = [capture(n, DemoBackend().outputs()) for n in ('Desk', 'TV')]
        records = [p.to_dict() for p in profiles]
        for record in records:
            for key in ('id', 'icon', 'description'):
                del record[key]
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'profiles.json'
            path.write_text(json.dumps({'schema_version': 1, 'profiles': records}))
            first = ProfileRepository(path).load()
            self.assertEqual([p.name for p in first], ['Desk', 'TV'])
            self.assertEqual([p.settings for p in first], [p.settings for p in profiles])
            self.assertEqual(len({p.id for p in first}), 2)
            self.assertTrue(all(UUID(p.id).version == 4 for p in first))
            self.assertEqual(json.loads(path.read_text())['schema_version'], SCHEMA_VERSION)
            raw = path.read_bytes()
            self.assertEqual(ProfileRepository(path).load(), first)
            self.assertEqual(path.read_bytes(), raw)

    def test_failed_upgrade_leaves_original_file_intact(self):
        record = capture('Desk', DemoBackend().outputs()).to_dict()
        del record['id']
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'profiles.json'
            raw = json.dumps({'schema_version': 1, 'profiles': [record]})
            path.write_text(raw)
            with patch('screenflux.storage.os.replace', side_effect=OSError('disk error')):
                with self.assertRaises(OSError):
                    ProfileRepository(path).load()
            self.assertEqual(path.read_text(), raw)
            self.assertFalse(path.with_suffix('.tmp').exists())

    def test_invalid_or_duplicate_identity_rejected_without_overwrite(self):
        p = capture('Desk', DemoBackend().outputs()).to_dict()
        other = dict(p, name='TV')
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'profiles.json'
            for records in ([dict(p, id=None)], [dict(p, id='invalid')], [p, other],
                            [p, dict(p, name='desk', id=capture('X', DemoBackend().outputs()).id)]):
                with self.subTest(records=records):
                    raw = json.dumps({'schema_version': SCHEMA_VERSION, 'profiles': records})
                    path.write_text(raw)
                    with self.assertRaises(ValueError):
                        ProfileRepository(path).load()
                    with self.assertRaises(ValueError):
                        ProfileRepository(path).save([])
                    self.assertEqual(path.read_text(), raw)

    def test_nested_corruption_protects_both_schema_versions(self):
        for version in (1, SCHEMA_VERSION):
            for field, value in [('brightness', '65%'), ('hdr', 'False'), ('max_bpc', True)]:
                with self.subTest(version=version, field=field):
                    record = capture('Desk', DemoBackend().outputs()).to_dict()
                    if version == 1:
                        for key in ('id', 'icon', 'description'):
                            del record[key]
                    record['settings'][0]['properties'][field] = value
                    with tempfile.TemporaryDirectory() as d:
                        path = Path(d) / 'profiles.json'
                        raw = json.dumps({'schema_version': version, 'profiles': [record]})
                        path.write_text(raw)
                        repo = ProfileRepository(path)
                        with self.assertRaises(ValueError):
                            repo.load()
                        with self.assertRaises(ValueError):
                            repo.save([])
                        self.assertEqual(path.read_text(), raw)

    def test_ambiguous_or_nonfinite_json_is_protected(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'profiles.json'
            for raw in ('{"schema_version":2,"profiles":[],"profiles":[]}',
                        '{"schema_version":2,"profiles":[NaN]}',
                        '[' * 5000 + ']' * 5000):
                with self.subTest(raw=raw[:60]):
                    path.write_text(raw)
                    with self.assertRaises(ValueError):
                        ProfileRepository(path).load()
                    with self.assertRaises(ValueError):
                        ProfileRepository(path).save([])
                    self.assertEqual(path.read_text(), raw)

    def test_atomic_save_does_not_touch_fixed_temp_path(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'profiles.json'
            temp = path.with_suffix('.tmp')
            temp.write_text('unrelated file')
            repo = ProfileRepository(path)
            profile = capture('Desk', DemoBackend().outputs())
            repo.save([profile])
            raw = path.read_bytes()
            with patch('screenflux.storage.os.replace', side_effect=OSError('disk error')):
                with self.assertRaises(OSError):
                    repo.save([])
            self.assertEqual(temp.read_text(), 'unrelated file')
            self.assertEqual(path.read_bytes(), raw)
            self.assertEqual(repo.load(), [profile])
            self.assertFalse(list(Path(d).glob('.screenflux-store-*')))

    def test_v1_optional_fields_default_without_losing_required_data(self):
        record = capture('Desk', DemoBackend().outputs()).to_dict()
        for key in ('id', 'icon', 'description'):
            del record[key]
        first = record['settings'][0]
        for key in ('custom_modes', 'follow_preferred_mode', 'mirror_key'):
            del first[key]
        del first['mode']['preferred']
        del first['properties']['brightness']
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'profiles.json'
            path.write_text(json.dumps({'schema_version': 1, 'profiles': [record]}))
            repo = ProfileRepository(path)
            [profile] = repo.load()
            self.assertEqual(profile.name, 'Desk')
            self.assertEqual(profile.settings[0].mode.width, first['mode']['width'])
            self.assertIsNone(profile.settings[0].properties.brightness)
            self.assertIsNone(profile.settings[0].custom_modes)
            self.assertEqual(profile.settings[0].mirror_key, '')
            self.assertEqual(repo.load(), [profile])
