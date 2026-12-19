# Changelog

## v1.0.0 — 2026-12-18

First working OrangeFox R12.0_0 (v7.2.1, fox_12.1) port for Moto G Play 2024
(`fogona`, XT2413-1) on stock Android 14 build `U1TFS34.100-35-4-1`.

### Added

- Stock 35-4-1 kernel-module matching: all 242 OrangeFox modules replaced with
  stock 35-4-1 modules (5.15.123 vermagic); `qrng_dlkm.ko` added and loaded.
- Merged SELinux policy (stock 35-4-1 platform/vendor CIL + OrangeFox permissive
  domains/types) and 5 VNDK 33 libs for QTI vendor services.
- Stock 35-4-1 `libvintf.so` and `/system/etc/vintf` files; unpacked keystore2.
- Stock Android 14 build/security-patch props in `prop.default`.
- KeyMint TEE fixes:
  - ueventd rules + runtime permissions for `/dev/dma_heap/qcom,*`
    (`0444 system:system`) and UFS RPMB node `/dev/0:0:0:49476`
    (`0600 system:system`);
  - `QRNG` driver module load.
- `prepdecrypt.sh` FIFO-synchronized startup:
  - creates session keyring `fscrypt` via `foxkeyring` helper
    (`add_key("keyring","fscrypt",...)`);
  - mounts `/vendor`, active-slot ext4 `firmware_mnt`, `/mnt/vendor/persist`;
  - replaces `/etc/additional.fstab` and `/etc/recovery.fstab` with stock
    `/vendor/etc/fstab.qcom` (fixes missing `/data` fstab entry and libfs_mgr
    parse failure that blocked the lazy boot HAL / `cp_needsCheckpoint`);
  - starts `vendor.qseecomd`, `vendor.keymint-qti`, `gatekeeper-1-0`, and
    `keystore2` in order; waits for keystore2 registration via
    `keystore_cli_v2 list`; releases TWRP's `Write_Fstab()` FIFO.
- Configfs `mtp,adb` support in `init.rc` (`ffs.mtp` function/mount, `mtp,adb`
  UDC binding trigger, `adbd` start, `f2` cleanup) keeping ADB alive and MTP
  working after decryption.
- Removed bogus `/sdcard` microSD entry from `recovery.fstab` to enable TWRP
  datamedia (`/data/media/0` bind-mounted to `/sdcard`) and keep `/data` mounted
  so FBE keys survive.
- Full documentation, deterministic build scripts, release image asset
  `OrangeFox-R12.0_0-Unofficial-fogona-3541-decrypt.img`
  (SHA-256 `a770df9b15af01c1031bdb38d9dca18b2baae9896b6b0ce866dbb5456abf49c0`).

### Verified

- Cold boot: metadata decrypt (`dm-12`), FBE DE + user 0 CE default-password
  decrypt, plaintext internal storage, stable ADB, MTP+ADB gadget `18d1:4ee2`,
  `keystore_cli_v2 list` OK. Only `recovery_b` modified; userdata not wiped.
