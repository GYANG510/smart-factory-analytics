"""离线模拟下载、缓存复用、校验失败和指定成员解压。"""

import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from data.raw import download_data as loader


class TestDownload(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.csv = b"date,Usage_kWh\r\n"
        zip_buf = io.BytesIO()
        with ZipFile(zip_buf, "w") as zf:
            zf.writestr(loader.CSV_NAME, self.csv)
            zf.writestr("other.txt", "unrelated")
        self.payload = zip_buf.getvalue()
        hashes = patch.multiple(loader, ZIP_SHA256=loader.digest(self.payload), CSV_SHA256=loader.digest(self.csv))
        hashes.start()
        self.addCleanup(hashes.stop)

    def test_valid_download_and_cache(self):
        with patch.object(loader, "urlopen", return_value=io.BytesIO(self.payload)) as fetch:
            path = loader.download(self.root)
            self.assertEqual(path.read_bytes(), self.csv)
            self.assertFalse((self.root / "other.txt").exists())
            stamp = path.stat().st_mtime_ns
            loader.download(self.root)
            self.assertEqual(stamp, path.stat().st_mtime_ns)
            fetch.assert_called_once()

    def test_valid_zip_only_extracts_offline(self):
        (self.root / "steel_industry.zip").write_bytes(self.payload)
        with patch.object(loader, "urlopen") as fetch:
            self.assertEqual(loader.download(self.root).read_bytes(), self.csv)
            fetch.assert_not_called()

    def test_wrong_hash_does_not_publish_partial_files(self):
        with patch.object(loader, "urlopen", return_value=io.BytesIO(b"wrong")):
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                loader.download(self.root)
        self.assertFalse(list(self.root.iterdir()))

    def test_do_not_overwrite_modified_csv(self):
        local = self.root / loader.CSV_NAME
        local.write_bytes(b"local")
        with self.assertRaisesRegex(ValueError, "原始数据不符"):
            loader.download(self.root)
        self.assertEqual(local.read_bytes(), b"local")
