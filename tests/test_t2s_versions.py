from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import t2s_versions as versions


def fixture(layout):
    data = bytearray(4096)
    data[:8] = b"ANDROID!"
    struct.pack_into("<I", data, 40, layout)
    if layout == 3:
        struct.pack_into("<4I", data, 8, 4096, 1024, 0x200001a5, 1580)
    else:
        struct.pack_into("<I4xI", data, 8, 4096, 31308267)
        struct.pack_into("<3I", data, 36, 4096, layout, 0x16000164)
        struct.pack_into("<IQII", data, 1632, 1024, 8192 + 0x1ddc000, 1660, 512)
    return data


class VersionTest(unittest.TestCase):
    def test_distinct_offsets(self):
        self.assertEqual(versions.header(fixture(3), 65536, 3), (160000, None))
        declared, length = versions.header(fixture(2), versions.LIMIT, 2)
        self.assertEqual((declared, length), (110000, 31308267))
        self.assertEqual(versions.version(length), 11955)

    def test_invalid_headers(self):
        for data, size in [(fixture(3), 65536), (fixture(2), 16384), (b"", 65536),
                           (fixture(2), versions.LIMIT + 1)]:
            with self.assertRaises(ValueError):
                versions.header(data, size, 2)
        damaged = fixture(2)
        damaged[1636] ^= 1
        with self.assertRaises(ValueError):
            versions.header(damaged, versions.LIMIT, 2)

    def test_log_evidence(self):
        line = b"key_os_version(160000) > _os_version(11955)"
        rejection = versions.failure(line + b"\0" + line)
        self.assertEqual(rejection, (160000, 11955))
        recovery = versions.header(fixture(2), versions.LIMIT, 2)
        self.assertIn("supports a layout mismatch", versions.report(recovery, 160000, rejection))
        self.assertIn("do not uniquely", versions.report(recovery, 150000, rejection))
        self.assertIn("Do not flash", versions.report(recovery, 160000))
        self.assertIn("Inconclusive", versions.report(recovery, 110000))
        for log in (b"", line + line.replace(b"11955", b"22000")):
            with self.assertRaises(ValueError):
                versions.failure(log)
