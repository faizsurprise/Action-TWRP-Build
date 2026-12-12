import zlib
import gzip
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import t2s_v3 as v3


class LayoutTest(unittest.TestCase):
    def setUp(self):
        self.boot = bytearray(12288)
        self.boot[:8] = b"ANDROID!"
        struct.pack_into("<4I", self.boot, 8, 4096, 128, 0x200001a5, 1580)
        struct.pack_into("<I", self.boot, 40, 3)
        self.boot[4096:8192] = b"k" * 4096
        self.entries = {"init": (0o120750, b"/system/bin/init"),
                        "system/bin/recovery": (0o100755, b"test")}
        self.rd = v3.archive(self.entries, {name: (0, 0) for name in self.entries})
        self.pin = patch.object(v3, "KERNEL", v3.sha(self.boot[4096:8192]))
        self.pin.start()
        self.addCleanup(self.pin.stop)

    def test_v3_round_trip_and_ownership(self):
        image = v3.assemble(self.boot, self.rd)
        self.assertEqual(struct.unpack_from("<II", image, 12), (len(self.rd), 0x200001a5))
        self.assertEqual(v3.owners(gzip.decompress(self.rd))["init"], [0, 0])
        v3.verify(image, self.boot, self.entries)

    def test_reject_wrong_kernel_and_v2(self):
        self.boot[5000] ^= 1
        with self.assertRaises(ValueError):
            v3.assemble(self.boot, self.rd)
        self.boot[5000] ^= 1
        self.boot[40] = 2
        with self.assertRaises(ValueError):
            v3.assemble(self.boot, self.rd)

    def test_detect_header_payload_padding_and_trailer_changes(self):
        image = v3.assemble(self.boot, self.rd)
        for pos in (12, 16, 4096, 8192+len(self.rd)-1, -17, -1):
            bad = bytearray(image)
            bad[pos] ^= 1
            with self.subTest(pos=pos), self.assertRaises((ValueError, zlib.error)):
                v3.verify(bad, self.boot, self.entries)

    def test_wrong_vendor_and_missing_module(self):
        with self.assertRaises(ValueError):
            v3.vendor_parts(self.boot)
        with self.assertRaises(ValueError):
            v3.check_modules({"lib/modules/modules.load": (0o100644, b"ufs.ko\n")})

    def test_vendor_overlay(self):
        rec = {"etc": (0o120644, b"/system/etc"), "system/etc": (0o40755, b""),
               "system/etc/recovery.fstab": (0o100644, b"recovery"),
               "lib/modules/stock.ko": (0o100644, b"old"),
               "ramdisk-files.txt": (0o100644, b""), "ramdisk-files.sha256sum": (0o100644, b"")}
        vendor = {"etc": (0o40755, b""), "etc/recovery.fstab": (0o100644, b"android")}
        with patch.object(v3, "check_modules", return_value=b"vendor.ko\n"):
            out = v3.overlay(rec, vendor)
        self.assertNotIn("lib/modules/stock.ko", out)
        self.assertEqual(out["etc"], vendor["etc"])
        self.assertEqual(out["etc/recovery.fstab"], rec["system/etc/recovery.fstab"])
        self.assertEqual(out["lib/modules/modules.load.recovery"][1], b"vendor.ko\n")
