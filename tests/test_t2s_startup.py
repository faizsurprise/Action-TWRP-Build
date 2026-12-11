import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import t2s_startup as startup
import t2s_repack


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
on property:vendor.tzdaemon=Ready
    start recovery_tzts_daemon
on property:vendor.tzts_daemon=Ready
    start recovery_keymaster
service recovery_tzdaemon /vendor/bin/tzdaemon
    user system
    group system readproc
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

    def test_conflict(self):
        self.files[startup.UE] += "/dev/tziwsock 0666 root root\n"
        with self.assertRaises(ValueError):
            startup.transform(self.files)

    def test_wrong_baseline(self):
        with self.assertRaises(ValueError):
            t2s_repack.repack(b"ANDROID!" + bytes(4096))


if __name__ == "__main__":
    unittest.main()
