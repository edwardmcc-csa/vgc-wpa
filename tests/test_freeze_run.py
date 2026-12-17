import tempfile
import unittest
from pathlib import Path

from wpa.freeze_run import digest_tree, write_once


class FreezeTests(unittest.TestCase):
    def test_deterministic_and_sensitive(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with self.assertRaises(ValueError):
                digest_tree(root)
            file = root / "model"
            file.write_bytes(b"first")
            original = digest_tree(root)
            self.assertEqual(original, digest_tree(root))
            file.write_bytes(b"other")
            self.assertNotEqual(original, digest_tree(root))
            output = root / "manifest"
            write_once(output, {"schema": 1})
            with self.assertRaises(FileExistsError):
                write_once(output, {"schema": 2})
