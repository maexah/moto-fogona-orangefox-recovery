# Technical write-up: OrangeFox R12.0_0 on Motorola Moto G Play 2024 (fogona)

**Device:** Motorola Moto G Play 2024, Cricket `XT2413-1` (`fogona_g` / `fogona`)
**Stock firmware:** Android 14 build `U1TFS34.100-35-4-1`, security patch `2024-10-01`
**Kernel:** `5.15.123-android13-8-00022-g290bec0426a6-ab12168259`
**Active slot during work:** `_b`
**Partition layout:** A/B with dedicated 100 MiB (`0x06400000`) `recovery_a` / `recovery_b` partitions, virtual-A/B `super`, UFS storage.
**Touch controller:** Chipone (`chipone-tddi` / `chipone_tddi_v2_mmi`).

The bootloader must already be unlocked (`securestate: flashing_unlocked`,
orange verified-boot state). See the companion bootloader unlock repository:
<https://github.com/maexah/moto-abl-bufswap-unlock>.

---

## 1. Base recovery and why upstream was not directly usable

Upstream base:

- **OrangeFox R12.0_0 Unofficial** (`fox_12.1`, manifest 12.1, core commit `8cd9df2b4`),
  GitHub release tag `v.7.2` / release name `V.7.2.1` (2026-12-13), asset
  `OrangeFox.zip` SHA-256
  `e1118bca961d9b0986ad31fe7401bebfe4bb993fc3cc062f4a15cf2730517d8c`.
- Upstream inner recovery image `FOGONA_WORKING_BACKUP/recovery_WORKING.img`,
  SHA-256 `8f392c8b674b7f1644a6ef6828a8a5f4969a149f360d896230a89dc6576e8f36`.
- Boot header v4, `kernel_size = 0` (kernel comes from stock `boot`/`vendor_boot`
  path), LZ4-legacy ramdisk, `signature_size = 4096`, 100 MiB padded image with AVB
  hash footer (`--algorithm NONE`).

Why unmodified upstream failed on 35-4-1:

- The upstream port targets newer 35-14-1-xx firmware. Its 242 bundled kernel modules
  have vermagic `5.15.185-12433-gf4afb2cb3428[-ab]`, while this phone runs kernel
  `5.15.123` (`CONFIG_MODVERSIONS=y`). Loading fails or mismatches symbol CRCs.
  In particular `qcom_glink.ko` and `qcom_smd.ko` require
  `rpmsg_register_device_override`, absent from 35-4-1 vmlinux.
- **Fix in stage 1:** replace all 242 modules in the ramdisk with stock 35-4-1
  modules (236 from stock `vendor_boot` vendor ramdisk, 6 extras from stock
  `vendor_dlkm`: `chipone_tddi_v2_mmi`, `ilitek_v3_mmi`, `ldo_vibrator_mmi`,
  `nova_0flash_mmi`, `sensors_class`, `q6_pdr_dlkm`). All 242 match stock
  byte-for-byte; vermagic groups are `5.15.123-00163-g7e5e16894ceb` (27) and
  `...-ab` (215). All 240 `insmod` entries in `init.recovery.qcom.rc` resolve.

---

## 2. SELinux policy: merged stock policy + OrangeFox permissive domains

OrangeFox's 610,168-byte `/sepolicy` lacks vendor security contexts/classes for
Qualcomm services (`vendor_hal_keymint_qti_exec`, `vendor_hal_gatekeeper_qti_exec`,
`vendor_hal_keymaster_qti_exec`, `vendor_hal_qseecom_default_exec`, etc.). Result:
`vendor.qseecomd`, `vendor.keymint-qti`, `gatekeeper-1-0` restart-loop and
Keystore/KeyMint never come up.

A wholesale swap to the stock 35-4-1 compressed `/sepolicy` (1,345,973 bytes) was
tested and **rejected**: recovery bootlooped with no USB enumeration. OrangeFox's
userland needs its own policy additions.

**Implemented fix:** compile a merged CIL policy from the stock 35-4-1 platform +
vendor policy (including VNDK 33 mapping CILs and system_ext/product policy) plus:

- `assets/custom_ofx.cil` — grants permissive to OrangeFox's recovery domains:
  `ueventd recovery su postinstall adbd logd init fastbootd vendor_init`, and adds
  the OrangeFox-only types: `apex_test_prepostinstall_devpts`, `healthd_exec`,
  `nonplat_service_contexts_file`, `su_userfaultfd`, `sysfs_block`, `virtmanager`,
  `virtmanager_exec`, `vr_hwc`, `vr_hwc_exec`.
