#!/usr/bin/env python3
"""Apply guarded t2s runtime crypto corrections after the pinned port patches.

This is a firmware-specific experimental port, not a credential bypass.
All existing key/authentication operations are retained.
"""
import argparse
from pathlib import Path


def replace_once(text: str, old: str, new: str, label: str) -> str:
    if text.count(old) != 1:
        raise ValueError(f"{label}: expected exactly one original source block")
    return text.replace(old, new, 1)


def transform(root: Path, device: Path) -> dict[Path, str]:
    recovery = root / "bootable/recovery"
    vold = root / "system/vold"
    rc = recovery / "etc/init/keystore2.rc"
    pm = recovery / "partitionmanager.cpp"
    mk = recovery / "Android.mk"
    km = vold / "Keymaster.cpp"
    crypto = device / "t2s/recovery/init.exynos2100.crypto.rc"
    watchdog = device / "recovery/root/init.recovery.exynos2100.rc"
    ueventd = device / "recovery/root/vendor/etc/ueventd.rc"
    edits = {p: p.read_text() for p in (rc, pm, mk, km, crypto, watchdog, ueventd)}

    # Keystore2 in the previous image started before vendor/odm were mounted.
    # Keep its database in RAM, but explicitly start it after the HALs register.
    edits[rc] = replace_once(edits[rc], "on late-init\n    start keystore2",
        "on property:twrp.exynos2100.crypto.keystore=1\n    start keystore2", str(rc))
    edits[rc] = replace_once(edits[rc], "    class early_hal\n    user root",
        "    class early_hal\n    disabled\n    user root", str(rc))

    # Keep the existing recovery system libraries first. Add the directories
    # omitted from the prior recovery init environment for vendor executables.
    for service in ("recovery_tzdaemon", "recovery_tzts_daemon",
                    "recovery_keymaster", "recovery_gatekeeper"):
        lines = edits[crypto].splitlines(keepends=True)
        matches = [i for i, line in enumerate(lines)
                   if line.startswith("service " + service + " ")]
        if len(matches) != 1:
            raise ValueError(f"Expected one init service {service}")
        i = matches[0]
        lines.insert(i + 1,
            "    setenv LD_LIBRARY_PATH /system/lib64:/vendor/lib64:/vendor/lib64/hw:/odm/lib64:/odm/lib64/hw\n")
        edits[crypto] = "".join(lines)

    edits[mk] = replace_once(edits[mk],
        "    LOCAL_CFLAGS += -DTW_USE_EXYNOS2100_CRYPTO_SERVICES\n",
        "    LOCAL_CFLAGS += -DTW_USE_EXYNOS2100_CRYPTO_SERVICES\n"
        "    LOCAL_SHARED_LIBRARIES += android.hardware.keymaster@4.0\n", str(mk))

    edits[pm] = replace_once(edits[pm], '#include <android-base/strings.h>\n',
        '#include <android-base/strings.h>\n'
        '#ifdef TW_USE_EXYNOS2100_CRYPTO_SERVICES\n'
        '#include <android/hardware/keymaster/4.0/IKeymasterDevice.h>\n'
        '#include <android/hardware/gatekeeper/1.0/IGatekeeper.h>\n'
        '#include <android/binder_manager.h>\n'
        '#include <chrono>\n'
        '#endif\n', str(pm))

    anchor = "void TWPartitionManager::Decrypt_Data() {\n"
    helper = r'''#ifdef TW_USE_EXYNOS2100_CRYPTO_SERVICES
// These are readiness probes, not authentication. tryGetService avoids
// requesting an indefinite wait for a missing HIDL registration.
static bool WaitForExynosCryptoHalRegistration() {
    using android::hardware::keymaster::V4_0::IKeymasterDevice;
    using android::hardware::gatekeeper::V1_0::IGatekeeper;
    const auto deadline = std::chrono::steady_clock::now() + std::chrono::seconds(30);
    do {
        if (IKeymasterDevice::tryGetService("default") != nullptr &&
            IGatekeeper::tryGetService("default") != nullptr) {
            LOGINFO("Exynos crypto: Keymaster and Gatekeeper registered\n");
            return true;
        }
        usleep(250000);
    } while (std::chrono::steady_clock::now() < deadline);
    LOGERR("Exynos crypto: timed out waiting for Keymaster/Gatekeeper registration\n");
    return false;
}

static bool WaitForExynosKeystoreRegistration() {
    const auto deadline = std::chrono::steady_clock::now() + std::chrono::seconds(20);
    do {
        AIBinder* service = AServiceManager_checkService(
            "android.system.keystore2.IKeystoreService/default");
        if (service) {
            AIBinder_decStrong(service);
            LOGINFO("Exynos crypto: Keystore2 registered\n");
            return true;
        }
        usleep(250000);
    } while (std::chrono::steady_clock::now() < deadline);
    LOGERR("Exynos crypto: timed out waiting for Keystore2 registration\n");
    return false;
}
#endif

'''
    edits[pm] = replace_once(edits[pm], anchor, helper + anchor, str(pm))

    old = r'''#ifdef TW_USE_EXYNOS2100_CRYPTO_SERVICES
			if (!Mount_By_Path("/vendor", true) || !Mount_By_Path("/odm", true) ||
			    !android::base::WaitForProperty("hwservicemanager.ready", "true", std::chrono::seconds(10)) ||
			    !android::base::SetProperty("twrp.exynos2100.crypto.start", "1") ||
			    !android::base::WaitForProperty("init.svc.recovery_keymaster", "running", std::chrono::seconds(15))) {
				LOGERR("Unable to start the Exynos 2100 Keymaster service in recovery\n");
				return;
			}
#endif'''
    new = r'''#ifdef TW_USE_EXYNOS2100_CRYPTO_SERVICES
			LOGINFO("Exynos crypto: preparing existing encrypted storage\n");
			if (!Mount_By_Path("/vendor", true) || !Mount_By_Path("/odm", true)) {
				LOGERR("Exynos crypto: vendor/odm mount failed\n");
				return;
			}
			if (!android::base::WaitForProperty("hwservicemanager.ready", "true", std::chrono::seconds(10)) ||
			    !android::base::SetProperty("twrp.exynos2100.crypto.start", "1")) {
				LOGERR("Exynos crypto: hardware service manager or start trigger failed\n");
				return;
			}
			if (!android::base::WaitForProperty("vendor.tzdaemon", "Ready", std::chrono::seconds(20))) {
				LOGERR("Exynos crypto: tzdaemon did not become ready\n");
				return;
			}
			if (!android::base::WaitForProperty("vendor.tzts_daemon", "Ready", std::chrono::seconds(20))) {
				LOGERR("Exynos crypto: tzts_daemon did not become ready\n");
				return;
			}
			if (!WaitForExynosCryptoHalRegistration()) return;
			if (!android::base::SetProperty("twrp.exynos2100.crypto.keystore", "1") ||
			    !WaitForExynosKeystoreRegistration()) return;
			LOGINFO("Exynos crypto: attempting existing metadata key unlock\n");
#endif'''
    edits[pm] = replace_once(edits[pm], old, new, str(pm))

    # A failed FBE metadata mount must not fall through to obsolete FDE code.
    edits[pm] = replace_once(edits[pm],
        'LOGINFO("Unable to decrypt metadata encryption\\n");\n\t\t\t}',
        'LOGINFO("Unable to decrypt metadata encryption\\n");\n'
        '#ifdef TW_USE_EXYNOS2100_CRYPTO_SERVICES\n'
        '\t\t\t\treturn;\n'
        '#endif\n\t\t\t}', str(pm))
    edits[pm] = replace_once(edits[pm],
        'LOGERR("Unable to decrypt FBE device\\n");\n\t\t\t\t\t}',
        'LOGERR("Unable to decrypt FBE device\\n");\n'
        '#ifdef TW_USE_EXYNOS2100_CRYPTO_SERVICES\n'
        '\t\t\t\t\t\treturn;\n'
        '#endif\n\t\t\t\t\t}', str(pm))
    edits[pm] = replace_once(edits[pm],
        'LOGINFO("Failed to mount data after metadata decrypt\\n");\n\t\t\t\t}',
        'LOGINFO("Failed to mount data after metadata decrypt\\n");\n'
        '#ifdef TW_USE_EXYNOS2100_CRYPTO_SERVICES\n'
        '\t\t\t\t\tDecrypt_Data->Is_Decrypted = false;\n'
        '\t\t\t\t\treturn;\n'
        '#endif\n\t\t\t\t}', str(pm))

    # Replace only the indefinite service-registration wait. Synchronous
    # hardware/Binder transactions may still block; do not claim a watchdog.
    edits[km] = replace_once(edits[km], '#include <android-base/logging.h>\n',
        '#include <android-base/logging.h>\n#include <chrono>\n#include <thread>\n', str(km))
    edits[km] = replace_once(edits[km],
        '    ::ndk::SpAIBinder binder(AServiceManager_waitForService(keystore2_service_name));\n',
        r'''    const auto deadline = std::chrono::steady_clock::now() + std::chrono::seconds(15);
    AIBinder* raw = nullptr;
    do {
        raw = AServiceManager_checkService(keystore2_service_name);
        if (raw) break;
        std::this_thread::sleep_for(std::chrono::milliseconds(250));
    } while (std::chrono::steady_clock::now() < deadline);
    if (!raw) {
        LOG(ERROR) << "Exynos crypto: Keystore2 registration timeout";
        return;
    }
    ::ndk::SpAIBinder binder(raw);
''', str(km))
    edits[km] = replace_once(edits[km],
        '    if (logKeystore2ExceptionIfPresent(rc, "getSecurityLevel"))\n'
        '        LOG(ERROR) << "Vold unable to get security level from keystore2.";',
        '    if (logKeystore2ExceptionIfPresent(rc, "getSecurityLevel")) {\n'
        '        LOG(ERROR) << "Vold unable to get security level from keystore2.";\n'
        '        securityLevel.reset();\n'
        '    }', str(km))
    # Build 25 runtime evidence: an enforced watchdog entrypoint denial and
    # repeated EACCES from the system-uid tzdaemon. Preserve the watchdog
    # service/domain and all authentication; do not switch SELinux permissive.
    edits[watchdog] = replace_once(edits[watchdog],
        "    start watchdogd\n", "    restorecon /system/bin/watchdogd\n    start watchdogd\n", str(watchdog))
    edits[ueventd] = replace_once(edits[ueventd],
        "# USB \n", "# Samsung TEE recovery daemon runs as system; keep access group-restricted.\n/dev/tzdev                0660   root       system\n\n# USB \n", str(ueventd))

    # Guard the independent manual PIN handler, not just startup Decrypt_Data.
    # Keep the existing Gatekeeper/Keymaster credential verification intact.
    edits[pm] = replace_once(edits[pm],
        "int TWPartitionManager::Decrypt_Device(string Password, int user_id) {\n#ifdef TW_INCLUDE_CRYPTO\n",
        "int TWPartitionManager::Decrypt_Device(string Password, int user_id) {\n#ifdef TW_INCLUDE_CRYPTO\n#ifdef TW_USE_EXYNOS2100_CRYPTO_SERVICES\n\t// A failed metadata/DE bootstrap leaves TW_IS_FBE unset. Never send an\n\t// FBE credential to the legacy FDE backend in that state.\n\tTWPartition* data = Find_Partition_By_Path(\"/data\");\n\tif (!data || (!data->Key_Directory.empty() &&\n\t    !DataManager::GetIntValue(TW_IS_FBE))) {\n\t\tLOGERR(\"Exynos crypto: FBE initialization incomplete; credential verification unavailable\\n\");\n\t\treturn -1;\n\t}\n#endif\n", str(pm))
    edits[pm] = replace_once(edits[pm],
        "\tSet_Crypto_State();\n\tSet_Crypto_Type(\"block\");\n\n\tif (DataManager::GetIntValue(TW_IS_FBE)) {",
        "\tSet_Crypto_State();\n\tSet_Crypto_Type(DataManager::GetIntValue(TW_IS_FBE) ? \"file\" : \"block\");\n\n\tif (DataManager::GetIntValue(TW_IS_FBE)) {", str(pm))
    edits[pm] = replace_once(edits[pm],
        "\t\t\tLOGINFO(\"FBE setup failed. Trying FDE...\\n\");",
        "#ifdef TW_USE_EXYNOS2100_CRYPTO_SERVICES\n\t\t\tif (!Decrypt_Data->Key_Directory.empty()) {\n\t\t\t\tLOGERR(\"Exynos crypto: FBE initialization incomplete; refusing legacy FDE fallback\\n\");\n\t\t\t\treturn;\n\t\t\t}\n#endif\n\t\t\tLOGINFO(\"FBE setup failed. Trying FDE...\\n\");", str(pm))

    return edits


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("android_source", type=Path)
    parser.add_argument("device_path", type=Path)
    args = parser.parse_args()
    edits = transform(args.android_source, args.device_path)
    # Validate every anchor before mutating any of the files.
    for path, contents in edits.items():
        path.write_text(contents)
        print(f"Applied t2s crypto runtime correction: {path}")


if __name__ == "__main__":
    main()
