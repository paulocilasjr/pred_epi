"""Bootstrap-only tests; these are not predictor inference smoke tests."""
import io
from pathlib import Path
import tempfile
import unittest
import zipfile

from prepare_sources import checked_members, digest, verify, ROOT


class SourcePreparationTests(unittest.TestCase):
    def archive(self, name):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            info = zipfile.ZipInfo("placeholder")
            # ZipInfo normalizes backslashes on Windows; preserve the malicious name.
            info.filename = name
            archive.writestr(info, b"test")
        archive = zipfile.ZipFile(buffer)
        archive.infolist()[0].filename = name
        return archive

    def test_regular_archive_member(self):
        with self.archive("source/module.py") as archive:
            self.assertEqual(len(checked_members(archive)), 1)

    def test_traversal_and_windows_paths_rejected(self):
        for name in ("../escape", "/absolute", "C:/absolute", "source\\escape"):
            with self.subTest(name=name), self.archive(name) as archive:
                with self.assertRaises(ValueError):
                    checked_members(archive)

    def test_symlink_rejected(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            info = zipfile.ZipInfo("source/link")
            info.external_attr = 0o120777 << 16
            archive.writestr(info, "../../escape")
        with zipfile.ZipFile(buffer) as archive:
            with self.assertRaises(ValueError):
                checked_members(archive)

    def test_digest_uses_file_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "data"
            path.write_bytes(b"abc")
            self.assertEqual(digest(path), "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")

    def test_acquired_sources_match_every_recorded_hash(self):
        for method in ("discotope3", "bepipred3", "epidope"):
            with self.subTest(method=method):
                manifest = ROOT / "vendor" / method / "acquisition.json"
                if not manifest.exists():
                    self.skipTest("Local acquisition required for hash verification")
                record = verify(method, ROOT / "vendor")
                self.assertFalse(record["inference_verified"])
                self.assertGreater(len(record["files"]), 20)


if __name__ == "__main__":
    unittest.main()