- Resulting binary: `assets/merged_ofx_policy.bin` — **2,308,441 bytes**, 3364 types.

The compiled policy is committed to this repo so builders do not need the full
SELinux toolchain.

---

## 3. Missing VNDK libs and VINTF files

With the merged policy in place, vendor HALs still crash-looped due to missing
libraries normally supplied by the stock VNDK 33 APEX. Added 5 libs to
`/system/lib64` in the ramdisk (from stock `com.android.vndk.v33.apex`):

- `android.hardware.security.keymint-V2-ndk.so`
- `android.hardware.security.secureclock-V1-ndk.so`
- `android.hardware.security.sharedsecret-V1-ndk.so`
- `libdmabufheap.so`
- `libion.so`

Then OrangeFox's `keystore2` crashed in `libkeystore2_vintf_cpp.so` because its
`libvintf.so` could not obtain the device HAL manifest, and later panicked on
`Failed to register service android.system.keystore2.IKeystoreService/default`
because `/system/etc/vintf` lacked the stock VINTF manifests/matrices.

Fixes:

- Replace `/system/lib64/libvintf.so` with the stock 35-4-1 `libvintf.so`
  (SHA-256 `e24c52c4ef9e67e6276e7cc0d986ae53ec90aed850e571649d8311cbb481ea16`).
- Bake stock 35-4-1 `/system/etc/vintf` files (manifest.xml fragments,
  compatibility matrices) into the ramdisk.
- Replace OrangeFox's UPX-compressed keystore2 with its unpacked copy (SHA-256
  `e07e6c822b66520e5c5de8f89f1e6226ddd2badfc72acc347f8d1053eaab4d18`) to simplify
  debugging; UPX itself was not the cause.

---

## 4. KeyMint TEE failures (-62 → -8 → -49)

Recovery `prop.default` had wrong build identity for the stock 14 key blobs:

- `ro.build.version.release=12`, `ro.build.version.sdk=32`,
  `ro.build.version.security_patch=2099-12-31`,
  `ro.vendor.build.security_patch=2099-12-31`, old fingerprint/description.

That produced `KEY_REQUIRES_UPGRADE (-62)`, then `upgradeKey` failed. After
setting stock Android 14 values (`release=14`, `sdk=34`, `security_patch=2024-10-01`,
`ro.vendor.build.security_patch=2024-10-01`, matching build props/fingerprint),
metadata decryption got past the upgrade gate but KeyMint `begin_operation`
returned `-8 INCOMPATIBLE_BLOCK_MODE`.

Fresh TEE key generation via `keystore_cli_v2 generate --seclevel=tee` returned
`-49 SECURE_HW_COMMUNICATION_FAILED`, proving TEE operations were broadly broken,
not just the metadata blob.

### Actual root causes (confirmed by independent analysis and live verification)

1. **qseecomd listener registrations failed.** OrangeFox never applies stock
   `/vendor/etc/ueventd.rc` rules early enough, so kernel-created nodes
   `/dev/dma_heap/qcom,qseecom` and `/dev/dma_heap/qcom,qseecom-ta` stayed
   `0600 root:root`. `qseecomd` drops privileges to uid/gid 1000 (`system`), so
   every QSEECom listener (RPMB, GPT, SSD, secure UI, DRM time/fs, GPFS, QISL,
   SPL, etc.) failed with `DMA-Buf allocation failed ... errno = 13` /
   `No ion heap of name qcom,qseecom exists`. The KeyMint TA's RPMB/storage
   proxy path depends on these listeners.
   Stock rule: `/dev/dma_heap/qcom,* 0444 system system`.
   The UFS RPMB device node `/dev/0:0:0:49476` (bsg 238:1) was also `0600
   root:root`; stock rule makes it `0600 system system`. `librpmb.so` opens this
   node directly.
2. **`qrng_dlkm.ko` was never loaded.** Stock first-stage `modules.load` loads the
   QTI MSM Random Number Driver; OrangeFox's `init.recovery.qcom.rc` did not.
   The KeyMint TA's RNG path returned `-49` when it could not obtain random bytes.

