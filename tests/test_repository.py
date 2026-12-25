import json
import tempfile
import unittest
from pathlib import Path

from screenflux.backends.demo import DemoBackend
from screenflux.repositories.profile_repository import ProfileRepository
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
            self.assertEqual(json.loads(path.read_text())['schema_version'], 1)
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
