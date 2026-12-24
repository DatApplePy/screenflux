import json
import tempfile
import unittest
from pathlib import Path

from screenswitch.backends.demo import DemoBackend
from screenswitch.repositories.profile_repository import ProfileRepository
from screenswitch.services.profile_service import capture, create_current_profile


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