After adding the ueventd rules + runtime chmod/chown and `insmod
/lib/modules/qrng_dlkm.ko`, `keystore_cli_v2 generate/sign-verify/delete` worked
and metadata key operations proceeded. Both errors `-8` and `-49` disappeared.

Independent model analyses (GLM and Qwen) were used during debugging; both
converged on the qseecomd dmabuf-heap/RPMB/uid issue and missing `qrng` module.
Notes from that analysis:

- Keymaster TA is the ELF on `keymaster_b` (ABL preloads it into TrustZone; the
  TA reports API 4.1 / TA 4.1012).
- `-49` can be the TA negating a backing-service error (e.g., RNG/storage).
- HLOS props are read at HAL startup, not by TZ itself; baking correct stock A14
  props into `prop.default` avoids needing runtime `resetprop`.

---

## 5. Startup ordering and why decryption hung/failed

### 5.1 Saving order: TWRP decrypt must wait for vendor services + keystore2

Recovery starts concurrently with `prepdecrypt`, but TWRP calls `Decrypt_Data()`
early. KeyMint/keystore2 are not ready until stock vendor is mounted and the TEE
TA has loaded (~3–4 seconds for keystore2 to register after start).

`prepdecrypt.sh` now uses a **FIFO barrier**:

1. TWRP parses `/etc/recovery.fstab` early, then calls `Write_Fstab()` which does
   `fopen("/etc/fstab", "w")` immediately before `Decrypt_Data()`.
2. `prepdecrypt.sh` creates `/etc/fstab` as a FIFO. TWRP blocks in
   `wait_for_partner`.
3. `prepdecrypt.sh` scans `/proc/*/comm == recovery` + `wchan == wait_for_partner`
   to detect that TWRP is blocked.
4. Only then does it mount/prepare services, and finally drains/writes the FIFO
   (replacing it with a regular file), releasing TWRP into decryption.

Other startup fixes in `prepdecrypt.sh` / rc files:

- `keystore2.rc`: removed `on late-init start keystore2`; service is `disabled`
  and started explicitly by `prepdecrypt.sh` after vendor is mounted.
- Start order: `vendor.qseecomd` → wait running → `vendor.keymint-qti` → wait
  running → sleep 3 → `gatekeeper-1-0` → wait → `keystore2` → wait running.
- Wait for keystore2 to actually register with servicemanager by polling
  `keystore_cli_v2 list` (returns 255 immediately until service is up; returns
  `Keys:` rc 0 when ready). A fixed 2 s sleep was too short on cold boot (~3 s
  needed after process start).
- Mount `/vendor/firmware_mnt` from the **active-slot ext4** modem partition
  (`modem_b` here). OrangeFox's original early-init tried mounting `modem_a` as
  `vfat` and failed; `modem` partitions on this device are ext4. Also mount
  `/mnt/vendor/persist` (ext4 rw) as stock does.
- Fix permissions on `/dev/dma_heap/qcom,*`, `/dev/0:0:0:49476`,
  `/dev/qseecom`, `/dev/smcinvoke` right before services start.
- Add `/dev/dma_heap/qcom,*` and `/dev/0:0:0:49476` rules to baked
  `/system/etc/ueventd.rc` so nodes created by ueventd already have correct
  ownership/mode.
- Add `insmod /lib/modules/qrng_dlkm.ko` in `init.recovery.qcom.rc` after
  `smcinvoke_dlkm.ko`.

### 5.2 Boot HAL `cp_needsCheckpoint()` infinite block

During `fs_mgr_do_mount()`, OrangeFox's vold calls `cp_needsCheckpoint()`, which
calls HIDL `IBootControl::getService()` (`android.hardware.boot@1.0::IBootControl/default`).
The boot HAL is lazy-started by hwservicemanager, but its QTI implementation calls
`libfs_mgr::ReadDefaultFstab()` which reads `/etc/recovery.fstab` (the default fstab
path in the recovery build). OrangeFox's `recovery.fstab` uses 4-field TWRP lines
(`/system ext4 system flags=...`), so libfs_mgr fails parsing
(`expected 5 fields, got 4`). The boot HAL exits; HIDL `getService()` retries
forever, and recovery's main thread is stuck in `futex_wait` — decryption appears
to hang.

