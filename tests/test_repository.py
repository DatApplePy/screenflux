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

    def test_empty_legacy_file(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'profiles.json'
            path.write_text('{"primary":"old","profiles":[],"extended_layouts":{}}')
            repo = ProfileRepository(path)
            self.assertEqual(repo.load(), [])
            repo.save([capture('Desk', DemoBackend().outputs())])
            self.assertEqual(json.loads(path.read_text())['schema_version'], 1)

    def test_unknown_and_old_nonempty_schemas_protected(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'profiles.json'
            for data in ({'schema_version': 42, 'profiles': []}, {'profiles': [{'name': 'old'}]}):
                raw = json.dumps(data)
                path.write_text(raw)
                with self.assertRaises(ValueError):
                    ProfileRepository(path).save([])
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

    def test_renamed_config_reads_old_and_writes_new(self):
        profile = capture('Desk', DemoBackend().outputs())
        with tempfile.TemporaryDirectory() as d:
            old = Path(d) / 'screenswitch' / 'profiles.json'
            new = Path(d) / 'screenflux' / 'profiles.json'
            ProfileRepository(old).save([profile])
            old_bytes = old.read_bytes()
            repo = ProfileRepository(new, legacy_path=old)
            self.assertEqual(repo.load(), [profile])
            self.assertFalse(new.exists())
            repo.save([])
            self.assertEqual(repo.load(), [])
            self.assertEqual(old.read_bytes(), old_bytes)
            self.assertTrue(new.exists())

    def test_renamed_config_protects_corrupt_old_file(self):
        with tempfile.TemporaryDirectory() as d:
            old = Path(d) / 'old.json'
            new = Path(d) / 'new.json'
            old.write_text('{broken')
            repo = ProfileRepository(new, legacy_path=old)
            with self.assertRaises(ValueError):
                repo.save([])
            self.assertFalse(new.exists())
            self.assertEqual(old.read_text(), '{broken')

    def test_renamed_config_does_not_fall_back_over_corrupt_new_file(self):
        with tempfile.TemporaryDirectory() as d:
            old = Path(d) / 'old.json'
            new = Path(d) / 'new.json'
            ProfileRepository(old).save([])
            new.write_text('{broken')
            repo = ProfileRepository(new, legacy_path=old)
            with self.assertRaises(ValueError):
                repo.load()
