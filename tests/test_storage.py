import stat
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from screenflux.storage import parse_json_strict, write_atomic


class TestStorage(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.path = self.root / 'data.json'

    def test_exclusive_publication_never_overwrites(self):
        write_atomic(self.path, b'first', overwrite=False)
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)
        with self.assertRaises(FileExistsError):
            write_atomic(self.path, b'second', overwrite=False)
        self.assertEqual(self.path.read_bytes(), b'first')
        self.assertEqual(list(self.root.iterdir()), [self.path])
        write_atomic(self.path, b'second', overwrite=True)
        self.assertEqual(self.path.read_bytes(), b'second')
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)

    def test_fsync_failure_never_publishes_or_leaves_temp(self):
        self.path.write_bytes(b'old')
        with patch('screenflux.storage.os.fsync', side_effect=OSError('disk error')):
            with self.assertRaises(OSError):
                write_atomic(self.path, b'new', overwrite=True)
            with self.assertRaises(OSError):
                write_atomic(self.root / 'new.json', b'new', overwrite=False)
        self.assertEqual(self.path.read_bytes(), b'old')
        self.assertEqual(list(self.root.iterdir()), [self.path])

    def test_parent_creation_is_callers_responsibility(self):
        missing = self.root / 'missing'
        with self.assertRaises(FileNotFoundError):
            write_atomic(missing / 'data.json', b'data', overwrite=True)
        self.assertFalse(missing.exists())

    def test_strict_json_rejects_nonfinite_duplicate_and_non_utf8(self):
        for raw in (b'{"a":1,"a":2}', b'{"a":NaN}', b'{"a":Infinity}', b'\xff'):
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError):
                    parse_json_strict(raw)
        self.assertEqual(parse_json_strict(b'{"a":null,"b":false}'), {'a': None, 'b': False})