**Fix:** after TWRP has parsed `/etc/recovery.fstab` and is blocked at the FIFO,
`prepdecrypt.sh` overwrites `/etc/recovery.fstab` with the standard AOSP 5-field
fstab from stock `/vendor/etc/fstab.qcom`. The lazy boot HAL then parses it,
registers `android.hardware.boot@1.2::IBootControl/default`, and
`cp_needsCheckpoint()` returns. (Verified: when `/vendor` was not mounted early,
TWRP copied `/first_stage_ramdisk/fstab.qcom` into `/etc/additional.fstab`; that
file has no `/data` entry, causing `fscrypt_mount_metadata_encrypted` to fail with
`Failed to get data_rec for /data`. `prepdecrypt.sh` therefore also overwrites
`/etc/additional.fstab` with `/vendor/etc/fstab.qcom`.)

### 5.3 Missing kernel `fscrypt` keyring

vold's `installKey()` adds a `fscrypt-provisioning` key into a keyring named
`fscrypt` linked under the session keyring. Android init normally calls
`FscryptInstallKeyring()` during `fs_mgr_mount_all`; OrangeFox recovery init never
does. Without it, FBE key installation fails with:

```
Unable to find device keyring: Required key not available
Failed to install fscrypt key to /data: Invalid argument
```

**Fix:** tiny static AArch64 helper `assets/foxkeyring` (source generator
`tools/make_foxkeyring.py`) calls:
`add_key("keyring", "fscrypt", NULL, 0, KEY_SPEC_SESSION_KEYRING)`.
It is executed by `prepdecrypt.sh` (an init child sharing init's session keyring
with the `recovery` service). Provisioning keys then appear in `/proc/keys`
(matching the DE/CE key refs), and FBE key installation succeeds.

---

## 6. TWRP/OrangeFox post-decrypt fixes

### 6.1 ADB died after decryption: missing configfs `mtp,adb`

After storage became available, TWRP's `Enable_MTP()` sets:
`sys.usb.config=none` (init unbinds UDC), writes `idVendor`/`idProduct`, then sets
`sys.usb.config=mtp,adb`. OrangeFox's `init.rc` only had configfs handlers for
`adb`, `fastboot` and `sideload`; there was no `mtp,adb` trigger and no
`ffs.mtp` function, so the UDC stayed `none` and USB (including ADB) disappeared
permanently. Manually toggling ADB in the UI could not fix it.

**Fix in baked `/system/etc/init/hw/init.rc`:**

- create `/config/usb_gadget/g1/functions/ffs.mtp`;
- mount `functionfs mtp` at `/dev/usb-ffs/mtp`
  (`rmode=0770,fmode=0660,uid=2000,gid=2000`);
- `on property:sys.usb.config=mtp,adb: start adbd`;
- add configfs trigger for `sys.usb.config=mtp,adb && sys.usb.ffs.ready=1 &&
  sys.usb.ffs.mtp.ready=1 && sys.usb.configfs=1`:
  `idProduct 0x4EE2`, configuration `"mtp_adb"`, clean `f1`/`f2`, symlink
  `ffs.mtp`→f1 and `ffs.adb`→f2, write `${sys.usb.controller}` to `UDC`,
  set `sys.usb.state`;
- clean up `f2` in the `none` trigger as well.

Verified: host sees `18d1:4ee2` (MTP + debug), gadget `f1 -> ffs.mtp`,
`f2 -> ffs.adb`, UDC `4e00000.dwc3`, `sys.usb.config=mtp,adb`, MTP server adds
storage `/data/media/0`, ADB remains connected.

### 6.2 `/sdcard` broken and FBE keys lost due to bogus `/sdcard` microSD entry

The recovery.fstab from the device tree contained:

```
/sdcard  vfat  /dev/block/mmcblk1p1  flags=display=MicroSD;storage;wipeingui;removable
```

That is an external microSD slot mapping, not the internal emulated storage. In
TWRP, the presence of any `/sdcard` partition disables automatic `datamedia`
detection (`Find_Partition_By_Path("/sdcard") == NULL` check fails). Consequences:

- `datamedia` stayed false; `/data` was not marked `Is_Settings_Storage`;
- `Symlink_Mount_Point` was never set to `/sdcard`, so `Post_Decrypt()`'s
  `Bind_Mount()` failed (`Unable to bind mount /sdcard to /data/media`);
