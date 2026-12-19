# Debugging journal (2026-12-18)

Sanitized working log of the investigation; device serials removed. Local host
paths are described generically (`inputs/`, `out/`).

## Device baseline (read-only)

- Model: Moto G Play 2024 (`fogona_g` / `fogona`), Cricket SKU `XT2413-1`
- Build: `U1TFS34.100-35-4-1` (Android 14, security patch 2024-10-01),
  MBM `MBM-3.0-fogona-8a6797a117f-240930-U1TFS34.100-35-4-1-21139`
- Kernel: `5.15.123-android13-8-00022-g290bec0426a6-ab12168259`
  (#1 SMP PREEMPT Mon Jul 15 10:28:29 UTC 2024)
- Active slot `_b`; bootloader unlocked (`ro.boot.flash.locked=0`,
  `verifiedbootstate=orange`); UFS; dedicated A/B `recovery_a`/`recovery_b`
  (100 MiB / `0x06400000` each); touch `chipone-tddi`
- Matching stock firmware archived locally: 35-4-1 Cricket (`35-4-1-cc/full.zip`)
  - stock `recovery.img` SHA-256
    `aae4779384a1ca91931f1dfb3deccec451e3b04d6290aabde2b67ee4c59470a5`
  - stock `boot.img` SHA-256
    `bfb0c93463b4a32e95c99b02e532adaa0da6623248fa8c50bec2194d7a005fe3`

## Candidate survey

| Project | Status | Verdict |
|---|---|---|
| OrangeFox R12.0_0 Unofficial (PhantomVr1133 / XDA), tag `v.7.2`, release `V.7.2.1`, 2026-12-13 | `OrangeFox.zip` 86,813,312 B, SHA-256 `e1118bca961d9b0986ad31fe7401bebfe4bb993fc3cc062f4a15cf2730517d8c`; contains `recovery_WORKING.img` + installer zip + device tree | Chosen base, but built for 35-14-1-18 modules; must re-port for 35-4-1 |
| Official TWRP | No `fogona` in device list | Not available |
| d1g0l3b1ck TWRP | README: semi-working; touch, ADB/MTP, encryption, zip flashing broken | Rejected |
| richrobber2/fogona-recovery-build | Oct 2026 experimental CI workspace; no ready image | Rejected |
| LineageOS 24.0 unofficial (naf419) | Ships own Lineage recovery + device/vendor/kernel trees | Future ROM track |

## Phase 1 — module-matched base port

Upstream `recovery_WORKING.img` is boot header v4, `kernel_size=0`, LZ4-legacy
ramdisk 29,950,835 B, 100 MiB partition with AVB footer. Its 242 modules had
vermagic `5.15.185-12433-gf4afb2cb3428[-ab]`, incompatible with the 35-4-1 kernel
5.15.123 (CONFIG_MODVERSIONS). Notably `qcom_glink.ko` and `qcom_smd.ko`
referenced `rpmsg_register_device_override`, missing from 35-4-1 vmlinux.

- Replaced all 242 modules from stock 35-4-1 `vendor_boot` (236) and
  `vendor_dlkm` (6 extras): `chipone_tddi_v2_mmi`, `ilitek_v3_mmi`,
  `nova_0flash_mmi`, `ldo_vibrator_mmi`, `sensors_class`, `q6_pdr_dlkm`.
- Verified 242/242 byte-identical to stock sources; vermagic
  `5.15.123-00163-g7e5e16894ceb` (27) / `...-ab` (215); 240 `insmod` targets
  resolve; no `5.15.185-` strings left.
- Base port image:
  `OrangeFox-R12.0_0-Unofficial-fogona-3541-port.img`, SHA-256
  `8057394e7bb570df767c2f82e322d1e9e290adab3ec5a2668eb60acb373f4539`,
  ramdisk 30,064,186 B.

## Phase 2 — flashing and early state

- `fastboot boot <image>` failed: ABL error `No valid operating system could be
  found` (kernel-less recovery image). `fastboot flash recovery_b` worked.
- `fastboot reboot recovery` booted OrangeFox; UI started at 720x1600 DRM; touch,
  navigation and menus verified by user.
- Active slot b, recovery_b only modified. Stock rollback ready.
- Open issue: `/data` not decrypted; vendor `qseecomd`, `keymint-qti`,
  `gatekeeper-1-0` restart-looping; SELinux "left unmapped" context denials for
  `vendor_hal_keymint_qti_exec`, `vendor_hal_gatekeeper_qti_exec`,
  `vendor_hal_qseecom_default_exec`, etc.

## Phase 3 — SELinux policy

- OrangeFox `/sepolicy` (610,168 B) lacked vendor keymint/gatekeeper/qseecom
  contexts. Runtime `setenforce 0` + service restart did not fix missing types.
- Test variant with wholesale stock 35-4-1 `/sepolicy` (1,345,973 B) bootlooped
  with no USB; rejected and recovered via known-good port image.
- Built merged CIL policy: stock 35-4-1 platform + vendor CIL (VNDK 33 mapping
  CILs, system_ext/product) + OrangeFox permissive domains
  (`ueventd recovery su postinstall adbd logd init fastbootd vendor_init`) +
  OrangeFox-only types (`apex_test_prepostinstall_devpts`, `healthd_exec`,
  `nonplat_service_contexts_file`, `su_userfaultfd`, `sysfs_block`, `virtmanager`,
  `virtmanager_exec`, `vr_hwc`, `vr_hwc_exec`).
- Result `merged_ofx_policy.bin`: 2,308,441 B, 3364 types. Vendor services then
  stayed up.
- Added 5 VNDK 33 libs from stock `com.android.vndk.v33.apex`:
  `android.hardware.security.keymint-V2-ndk.so`,
  `android.hardware.security.secureclock-V1-ndk.so`,
  `android.hardware.security.sharedsecret-V1-ndk.so`, `libdmabufheap.so`,
  `libion.so`.
- `keystore2` crashed in `libkeystore2_vintf_cpp.so` (null device HAL manifest);
  fixed by stock `libvintf.so`. Then `keystore2` panicked registering service
  because `/system/etc/vintf` was incomplete; fixed by baking stock 35-4-1
  `/system/etc/vintf` files. `keystore2` registered successfully.

## Phase 4 — KeyMint and props

- Recovery props originally: release 13/12, sdk 32, security patch 2099-12-31,
  vendor patch 2099-12-31, old fingerprint/description. Metadata key retrieval
  returned KeyMint `-62 KEY_REQUIRES_UPGRADE`, then `upgradeKey` → `-8`.
- Runtime `resetprop` to stock A14 values (release 14, sdk 34, patch
  2024-10-01, vendor patch 2024-10-01, stock fingerprint) changed error to `-8`
  directly, then fresh keygen returned `-49 SECURE_HW_COMMUNICATION_FAILED`.
- Two independent model consults (GLM, Qwen) plus live logs identified:
  - `qseecomd` (drops to uid/gid 1000 `system`) could not open
    `/dev/dma_heap/qcom,qseecom*` (kernel default `0600 root:root`), because
    OrangeFox's ueventd never applied stock `/vendor/etc/ueventd.rc` rules
    (`/dev/dma_heap/qcom,* 0444 system system`). All QSEECom listeners (RPMB,
    GPT, SSD, secure UI, DRM time/fs, GPFS, QISL, SPL) failed registration with
    `DMA-Buf allocation failed ... errno = 13` / `No ion heap of name
    qcom,qseecom exists`.
  - The UFS RPMB bsg node `/dev/0:0:0:49476` was `0600 root:root`; stock rule makes
    it `0600 system system`. `librpmb.so` opens this node directly.
  - `qrng_dlkm.ko` (QTI MSM Random Number Driver) is loaded by stock first-stage
    `modules.load` line 80 but never insmoded by OrangeFox recovery init; KeyMint
    TA RNG returned `-49`.
- Runtime chmod/chown + `insmod /lib/modules/qrng_dlkm.ko` + service restart made
  `keystore_cli_v2 generate/sign-verify/delete` succeed; metadata decrypt worked.
- Baked fixes: ueventd rules, prepdecrypt chmod/chown, `insmod
  /lib/modules/qrng_dlkm.ko` in `init.recovery.qcom.rc`, stock A14 props in
  `prop.default`.

## Phase 5 — boot flow / fstab / keyring / ordering

- First full-boot attempts still printed `Unable to decrypt metadata encryption`.
  Root causes found:
  1. TWRP `GetFstabPath` picked `/first_stage_ramdisk/fstab.qcom` (no `/data`
     entry!) when `/vendor` was not mounted at that moment; TWRP copied it to
     `/etc/additional.fstab`, so `fscrypt_mount_metadata_encrypted` failed
     `GetEntryForMountPoint("/data")`.
  2. TWRP's `cp_needsCheckpoint()` during `fs_mgr_do_mount()` blocks forever in
     HIDL `IBootControl::getService()` because lazy boot HAL
     (`android.hardware.boot@1.2-service`) fails to initialize: its `libfs_mgr`
     parses `/etc/recovery.fstab` (TWRP 4-field format) and fails with
     `expected 5 fields, got 4`, then exits; HIDL client retries every second
     forever. Recovery main thread sat in `futex_wait`.
  3. vold `installKey()` needs keyring named `fscrypt` in session keyring for
     `fscrypt-provisioning` keys (`Unable to find device keyring: Required key
     not available`; then `Failed to install fscrypt key to /data: Invalid
     argument`). OrangeFox init never calls `FscryptInstallKeyring()`.
  4. Startup race: TWRP decrypt ran before vendor/KeyMint/keystore2 ready;
     fixed 2 s sleep after starting keystore2 was still too short on cold boot
     (registration took ~3 s+).
- Fixes in baked `prepdecrypt.sh`:
  - create session keyring via `/system/bin/foxkeyring`
    (`add_key("keyring","fscrypt",...)`);
  - create FIFO `/etc/fstab`; TWRP blocks in `Write_Fstab()`
    (`wchan=wait_for_partner`) before `Decrypt_Data()`;
  - detect blocked recovery process via `/proc/*/comm` + `wchan`;
  - mount `/vendor` (erofs from mapper vendor_b) if needed; mount stock A14
    `/vendor/firmware_mnt` (ext4, active-slot modem_b; OrangeFox's early vfat
    modem_a mount was wrong) and `/mnt/vendor/persist` (ext4 rw);
  - overwrite `/etc/additional.fstab` and `/etc/recovery.fstab` with stock
    `/vendor/etc/fstab.qcom` (valid AOSP fstab: gives `/data` entry to
    MetadataCrypt and lets the boot HAL initialize);
  - fix dma_heap/RPMB/qseecom/smcinvoke node permissions;
  - start `vendor.qseecomd`, wait running, sleep 1; start `vendor.keymint-qti`,
    wait running, sleep 3; start `gatekeeper-1-0`, wait running, sleep 1; start
    `keystore2` (autostart removed from `keystore2.rc`); hook `keystore_cli_v2
    list` until rc 0 (service actually registered); sleep 0.3;
  - `setprop vendor.gatekeeper.is_security_level_spu 0; setprop crypto.ready 1`;
  - drain FIFO / replace `/etc/fstab` with regular file to release TWRP.
- Result: metadata decrypt `dm-12` succeeded, FBE DE and user 0 CE decrypt
  succeeded with default password. Fragments:
  `Successfully decrypted metadata encrypted data partition with new block device:
  '/dev/block/dm-12'`, `User 0 Decrypted Successfully!`,
  `Data successfully decrypted`, `Successfully decrypted with default password.`

## Phase 6 — USB/MTP and internal storage after decrypt

- ADB disappeared ~a few seconds after decryption/UI while phone UI stayed
  interactive. Root cause: TWRP `Enable_MTP()` sets `sys.usb.config=none` (init
  unbinds UDC) then `mtp,adb`. OrangeFox `init.rc` had configfs triggers only for
  `adb`/`fastboot`/`sideload`, no `ffs.mtp` function/mount or `mtp,adb` trigger →
  UDC remained unbound. Manual ADB toggle in settings also couldn't recover.
- Fix: add `ffs.mtp` function, `/dev/usb-ffs/mtp` functionfs mount, `start adbd`
  on `mtp,adb`, configfs trigger for
  `mtp,adb && ffs.ready=1 && ffs.mtp.ready=1 && configfs=1` linking
  `ffs.mtp`/`ffs.adb` and binding UDC; clean `f2` in `none` trigger.
  Verified host `18d1:4ee2` MTP+debug, gadget f1/f2 links, MTP storage
  `/data/media/0`, ADB stayed up 60+ s.
- Another issue surfaced after fixing USB: `/sdcard` empty and `/data/system`,
  `/data/misc`, `/data/media/0` showed ciphertext names (`Required key not
  available`), while `/proc/keys` showed the 4 provisioning keys installed.
  Root cause: bogus recovery.fstab line
  `/sdcard vfat /dev/block/mmcblk1p1 ...` disabled TWRP datamedia detection.
  Consequence: `Post_Decrypt()` bind mount failed (`Unable to bind mount /sdcard
  to /data/media`), and `UnMount_Main_Partitions()` unmounted `/data` because
  `!datamedia`; unmount dropped the fscrypt superblock keys, so the next mount
  of `dm-12` showed ciphertext.
- Fix: remove the `/sdcard` microSD entry from baked `/system/etc/recovery.fstab`.
  TWRP then used automatic data/media emulation:
  `Using automatic handling for /data/media emulated storage device`,
  `Setting up '/data' as data/media emulated storage`,
  `New storage path after decryption: /data/media/0`; `/sdcard` bind-mounted
  from `/data/media/0` (`dm-12 on /sdcard`), `/data` remained mounted and FBE
  keys stayed live. `/sdcard` now showed real `Alarms`, `Android`, `DCIM`,
  `Download`, `Pictures`, etc.; `/data/system` showed plaintext files.
- Final cold boot verification: decrypt success, plaintext internal storage,
  ADB stable, MTP+ADB `18d1:4ee2`, `keystore_cli_v2 list` OK, `misc` BCB zeros.
- Final image SHA-256:
  `a770df9b15af01c1031bdb38d9dca18b2baae9896b6b0ce866dbb5456abf49c0`
  (ramdisk 31,188,196 B, deterministic rebuild matches).
