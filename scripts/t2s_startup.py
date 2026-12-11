"""Apply the same JHZA6 startup edits to patched source and a verified local baseline."""
from pathlib import Path
import argparse

WD = "init.recovery.exynos2100.rc"
UE = "vendor/etc/ueventd.rc"
TZ = "system/etc/init/init.exynos2100.crypto.rc"
KEYMASTER = "service recovery_keymaster /vendor/bin/hw/android.hardware.keymaster@4.0-service"
SYSTEM_PATH = "/system/lib64:/vendor/lib64:/vendor/lib64/hw:/odm/lib64:/odm/lib64/hw"
KEYMASTER_PATH = "/vendor/lib64:/system/lib64:/vendor/lib64/hw:/odm/lib64:/odm/lib64/hw"
PROCA_RULE = "/dev/proca_config        0440   system     system\n"
PROCA_TRIGGER = "on property:twrp.exynos2100.crypto.start=1 && property:vendor.tzdaemon=Ready\n"
PROCA_SERVICE = f"""service proca /vendor/bin/vendor.samsung.hardware.security.proca@2.0-service
    class early_hal
    setenv LD_LIBRARY_PATH {SYSTEM_PATH}
    user system
    group system
    seclabel u:r:recovery:s0
    disabled
"""
NODES = ("/dev/tzdev", "/dev/tziwsock", "/dev/tziwshmem")
LIBS = ("libbase.so", "libc++.so", "libc.so", "libm.so", "libdl.so", "liblog.so", "ld-android.so")
LABELS = ("/system/bin/linker64", *("/system/lib64/" + lib for lib in LIBS),
          "/linkerconfig", "/linkerconfig/ld.config.txt", "/dev/watchdog", "/system/bin/watchdogd")


def paths(device):
    common = device.parent / "recovery/root"
    return {WD: common / WD, UE: common / UE, TZ: device / "recovery" / Path(TZ).name}


def once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"Unexpected startup input at {old!r}")
    return text.replace(old, new, 1)


def transform(files):
    # The system-UID TEE process needs the control, socket and shared memory
    # nodes. Keep access group-restricted even though stock uses mode 0666.
    rules = "".join(f"{node:<26}0660   root       system\n" for node in NODES)
    ue = once(files[UE], "/dev/tzdev                0660   root       system\n", rules)
    setup = "".join(f"    wait {node} 1\n    chown root system {node}\n    chmod 0660 {node}\n"
                    for node in NODES)
    start = "    start recovery_tzdaemon\n"
    tz = once(files[TZ], start, setup + start)
    # Match JHZA6 pa_daemon_teegris.rc. Request the stock process
    # authenticator at TZ readiness, before clients attempt secure sessions.
    # Leave authentication and the independent HAL readiness checks intact.
    ue = once(ue, rules, rules + PROCA_RULE)
    tz = once(tz, PROCA_TRIGGER, PROCA_TRIGGER + "    start proca\n")
    tz = once(tz, "service recovery_tzdaemon ", PROCA_SERVICE + "\nservice recovery_tzdaemon ")
    # The pinned recovery init creates /data on its ramdisk in 'init'.
    # Prepare the daemon's scratch parent at post-fs, before class_start
    # default in 'boot' starts TWRP and its userdata mount attempt.
    tz = ("on post-fs\n    mkdir /data/vendor 0771 root root\n"
          "    mkdir /data/vendor/tee 0700 system system\n\n" + tz)
    # Samsung libkeymaster4.so imports symbols absent from the TWRP
    # versions of the same-named libraries. Scope the override to this HAL.
    prefix = KEYMASTER + "\n    setenv LD_LIBRARY_PATH "
    tz = once(tz, prefix + SYSTEM_PATH + "\n", prefix + KEYMASTER_PATH + "\n")
    # Restore labels on the dynamic loader and its dependency closure as well
    # as watchdogd. Retry an early exit through normal init service restart.
    labels = "".join(f"    restorecon {path}\n" for path in LABELS)
    wd = once(files[WD], "    restorecon /system/bin/watchdogd\n    start watchdogd\n",
              "    wait /dev/watchdog 2\n" + labels + "    start watchdogd\n")
    wd = once(wd, "# Set watchdog timer to 30 seconds and fed it every 10 seconds to get a 20 second margin\n"
              "service watchdogd /system/bin/watchdogd 10 20\n    class core\n    oneshot\n",
              "# Match JHZA6 recovery's 10s interval and 30s margin. Explicit start only.\n"
              "service watchdogd /system/bin/watchdogd 10 30\n    class core\n    disabled\n")
    result = {WD: wd, TZ: tz, UE: ue}
    validate(result)
    return result