- `UnMount_Main_Partitions()` unmounted `/data` after decrypt because
  `!datamedia`. Unmounting the f2fs superblock drops its fscrypt master keys;
  later mounts of `dm-12` showed ciphertext filenames (`Required key not
  available`, base64-like directory names in `/data/system`, `/data/misc`,
  `/data/media/0`).

`ksu`/FBE keys had been installed correctly (4 provisioning keys in `/proc/keys`,
matching directory policy identifiers); they were just lost on the remount.

**Fix:** remove the `/sdcard` microSD line from baked `system/etc/recovery.fstab`
(commented out). TWRP then detects data/media emulation:

- logs `Using automatic handling for /data/media emulated storage device` and
  `Setting up '/data' as data/media emulated storage`;
- `New storage path after decryption: /data/media/0`;
- `/sdcard` is bind-mounted from `/data/media/0` (verified `dm-12 on /sdcard`);
- `/data` stays mounted, FBE keys stay live, and `/data/media/0` shows plaintext
  `Alarms`, `Android`, `DCIM`, `Download`, `Pictures`, etc.

---

## 7. Files baked into the final ramdisk (changes vs upstream)

| Path | Change / purpose |
|---|---|
| `/lib/modules/*.ko` (242) | Stock 35-4-1 modules matched to kernel 5.15.123 |
| `/lib/modules/qrng_dlkm.ko` | Added stock QTI RNG driver, `insmod` in init rc |
| `/sepolicy` | Merged stock 35-4-1 CIL + OrangeFox permissive domains (2,308,441 B) |
| `/system/lib64/{android.hardware.security.keymint-V2-ndk,secureclock-V1-ndk,sharedsecret-V1-ndk,libdmabufheap,libion}.so` | VNDK 33 libs needed by vendor keymint/gatekeeper/qseecom |
| `/system/lib64/libvintf.so` | Stock 35-4-1 libvintf |
| `/system/bin/keystore2` | Unpacked (same version) copy |
| `/system/etc/vintf/*` | Stock 35-4-1 VINTF manifest fragments + matrices |
| `/prop.default` | Stock A14 build props (release 14/sdk 34/patch 2024-10-01/vendor patch/fingerprint) |
| `/system/etc/ueventd.rc` | qcom dma_heap 0444 system:system; `/dev/0:0:0:49476` 0600 system:system |
| `/system/bin/foxkeyring` | Static AArch64 helper creating session keyring `fscrypt` |
| `/system/bin/prepdecrypt.sh` | FIFO sync, mounts vendor/firmware_mnt/persist, node perms, fstab fixes, ordered service startup, keystore2 readiness wait, keyring helper |
| `/system/etc/init/keystore2.rc` | `disabled`; started by prepdecrypt after vendor/KeyMint ready |
| `init.recovery.qcom.rc` | Remove bogus vfat modem_a early mount; add qrng insmod |
| `/system/etc/init/hw/init.rc` | Add configfs `ffs.mtp` + `mtp,adb` trigger |
| `/system/etc/recovery.fstab` | Remove `/sdcard` microSD entry (enable datamedia `/data/media/0`) |
| `/system/etc/additional.fstab` | Fallback copy of stock `/vendor/etc/fstab.qcom` |
| `/system/etc/vintf/manifest/android.system.keystore2-service.xml` | Replaced by stock fragment |

No changes were made to `boot`, `system`, `vendor`, `init_boot`, `vendor_boot`,
`dtbo`, `super` or userdata. Only `recovery_b` was written.

---

## 8. Final image

- File: `OrangeFox-R12.0_0-Unofficial-fogona-3541-decrypt.img`
- Size: `104,857,600` bytes (100 MiB partition padded)
- SHA-256: `a770df9b15af01c1031bdb38d9dca18b2baae9896b6b0ce866dbb5456abf49c0`
- Ramdisk size: `31,188,196` bytes (LZ4 legacy; 2,366,236 B under 32 MiB limit)
- Header v4, `kernel_size=0`, `signature_size=4096`, AVB footer algorithm NONE
  (unlocked bootloader).

The full build chain is deterministic: running the scripts in this repo with
the documented inputs reproduces this exact SHA-256.

---

## 9. Cold-boot verification evidence (sanitized)

From `/tmp/recovery.log` after cold boot:

