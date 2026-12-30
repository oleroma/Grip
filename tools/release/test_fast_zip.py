"""Tests of fast_zip.py: python -m unittest test_fast_zip"""
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import fast_zip


class Write(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.files = {}
        for n in range(40):
            self.files["part %d.stl" % n] = ("part %d " % n).encode() * 1000 * n
            (self.folder / ("part %d.stl" % n)).write_bytes(self.files["part %d.stl" % n])
        self.entries = [(name, self.folder / name) for name in self.files]

    def test_the_zip_holds_the_files_in_order(self):
        path = self.folder / "a.zip"
        fast_zip.write(path, [("info.json", b"{}"), *self.entries], 9)
        with zipfile.ZipFile(path) as z:
            self.assertIsNone(z.testzip())
            self.assertEqual(z.namelist(), ["info.json", *self.files])
            self.assertEqual({name: z.read(name) for name in self.files}, self.files)

    def test_it_writes_what_zipfile_writes(self):
        fast_zip.write(self.folder / "a.zip", self.entries, 9)
        with zipfile.ZipFile(self.folder / "b.zip", "w", zipfile.ZIP_DEFLATED) as z:
            for name, data in self.files.items():
                info = zipfile.ZipInfo(name)
                info.compress_type, info.external_attr = zipfile.ZIP_DEFLATED, 0o644 << 16
                z.writestr(info, data, compresslevel=9)
        self.assertEqual((self.folder / "a.zip").read_bytes(), (self.folder / "b.zip").read_bytes())

    def test_a_shared_file_is_compressed_once(self):
        cache = {}
        with mock.patch.object(fast_zip, "deflate", wraps=fast_zip.deflate) as deflate:
            for name in ("a.zip", "b.zip"):
                fast_zip.write(self.folder / name, self.entries, 9, cache=cache)
        self.assertEqual(deflate.call_count, len(self.files))
        self.assertEqual((self.folder / "a.zip").read_bytes(), (self.folder / "b.zip").read_bytes())


if __name__ == "__main__":
    unittest.main()