def validate(files):
    wd, tz, ue = (files[k] for k in (WD, TZ, UE))
    if wd.count("    start watchdogd\n") != 1 or tz.count("    start recovery_tzdaemon\n") != 1:
        raise ValueError("Missing or duplicate startup trigger")
    before_wd = wd.split("    start watchdogd\n")[0]
    for path in LABELS:
        if f"    restorecon {path}\n" not in before_wd:
            raise ValueError(f"Missing early label for {path}")
    if ("service watchdogd /system/bin/watchdogd 10 30\n    class core\n"
            "    disabled\n    seclabel u:r:watchdogd:s0" not in wd):
        raise ValueError("Unexpected watchdog service")
    services = [section.splitlines() for section in tz.split("\nservice ")[1:]]
    if not tz.startswith("on post-fs\n    mkdir /data/vendor 0771 root root\n"
                         "    mkdir /data/vendor/tee 0700 system system\n\n"):
        raise ValueError("Missing pre-mount TEE scratch parent")
    proca_rules = [line.split() for line in ue.splitlines() if line.split()[:1] == ["/dev/proca_config"]]
    if proca_rules != [PROCA_RULE.split()]:
        raise ValueError("Wrong PROCA config permissions")
    if (tz.count(PROCA_SERVICE + "\n") != 1 or tz.count("    start proca\n") != 1
            or PROCA_TRIGGER + "    start proca\n" not in tz
            or tz.index("    start proca\n") > tz.index("    start recovery_tzts_daemon\n")
            or tz.index("    start proca\n") > tz.index("    start recovery_keymaster\n")):
        raise ValueError("Unexpected Samsung Process Authenticator startup")
    expected = {"proca", "recovery_tzdaemon", "recovery_tzts_daemon", "recovery_keymaster", "recovery_gatekeeper"}
    if len(services) != len(expected) or {s[0].split()[0] for s in services} != expected:
        raise ValueError("Unexpected crypto service set")
    for section in services:
        name = section[0].split()[0]
        path = SYSTEM_PATH
        if name == "recovery_keymaster":
            if "service " + section[0] != KEYMASTER:
                raise ValueError("Unexpected Keymaster executable")
            path = KEYMASTER_PATH
        settings = [line.split() for line in section if line.split()[:2] == ["setenv", "LD_LIBRARY_PATH"]]
        if settings != [["setenv", "LD_LIBRARY_PATH", path]]:
            raise ValueError(f"Incorrect library precedence for {name}")
    before_tz = tz.split("    start recovery_tzdaemon\n")[0]
    for node in NODES:
        rules = [s.split() for s in ue.splitlines() if s.split()[:1] == [node]]
        if rules != [[node, "0660", "root", "system"]]:
            raise ValueError(f"Unexpected ueventd access for {node}")
        if f"    wait {node} 1\n    chown root system {node}\n    chmod 0660 {node}\n" not in before_tz:
            raise ValueError(f"Missing setup before tzdaemon for {node}")
    for line in ("mount ext4 /dev/block/by-name/efs /mnt/vendor/efs ro nosuid nodev noexec noload",
                 "property:vendor.tzdaemon=Ready", "property:vendor.tzts_daemon=Ready",
                 "user system\n    group system readproc"):
        if line not in tz:
            raise ValueError(f"Missing TEE prerequisite {line}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("t2s", type=Path)
    targets = paths(parser.parse_args().t2s)
    for name, content in transform({k: p.read_text() for k, p in targets.items()}).items():
        targets[name].write_text(content)
        print(f"Updated {name}")