```
I:Using automatic handling for /data/media emulated storage device.
I:Setting up '/data' as data/media emulated storage.
I:Successfully decrypted metadata encrypted data partition with new block device: '/dev/block/dm-12'
I:File Based Encryption is present
Attempting to initialize DE keys
...
Attempting to decrypt user's synthetic password
Is_Weaver
using secdis to decrypt spblob
Attempting to unwrap synthetic password blob
spblob v2 / v3
Attempting to unlock user storage
Attempting to prepare user storage
User 0 Decrypted Successfully!
I:All found users are decrypted.
Data successfully decrypted
I:New storage path after decryption: /data/media/0
...
Successfully decrypted with default password.
...
I:[MTP] created new mtpserver object
I:[MTP] mtppipe add storage 65538 '/data/media/0'
```

Mounts:

```
/dev/block/dm-12 on /data type f2fs (rw,...,inlinecrypt,...)
/dev/block/dm-12 on /sdcard type f2fs (rw,...,inlinecrypt,...)
```

Storage listings:

```
/sdcard: .transforms, Alarms, Android, Audiobooks, DCIM, Documents,
         Download, Movies, Music, Notifications, Pictures, Podcasts
/data/system: appops, appops.xml, battery-history, batterystats.bin, ...
```

USB / ADB / keystore checks:

```
host lsusb: Bus ... ID 18d1:4ee2 Google Inc. Nexus/Pixel Device (MTP + debug)
sys.usb.config = mtp,adb
sys.usb.state  = mtp,adb
sys.usb.ffs.ready = 1
sys.usb.ffs.mtp.ready = 1
/config/usb_gadget/g1/configs/b.1/f1 -> ffs.mtp
/config/usb_gadget/g1/configs/b.1/f2 -> ffs.adb
/config/usb_gadget/g1/UDC = 4e00000.dwc3
keystore_cli_v2 list -> "Keys:" (rc 0)
ADB remained connected for 60+ s after MTP switch-over.
```

`misc` partition first 32 bytes were zero after recovery boot (BCB clear);
`recovery.log` shows `Unmounting main partitions...` no longer unmounts `/data`
because datamedia is active.

---

## 10. Known harmless noise and caveats

- `Unable to unmount '/vendor'` appears because `prepdecrypt.sh` keeps `/vendor`
  mounted after TWRP's `Process_Keymaster_Version()` tries to unmount it; harmless
  for recovery operation.
- `Failed to mount '/system_root' (Permission denied)` appears during OrangeFox
  startup/system detail checks in this environment; does not affect recovery UI,
  decryption, backups, ADB or MTP.
- OrangeFox's `foxstart.sh` later sets `ro.build.version.release` from
  `/vendor/build.prop` (13) for ROM-compatibility reporting. KeyMint has already
  started and read the baked 14/2024-10-01 props; on the next cold boot the baked
  props are present again before KeyMint starts. Avoid manually restarting
  KeyMint during an already-booted recovery with those overwritten props.
- Do not apply this image to other firmware builds without re-checking kernel
  module vermagic, KeyMint TA/props, VINTF and vendor fstab. It was built for
  stock Android 14 `U1TFS34.100-35-4-1` on `fogona` XT2413-1.
- Stock recovery rollback: `fastboot flash recovery_b stock/recovery.img`
  (stock 35-4-1 `recovery.img` SHA-256
  `aae4779384a1ca91931f1dfb3deccec451e3b04d6290aabde2b67ee4c59470a5`).
- `fastboot boot <recovery.img>` is not usable with this kernel-less recovery
  layout; ABL reports `No valid operating system could be found`. Use
  `fastboot flash recovery_b` and boot recovery via `fastboot reboot recovery`
  or the bootloader menu.

---

## 11. Reference material used

- Upstream OrangeFox `fogona` release / device tree:
  <https://github.com/PhantomVr1133/android_device_motorola_fogona> and
  <https://github.com/PhantomVr1133/android_device_motorola_fogona/releases>
- OrangeFox Recovery project: <https://github.com/OrangeFoxRecovery>
- TWRP source tree (`fox_12.1` derivative): `bootable/recovery`, `system/vold`
- AOSP 12L `system/core/fs_mgr` and `init/fscrypt_init_extensions.cpp` for
  understanding fstab parsing, keyring setup, and fscrypt provisioning keys
- Linux kernel `fs/crypto` / fscrypt UAPI for `FS_IOC_ADD_ENCRYPTION_KEY` and
  hardware-wrapped key semantics
- Companion unlock tool: <https://github.com/maexah/moto-abl-bufswap-unlock>
