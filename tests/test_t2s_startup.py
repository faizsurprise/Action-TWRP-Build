import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import t2s_startup as startup
import t2s_repack
import t2s_policy


class StartupTest(unittest.TestCase):
    def setUp(self):
        self.files = {
            startup.UE: "/dev/tzdev                0660   root       system\n",
            startup.WD: """on init
    restorecon /system/bin/watchdogd
    start watchdogd
# Set watchdog timer to 30 seconds and fed it every 10 seconds to get a 20 second margin
service watchdogd /system/bin/watchdogd 10 20
    class core
    oneshot
    seclabel u:r:watchdogd:s0
""",
            startup.TZ: """on property:twrp.exynos2100.crypto.start=1
    mount ext4 /dev/block/by-name/efs /mnt/vendor/efs ro nosuid nodev noexec noload
    start recovery_tzdaemon
on property:twrp.exynos2100.crypto.start=1 && property:vendor.tzdaemon=Ready
    start recovery_tzts_daemon
on property:vendor.tzts_daemon=Ready
    start recovery_keymaster
service recovery_tzdaemon /vendor/bin/tzdaemon
    setenv LD_LIBRARY_PATH /system/lib64:/vendor/lib64:/vendor/lib64/hw:/odm/lib64:/odm/lib64/hw
    user system
    group system readproc
service recovery_tzts_daemon /vendor/bin/tzts_daemon
    setenv LD_LIBRARY_PATH /system/lib64:/vendor/lib64:/vendor/lib64/hw:/odm/lib64:/odm/lib64/hw
service recovery_keymaster /vendor/bin/hw/android.hardware.keymaster@4.0-service
    setenv LD_LIBRARY_PATH /system/lib64:/vendor/lib64:/vendor/lib64/hw:/odm/lib64:/odm/lib64/hw
service recovery_gatekeeper /vendor/bin/hw/android.hardware.gatekeeper@1.0-service
    setenv LD_LIBRARY_PATH /system/lib64:/vendor/lib64:/vendor/lib64/hw:/odm/lib64:/odm/lib64/hw
"""}

    def test_guards(self):
        result = startup.transform(self.files)
        with self.assertRaises(ValueError):
            startup.transform(result)
        for name, needle in [(startup.UE, "tziwsock"), (startup.UE, "0660"),
                             (startup.TZ, "chmod 0660 /dev/tziwshmem"),
                             (startup.WD, "restorecon /system/bin/linker64"),
                             (startup.WD, "u:r:watchdogd:s0"), (startup.TZ, "efs ro")]:
            with self.subTest(needle=needle), self.assertRaises(ValueError):
                startup.validate({**result, name: result[name].replace(needle, "changed")})

    def test_keymaster_vendor_libraries_only(self):
        result = startup.transform(self.files)
        rc = result[startup.TZ]
        self.assertEqual(rc.count(startup.SYSTEM_PATH), 4)
        self.assertEqual(rc.count(startup.KEYMASTER_PATH), 1)
        self.assertIn(startup.KEYMASTER + "\n    setenv LD_LIBRARY_PATH /vendor/lib64:/system/lib64:", rc)
        for broken in (rc.replace(startup.KEYMASTER_PATH, startup.SYSTEM_PATH),
                       rc.replace(startup.SYSTEM_PATH, startup.KEYMASTER_PATH),
                       rc.replace(startup.KEYMASTER_PATH, startup.KEYMASTER_PATH +
                                  "\n    setenv LD_LIBRARY_PATH " + startup.SYSTEM_PATH)):
            with self.assertRaises(ValueError):
                startup.validate({**result, startup.TZ: broken})

    def test_process_authenticator(self):
        result = startup.transform(self.files)
        rc = result[startup.TZ]
        self.assertIn("service proca /vendor/bin/vendor.samsung.hardware.security.proca@2.0-service", rc)
        self.assertLess(rc.index("start proca"), rc.index("start recovery_tzts_daemon"))
        self.assertIn("mkdir /data/vendor/tee 0700 system system", rc)
        for bad in (rc.replace("    start proca\n", ""),
                    rc.replace("service proca ", "service renamed "),
                    rc.replace("0700 system system", "0777 root root"),
                    rc.replace("vendor.tzdaemon=Ready", "vendor.tzdaemon=Stopped")):
            with self.assertRaises(ValueError):
                startup.validate({**result, startup.TZ: bad})

    def test_proca_device_is_read_only(self):
        result = startup.transform(self.files)
        for bad in (result[startup.UE].replace("0440", "0660"),
                    result[startup.UE] + "/dev/proca_config 0440 system system\n"):
            with self.assertRaises(ValueError):
                startup.validate({**result, startup.UE: bad})

    def test_conflict(self):
        self.files[startup.UE] += "/dev/tziwsock 0666 root root\n"
        with self.assertRaises(ValueError):
            startup.transform(self.files)

    def test_only_stock_directory_search_is_allowed(self):
        before = b"old policy\n"
        good = before + t2s_policy.RULE + b"\n"
        t2s_policy.check_delta(before, good)
        for bad in (before, good + b"permissive kernel;\n", good.replace(b"search", b"search read"),
                    good + t2s_policy.RULE + b"\n", good.replace(b"old policy", b"")):
            with self.assertRaises(ValueError):
                t2s_policy.check_delta(before, bad)
        with self.assertRaises(ValueError):
            t2s_policy.restore(b"unknown policy")

    def test_wrong_baseline(self):
        with self.assertRaises(ValueError):
            t2s_repack.repack(b"ANDROID!" + bytes(4096))


if __name__ == "__main__":
    unittest.main()
