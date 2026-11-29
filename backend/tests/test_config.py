""".env loading (no database needed)."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import config  # noqa: E402


class DotenvTests(unittest.TestCase):
    def test_file_with_byte_order_mark_is_read(self):
        """Windows PowerShell and Notepad write a UTF-8 BOM; the first setting must not be lost."""
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / ".env").write_bytes(b"\xef\xbb\xbfHRAG_TEST_FIRST=one\r\n# note\r\nHRAG_TEST_SECOND=two\r\n")
            with mock.patch.object(config, "ROOT", Path(d)), mock.patch.dict(os.environ, {}, clear=False):
                config._load_dotenv()
                self.assertEqual(os.environ.get("HRAG_TEST_FIRST"), "one")
                self.assertEqual(os.environ.get("HRAG_TEST_SECOND"), "two")


if __name__ == "__main__":
    unittest.main()
