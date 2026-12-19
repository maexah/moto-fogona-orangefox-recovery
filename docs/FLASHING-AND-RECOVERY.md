# Flashing, using, and recovering

## Warnings

- Built and verified only for **Moto G Play 2024 Cricket XT2413-1 (`fogona`)** on
  stock Android 14 build **`U1TFS34.100-35-4-1`** with kernel **5.15.123**.
  Other builds (e.g. 35-14-1-xx or 35-5-1) have different kernel module vermagic
  and possibly different KeyMint/vendor blobs — **do not flash this image there**
  without re-porting and re-verifying.
- Bootloader must be unlocked. See the companion tool:
  <https://github.com/maexah/moto-abl-bufswap-unlock>.
- Flashing `recovery_b` does **not** erase `userdata`/`metadata`. Wiping or
  formatting `/data` from the recovery UI does erase them. Back up anything
  important first.
- Only `recovery_b` is modified by these instructions. Stock `boot`, `system`,
  `vendor`, `init_boot`, `vendor_boot`, `dtbo` and `super` are untouched.
- This is a spare/test device workflow; keep the stock `recovery.img` for
  rollback.

## Prerequisites

- Unlocked bootloader (`fastboot getvar securestate` → `flashing_unlocked`)
- Active slot `b` (`fastboot getvar current-slot`); if on `a`, flash
  `recovery_a` instead (not tested in this work, but image layout is the same
  dedicated recovery partition) and adjust paths.
- Android `adb`/`fastboot` platform-tools
- The prebuilt image from the GitHub release (or built locally):
  `OrangeFox-R12.0_0-Unofficial-fogona-3541-decrypt.img`
  - SHA-256: `a770df9b15af01c1031bdb38d9dca18b2baae9896b6b0ce866dbb5456abf49c0`
  - Size: 104,857,600 bytes (100 MiB)

```bash
sha256sum OrangeFox-R12.0_0-Unofficial-fogona-3541-decrypt.img
```

## Flash recovery_b

From Android with USB debugging enabled:

```bash
adb reboot bootloader
# wait for fastboot
fastboot devices
fastboot flash recovery_b OrangeFox-R12.0_0-Unofficial-fogona-3541-decrypt.img
fastboot reboot recovery
```

Alternatively from fastboot, choose **Recovery mode** in the bootloader menu.

> **Do not use `fastboot boot <image>`.** This recovery image has
> `kernel_size=0` (the kernel comes from the boot/vendor_boot path). ABL rejects
> RAM-booting it with `No valid operating system could be found`. Only flash to
> `recovery_b` and boot via `fastboot reboot recovery` or the bootloader
> Recovery entry.

If `fastboot reboot recovery`/`adb reboot recovery` leaves the `misc` BCB set
(first 32 bytes = `boot-recovery`), some setups reboot back into recovery on every
normal reboot. You can clear it from recovery root (ADB shell):

```bash
adb shell 'dd if=/dev/zero of=/dev/block/bootdevice/by-name/misc bs=32 count=1 conv=notrunc'
```

On the verified test unit, `misc` first 32 bytes were already zero after
OrangeFox finished booting/decrypting; check before assuming:

```bash
adb shell 'dd if=/dev/block/bootdevice/by-name/misc bs=1 count=32 2>/dev/null | xxd'
```

## First boot expectations

- OrangeFox splash/main UI (720x1600 DRM graphics), touch/navigation working
  (Chipone touch panel).
- Cold boot takes roughly 25–35 s to reach UI/decryption because `prepdecrypt.sh`
  waits for vendor mount, TEE/RPMG/KeyMint services, and keystore2 registration
  before releasing TWRP's decryption stage. This is expected.
- On cold boot, recovery decrypts metadata `/data` (`dm-12`), then FBE DE keys and
  user 0 CE with the default password (`!`) if the device has no secure
  lockscreen credential. If the device has a PIN/pattern/password, enter it when
  prompted.
- Internal storage `/sdcard` is bind-mounted to `/data/media/0`; file manager
  should show `Alarms`, `Android`, `DCIM`, `Download`, `Pictures`, etc.
- ADB works during and after MTP enables: USB gadget switches to `mtp,adb`
  (`18d1:4ee2` MTP+debug), and `sys.usb.config=mtp,adb`.

### Quick post-boot checks (ADB)

```bash
adb devices
adb shell 'cat /proc/uptime; getprop sys.usb.config; getprop sys.usb.state'
adb shell 'mount | grep -E " /data | /sdcard | /metadata "'
adb shell 'grep -E "Successfully decrypted metadata|User 0 Decrypted|Data successfully|Successfully decrypted with default" /tmp/recovery.log'
adb shell 'ls /sdcard'
adb shell '/system/bin/keystore_cli_v2 list'
```

Expected: `/dev/block/dm-12 on /data type f2fs ... inlinecrypt`, `/sdcard` shows
plaintext folders, recovery.log contains the decrypt success lines, keystore2
`Keys:` succeeds.

## Known log messages that are harmless

- `Unable to unmount '/vendor'` — TWRP's `Process_Keymaster_Version()` tries to
  unmount vendor while `prepdecrypt.sh` keeps it mounted for recovery.
- `Failed to mount '/system_root' (Permission denied)` — OrangeFox system-detail
  probing in this recovery environment; does not affect UI/decrypt/backup/MTP.
- OrangeFox `foxstart.sh` logs overrides of `ro.build.version.release` to `13`
  from vendor build.prop after decryption for ROM reporting; this happens after
  KeyMint has started. Do not manually restart `vendor.keymint-qti` in the same
  boot session unless you restore the A14 props (`resetprop`).

## Reboot back to Android

From OrangeFox choose **Reboot → System**, or `adb reboot`. Since `boot`/`system`
are untouched and userdata is intact, stock Android 14 should boot normally.
If it keeps returning to recovery, clear the `misc` BCB as above.

## Rollback to stock recovery

Matching stock 35-4-1 recovery image (`stock/recovery.img` from the firmware
package; SHA-256
`aae4779384a1ca91931f1dfb3deccec451e3b04d6290aabde2b67ee4c59470a5`):

```bash
adb reboot bootloader
fastboot flash recovery_b stock/recovery.img
fastboot reboot
```

## Backups and restore notes

- TWRP backup of `data` excludes sensitive/fbe key material per OrangeFox's
  standard exclusions; a backup requires decrypted `/data` (which this recovery
  now does).
- The recovery does not ship an installer ZIP; it is a raw `recovery_b` image.
  Do not flash the upstream OrangeFox installer ZIP afterward — it contains the
  unported 35-14/35-5 recovery image and would replace this one.
- For a full stock restore, flash stock `boot`, `init_boot`, `vendor_boot`,
  `dtbo`, `vbmeta`/`vbmeta_system`, `super`/logical images and `recovery_b` from
  matching firmware; avoid mixing builds.
