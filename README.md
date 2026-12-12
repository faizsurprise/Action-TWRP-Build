# Galaxy S21+ SM-G996B JHZA6 · R3 layout experiment

**Experimental image for one specific kernel and firmware combination. Boot and decryption require hardware validation.** Keep a verified independent backup. Do not install during an unresolved erase request. Do not format storage to test this image.

R3 packages the existing TWRP userspace with the exact v3 header and kernel from the [Floppy OneUI 1.1.2 KN build](https://github.com/FlopKernel-Series/flop_exynos2100-build_compendium/releases/tag/flop-v1.1.2). Its Android version field stays at byte 16. The real compressed ramdisk length goes at byte 12. The older v2 layout puts its length at byte 16, which matched the unexpected Keymaster reading in prior tests.

The [v3 layout](https://source.android.com/docs/core/architecture/partitions/vendor-boot-partitions) depends on the matching vendor_boot and DTBO already on the device. The original [standalone v2 design](https://source.android.com/docs/core/architecture/bootloader/recovery-images) carries separate recovery device trees. Samsung's loader has a v3 path after partition selection, but a standalone v3 recovery is experimental. This branch supplies no bootloader, boot, vendor_boot, DTBO or key changes. Recovery may fail to start or be unable to access storage. A header match alone cannot establish what Keymaster receives.

### Build and verify

1. Choose **t2s-jhza6-v3** in **Recovery Build**. The branch always uses the pinned repack artifact. The GitHub workflow checks the public release and its unpacked components by SHA-256. It leaves encrypted artifacts for the owner, with no release.
2. For an offline build use `python3 scripts/t2s_v3.py startup-v2.img public recovery.img`. Supply the verified v2 output of run 48895161778 and the two decompressed public images in the public directory. Run `python3 -m unittest discover -s tests -v`.
3. The builder keeps recovery userspace and policy, drops incompatible stock kernel modules, selects the matching vendor module order and mirrors recovery configuration into the existing vendor /etc directory. It validates the packed archive, header, kernel, size and trailer. Confirm the matching vendor and device tree on the test unit independently.
4. Hardware success requires a normal recovery startup, the expected Keymaster version, a successful encrypted /data mount and access to existing files after normal authentication. Never use an erase to test it.

## Prior v2 startup branch documentation

This branch is for the Samsung Galaxy S21+ Exynos on G996BXXSJHZA6. **The current recovery boots but fails metadata decryption on the tested setup. Do not flash it as a 0 MB fix.** An unsigned image can leave recovery unusable. Keep an independent verified recovery backup. Do not format data to test decryption.

### Run from GitHub

1. Open [Recovery Build](https://github.com/faizsurprise/Action-TWRP-Build/actions/workflows/Recovery%20Build.yml) as the repository owner. Select **Run workflow** and choose **t2s-jhza6-startup**.
2. Leave the options off for a fresh source build using the existing private JHZA6 reference. The optional `quick_repack` path requires the original artifact from run 46460098744, scheduled to expire Dec 14, 2026. It accepts only the pinned archive and image digests. It changes three startup files and checks every ramdisk entry. The default source path works independently of that old artifact.
3. Each successful branch run retains an encrypted download for 14 days. The two legacy publication switches have no effect here. Use the command in the run summary from the original Termux environment. It fetches the artifact, decrypts it with the local key and verifies SHA-256 before copying the IMG and checksum into Android Downloads.

The GitHub ZIP contains an encrypted CMS file. Never flash the ZIP or CMS file. The local private key lives at `~/.config/t2s/recovery-download.key`. Keep it private and backed up securely. Losing that key makes these downloads unusable. The public certificate alone cannot decrypt them. This branch workflow is scoped to its own ref. Review the dispatch guard before merging into another branch.

### Version check for 0 MB storage

Both build paths include a separate downloadable `t2s-storage-check` report. The default comparison uses the v3 header in the [Floppy OneUI 1.1.2 package](https://github.com/FlopKernel-Series/flop_exynos2100-build_compendium/releases/tag/flop-v1.1.2). A successful run means packaging succeeded. It cannot establish decryption support.

The [Android recovery layout](https://source.android.com/docs/core/architecture/bootloader/recovery-images) uses a v2 header on this non-A/B device. The v2 ramdisk length occupies the same position as the v3 OS version. The rejected version reported by Keymaster matches the ramdisk length interpreted as a version. This observation needs bootloader confirmation. Changing the size field would break the image.

To compare your own saved images and the corresponding kernel log offline, use the following command. Keep these files private.

```sh
python3 scripts/t2s_versions.py recovery.img --boot boot.img --log last_kmsg
```

### Scope of this test

The Exynos SRPMB driver needs to traverse the block device directory. Recovery denied this kernel lookup during secure storage reads. The full build now includes the stock JHZA6 recovery-only rule `allow kernel block_device:dir search;`. The quick repack uses libsepol offline on a hash-pinned recovery policy, then verifies that the decoded policy differs by exactly this one permission. This grants no block file reads or writes and changes no permissive domains. The checker needs libsepol-dev and the T2S_POLICY_TOOL executable built by the workflow.

JHZA6's `pa_daemon_teegris.rc` starts Samsung's Process Authenticator when the TEE daemon signals readiness. This branch now requests that original vendor service before starting the trusted-service loader. Its config device uses the firmware's 0440 system/system rule. Recovery also creates the missing TEE scratch parent in the ramdisk before TWRP starts. No EFS writes or credential changes are requested. Whether these changes resolve the observed secure-session rejection requires a device test.

The JHZA6 Keymaster service now searches `/vendor/lib64` before `/system/lib64`. The earlier search order selected recovery libraries missing nine symbols required by Samsung's `libkeymaster4.so`. A static ELF comparison found all nine in the vendor-first dependency set. Gatekeeper and both TEE services retain their previous search order. A successful build does not prove that secure sessions open or that credential-encrypted storage mounts. Verify Keymaster registration, then check for Gatekeeper session errors and an actual F2FS mount at `/data`.

The system UID needs the TEE control, socket and shared-memory devices. The change grants root and the system group access to exactly those three nodes and reapplies the permissions before the daemon starts. It keeps the read-only EFS mount and the original key and credential checks. Watchdog startup now waits briefly for the node, restores the executable, loader and dependency labels, and uses Samsung's 10-second interval and 30-second margin. Init can retry a failed start.

For a device test, record service states and kernel errors before attempting one normal unlock. Confirm watchdog uptime, both TEE readiness properties, Keymaster and Gatekeeper registration, Keystore2 registration, metadata unlock and readable credential-encrypted storage in that order. Stop if TWRP prompts for a format. Never post raw logs, credentials or key files to the public repository.

## Recovery-only source graph policy

The TWRP 12.1 upstream default manifest lists approximately 1,061 projects
and its minimal removal manifest excludes approximately 828. The resulting
checkout is intentionally **not a complete Android platform tree**. Soong
therefore encounters dependencies belonging to tools, tests and platform
components unrelated to the requested recovery image.

The **Recovery Build** workflow now uses this explicit two-stage policy:

1. **Fail-closed source audit.** The upstream `twrp-12.1` manifest revision
   is pinned to `6dc117d9cbd08430daa16db2013560e1c4017fa8`. After sync,
   `scripts/t2s-source-audit.py` checks the merged `repo manifest`, the
   three exact Samsung/TWRP/vold Git revisions, required original source
   projects, and the actual `libaudioutils` and `libspeexresampler`
   Soong declarations. Unexpected project changes stop the build.
2. **Recovery-target dependency validation.** The workflow sets
   `ALLOW_MISSING_DEPENDENCIES=true` **only inside the build step** to let
   Soong generate a graph despite undefined modules in unrelated Android
   projects. It then invokes `mka recoveryimage -j2`, **not** an all-platform
   build. Android 12.1 Soong emits failing Ninja actions for missing
   dependencies required by compiled modules; a missing dependency actually
   needed by recovery therefore fails the selected build and blocks output
   publication. Failures include an excerpt in the Actions job summary.

The t2s device patch explicitly sets
`BUILD_BROKEN_ELF_PREBUILT_PRODUCT_COPY_FILES := true` in its
`t2s/BoardConfig.mk`, because the hash-verified JHZA6 recovery image supplies
ARM64 kernel `.ko` ELF modules that are copied into
`recovery/root/lib/modules`. Android 12.1 normally prohibits ELF inputs
under `PRODUCT_COPY_FILES`; this supported BoardConfig exception bypasses
that general ELF-copy rule for this device build. It does **not** skip the
existing reference-image SHA-256 or final image/ramdisk content validation.
The workflow also preflights the flag and the staged ELF kernel-module magic.

### 64 MiB S21+ recovery image budget

Build 20 successfully compiled and assembled `recovery.img`, but the
`68,288,528`-byte image exceeded the device's fixed `67,108,864`-byte
recovery partition by `1,179,664` bytes. The partition limit must **not**
be increased to make an oversized image appear valid.

The t2s-specific `BoardConfig.mk` patch now omits nonessential utilities:
Bash, Nano, NTFS-3G userspace tools, Magiskboot repack tooling, and additional
UI languages. It retains encryption/FBE components, Exynos crypto support,
recovery logging, ADB, and dynamic partition support. These optional features
will therefore be unavailable in this size-constrained build.

The workflow also switches TeamWin's existing gzip-based ramdisk compression
to `minigzip -9` for stronger **lossless** compression. It does not change
the ramdisk format or any staged JHZA6 kernel modules. If the image remains
oversized, the Actions summary reports the sizes of the image, compressed
ramdisk, kernel, DTB, and recovery DTBO for further evidence-led reduction.

### Verified JHZA6 kernel-module provenance

Build 21 completed the entire `recoveryimage` target and produced a
`62,844,944`-byte image, within the `67,108,864`-byte partition limit.
Its independent ramdisk validator correctly rejected a byte mismatch in
`lib/modules/cdc_ncm.ko`. The pinned device tree contains an older
`t2s/recovery/root/lib/modules` collection (261 kernel modules and
metadata), while the verified JHZA6 image stages 270 modules under
`t2s/jhza6-root/lib/modules`. Both paths can feed ramdisk copy rules.

After verifying the private reference image SHA-256, the build runs
`scripts/t2s-sync-jhza6-ramdisk.py` to replace the legacy t2s module
directory with the original JHZA6 files and overwrite the matching
`vendor/firmware/y792_t2.bin`. Other recovery resources are untouched.
The script fails closed if it encounters unexpected module-source files,
missing module load entries, or an implausible module count. Regression tests
run during Actions preflight. Build 22 compiled the entire `recoveryimage` target again, producing
`63,148,048` bytes within the 64 MiB recovery partition. Validation then
detected that `system/etc/twrp.flags` came from the common legacy
`recovery/root/system/etc/twrp.flags`, not from the S21+ port's patched
`t2s/recovery/twrp.flags`. The build log also showed the legacy
`system/bin/postrecoveryboot.sh` being included despite the t2s-specific
copy filter. To fix these confirmed conflicts, the source mirroring step
now places the port's exact `twrp.flags` and `manifest.xml` bytes in
the common copy locations and removes only the legacy post-boot hook
from the temporary source checkout. These changes do **not** modify the
upstream pinned repository or bypass final ramdisk validation.

The final validator still compares every
kernel module and port file in the generated ramdisk byte-for-byte against
the SHA-256-verified reference inputs. No validation check is bypassed.

The final 64 MiB check and independent image-content validation remain
mandatory. A successful static build does not prove One UI 7 bootability or
FBEv2 decryption.

This is not a license to stub missing recovery libraries, disable image checks,
or assume the resulting image boots. Once produced, the recovery image must
still pass static partition/header checks and must be tested for boot,
decryption and One UI 7 / Android 15 compatibility **before flashing**.
Publishing is disabled by default (`publish=false`).

The VINTF host assembler is a special exception to the otherwise excluded
VTS project: Android 12.1's `system/libvintf` directly links
`libvts_vintf_test_common` when building `assemble_vintf`. After the
source audit and test cleanup, `scripts/t2s-restore-vintf-host.sh`
restores only the library's original `Android.bp`, `common.cpp`, and
`include/libvts_vintf_test_common/common.h` from
`platform/test/vts-testcase/hal` at `android-12.1.0_r4`. All three
are checked against their known Git blob hashes. This preserves the real
host-tool dependency without syncing the VTS test tree.

The recovery source preparation also removes only `android_robolectric_test`
module declarations using `scripts/t2s-prune-robolectric.py`. This is needed
because the Android 12.1 Robolectric test builder can panic when
`ALLOW_MISSING_DEPENDENCIES` permits its missing host runtime:
`robolectric-android-all-prebuilts`. It preserves other modules in the
same `Android.bp` files, verifies the previously failing
`SettingsLibRoboTests` was removed, and runs synthetic regression tests
before source checkout.

The legacy explicit exclusions for known host documentation/tests remain to
reduce unnecessary graph work. They are intentionally guarded against upstream
source changes; they should not need to expand every time a new unrelated
platform test dependency is discovered.

### Build 25: FBE startup corrections (experimental)

Build 24 passed static checks but was reported to remain at the TWRP
splash. The supplied IMG contains an early-starting Keystore2 init service
and a recovery library environment that omits vendor and ODM library
directories. No runtime recovery log is available, so the exact hang
location is not confirmed.

The new guarded `scripts/t2s-fbe-runtime.py` overlay runs after the
existing port patches. It keeps FBE and metadata decryption enabled,
mounts vendor/ODM before starting the existing Samsung TEE services,
checks the TEE readiness properties, probes actual Keymaster 4.0 and
Gatekeeper 1.0 HIDL registration, then starts Keystore2 and probes its
AIDL registration before attempting the existing metadata-key unlock.
It adds per-service vendor/ODM library paths without replacing system
libraries, replaces the indefinite Keystore2 service-registration wait
with polling, and stops the metadata failure path from falling through
to legacy FDE handling. The final validator checks these changes in the
packaged init files and recovery executable. The kernel, device trees,
module checks, existing-key path and 64 MiB limit are unchanged.

The deadlines bound registration polling, not arbitrary synchronous
Binder/HAL calls. The exact Samsung Weaver executable, vendor ELF/SELinux
compatibility and Android 15 synthetic-password support remain unverified.
The port does not add a guessed Weaver executable, change credentials,
format userdata, or replace existing encryption keys. Successful
compilation is not evidence that credential decryption works; test boot,
metadata unlock and normal PIN/password unlock separately. Keep a known
working recovery and boot backup.

### Build 26: runtime follow-up (experimental)

Build 25 booted into the recovery GUI and exposed the decryption prompt.
Runtime logs showed repeated `tzdaemon` EACCES on `/dev/tzdev` while
running as uid/gid system; an enforced SELinux entrypoint denial for
`watchdogd`; and a manual PIN attempt reaching legacy
`cryptfs_check_passwd` despite `ro.crypto.type=file`, resulting in
SIGABRT. The logs stop before the reported full reboot, so the watchdog
is a candidate rather than a proven reset cause.

The guarded overlay now adds a recovery-only ueventd rule for the exact
TEE node (0660 root:system), requests restorecon before starting the
original watchdog service in its existing domain, guards the manual
credential entry point against incomplete FBE initialization, preserves
the file crypto type for FBE, and prevents metadata-encrypted devices
from falling back to legacy FDE. The original metadata and user key
verification code remains unchanged. Image validation checks both init
corrections and the compiled guard diagnostics.

The TEE node rule targets a likely DAC mismatch in the recovery
environment; the actual stock node mode and runtime outcome have not
been verified. The existing metadata unlock path must still succeed,
and raw block-device probes earlier in TWRP startup may still fail
until metadata is unlocked. Android 15 synthetic-password support,
other vendor service prerequisites, and the watchdog restart cause
remain unverified. The missing crash_dump helper is not addressed in
this change; use logcat, dmesg and pstore for diagnosis. Never format
userdata or metadata, replace encryption keys, bypass credential
verification, or disable watchdog/SELinux as part of this test.

### Validated recovery artifacts

Build 23 (run `46097526475`) **successfully compiled and passed every
static validation check** at 63,148,048 bytes, including exact JHZA6
kernel/DTB/DTBO and ramdisk component comparisons. However, that run had
`publish=false` and no `upload-artifact` step; its temporary IMG was
not retained as a downloadable Actions artifact.

The workflow now supports an explicit `save_artifact=true` dispatch input
(default: `false`). When enabled, a successful build archives
`recovery.img` and `recovery.img.sha256` together in the Actions run for
14 days, without creating a GitHub release. The user can download the ZIP
under **Actions → selected run → Artifacts**. As this repository is public
and the IMG incorporates proprietary JHZA6 components, **assume that
enabling the artifact may make the IMG accessible to others**. The user
should choose whether to enable it.

```sh
gh workflow run "Recovery Build.yml" \
  -R faizsurprise/Action-TWRP-Build --ref main \
  -f publish=false -f save_artifact=true
```

A successful build and byte-for-byte static validation do **not** prove the
IMG can boot, pass the device's verified-boot chain, or decrypt One UI 7
FBEv2 data. Do not flash without a device-specific test/restore plan.

### Commands from Termux

```sh
gh workflow run "Recovery Build.yml" \
  -R faizsurprise/Action-TWRP-Build --ref main -f publish=false
gh run watch -R faizsurprise/Action-TWRP-Build
```

---

## Upstream builder documentation

The generic parameters and SSH instructions below apply to the legacy builder workflows.

## OrangeFox is [here](https://github.com/ZH-XiJun/Action-OFRP-Builder)

---

## Changes ahead of [azwhikaru/Action-TWRP-Builder](https://github.com/azwhikaru/Action-TWRP-Builder)

- Added `Recovery Build (Ubuntu 18.04)` in order to make recovery for old version of Android (Kitkat, Lollipop etc.)
- Optimized the body of releases.
- ...

## Thanks to
- All contributors

---

## Release Notes
```
= 2024
- Added `Recovery Build (Ubuntu 18.04)` and keep maintaining the workflow.
- Trying to build CWM Recovery, but it seems that my device tree is broken and none of my try was successful. (If u can solve this, pls submit a PR!)

= 2022/10/28
- OFRP manifest is changed, so not fully support OFRP now (if you can slove this, please submit a pull request!)

= 2022/07/08
- TWRP and TWRP-based 5.X ~ 12.X are ***ALL COMPILED SUCCESSFULLY***

= 2022/07/06
- Add support for 5.1 branch

= 2022/07/05
- Updated to work with trees back to 6.0
- Add conditionals to include common trees for syncing
- Update README for SSH keys

= 2022/07/04
- Updated to work with Android 12.1 AOSP minimal TWRP manifest

= 2022/05/29
- Should work correctly with Android 11 based source code

= 2022/02/03
- Due to the hardware resource limitation of GitHub action, this version cannot be compiled based on AOSP and other source codes of Android 11 and above. If necessary, please use local compilation

= 2021/10/29: 
- Refactored version 2.0
- Completely reconstruct the use logic to reduce the difficulty of use
- Optimize the parameter transfer part, now you can run multiple Workers at the same time
```

-----

## Parameter Description

| Name | Description | Example |
| ------------ | -------------------- | ------------ |
| `MANIFEST_URL` | Source address | https://github.com/minimal-manifest-twrp/platform_manifest_twrp_aosp.git |
| `MANIFEST_BRANCH` | Source branch | twrp-12.1 |
| `DEVICE_TREE_URL` | Device address | https://github.com/TeamWin/android_device_asus_I003D |
| `DEVICE_TREE_BRANCH` | Device branch | android-12.1 |
| `DEVICE_PATH` | Device location | device/asus/I003D |
| `COMMON_TREE_URL` | Common tree address | https://github.com/TeamWin/android_device_asus_sm8250-common |
| `COMMON_PATH` | Common tree location | device/asus/sm8250-common |
| `DEVICE_NAME` | Model name | I003D |
| `MAKEFILE_NAME` | Makefile name | twrp_I003D |
| `BUILD_TARGET` | Build Target Partition (boot/recovery/vendorboot) | recovery |

-----

## How to use
```
For example, your username is: JohnSmith
```
#### 1. Click 'Fork' in the upper right corner of this repository
![image](https://user-images.githubusercontent.com/37921907/177914706-c92476c5-7e14-4fb3-be94-0c8a11dae874.png)
#### 2. After waiting for the automatic redirection, you will see your own username
![image](https://user-images.githubusercontent.com/37921907/177915106-5bde6fc9-303c-479e-b290-22b48efd1e4e.png)
#### 3. Change the [username and email](https://github.com/CaptainThrowback/Action-Recovery-Builder/blob/main/.github/workflows/Recovery%20Build.yml#L100-L101) in the workflow to reflect your Github credentials (optional)
## Setting up SSH Keys (optional)
#### 4. Go to Settings, then select Deploy keys and select "Add deploy key" button.

#### 5. On your Android device, install [Termux](https://github.com/termux/termux-app/releases)

#### 6. Install openssh in Termux and generate ssh keys. (Do not use passphrase for keys)
NOTE: When creating the deploy key for a repository like git@github.com:owner/repo.git or https://github.com/owner/repo, put that URL into the key comment. (Hint: Try ssh-keygen ... -C "git@github.com:owner/repo.git".)
owner = your Github username
```
pkg install openssh
ssh-keygen -t ed25519 -C "git@github.com:owner/Action-Recovery-Builder.git"
```
#### 7. Add the keys to your repo. In Termux, use the following commands:
```
cd /data/data/com.termux/files/usr/etc/ssh
cat ssh_host_ed25519_key.pub
```
  Select and copy the key then paste in the box for Key.
  You can name it whatever you choose for the title.

#### 8. Now to add your private ssh key. Back in Termux:
```
cat ssh_host_ed25519_key
```
   Copy the output from Termux.

   In your browser, select *Secrets* under the Security tab.
   Select Actions
   Select New repository secret
   For the New secret name, it should be SSH_PRIVATE_KEY
   Paste the output from ssh_host_ed25519_key into the Value box.
   Then select Add secret.

## Building the Recovery
#### 9. Select the legacy workflow for your Android build tree
![image](https://user-images.githubusercontent.com/37921907/177915304-8731ed80-1d49-48c9-9848-70d0ac8f2720.png)
#### 10. Click 'Run workflow' and fill in according to the above 'parameter description'
![image](https://user-images.githubusercontent.com/37921907/177915346-71c29149-78fb-4a00-996f-5d84ffc9eb8c.png)
#### 11. After filling in, click 'Run workflow' to start running

-----

## Compilation results
Can be downloaded at [Release](../../releases)

-----
## Remark

#### TeamWin Recovery Project: https://github.com/minimal-manifest-twrp
#### OrangeFox Recovery Project: https://gitlab.com/OrangeFox/Manifest
#### SKYHAWK Recovery Project: https://github.com/SHRP/platform_manifest_twrp_omni
