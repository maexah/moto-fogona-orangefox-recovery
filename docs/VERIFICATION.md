# Verification log (cold boot, 2026-12-18)

Device: Moto G Play 2024 `fogona` XT2413-1 (Cricket), stock Android 14
`U1TFS34.100-35-4-1`, kernel 5.15.123, unlocked, active slot `_b`.
Image flashed: `OrangeFox-R12.0_0-Unofficial-fogona-3541-decrypt.img`
(SHA-256 `a770df9b15af01c1031bdb38d9dca18b2baae9896b6b0ce866dbb5456abf49c0`).

Device serial redacted. Commands were run from a Linux host against recovery
ADB.

## 1. Cold boot to ADB

- Flashed `recovery_b`, rebooted to recovery via `fastboot reboot recovery`.
- ADB reached `recovery` state ~25–28 s after reboot (prepdecrypt FIFO wait +
  TWRP startup).

## 2. Decryption and storage

`/tmp/recovery.log` excerpts:

```text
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

```text
/dev/block/dm-12 on /data type f2fs (rw,lazytime,seclabel,nosuid,nodev,noatime,...,inlinecrypt,...,checkpoint=disable:0,...)
/dev/block/dm-12 on /sdcard type f2fs (rw,lazytime,seclabel,nosuid,nodev,noatime,...,inlinecrypt,...,checkpoint=disable:0,...)
/dev/block/sde9 on /metadata type f2fs ...
/dev/block/sdf13 on /vendor/firmware_mnt type ext4 (ro,seclabel,nosuid,nodev,...)
/dev/block/sde2 on /mnt/vendor/persist type ext4 (rw,seclabel,nosuid,nodev,...)
/dev/block/dm-4 on /vendor type erofs (ro,...)
```

`/sdcard` and `/data/media/0` listings (plaintext):

```text
.transforms  Alarms  Android  Audiobooks  DCIM  Documents  Download
Movies  Music  Notifications  Pictures  Podcasts
```

`/data/system` sample (plaintext):

```text
appops
appops.xml
appops_accesses.xml
appusagestats
att_prefs.xml
battery-history
battery-usage-stats
batterystats-daily.xml
batterystats.bin
cachequota.xml
```

FBE key state: `/proc/keys` showed the `fscrypt` keyring with four
`fscrypt-provisioning` entries whose refs match policy identifiers read by
`fscryptpolicyget`:

```text
/data/misc           63c38fddc9cffc8746d57a9a85f2c7c2  (system DE key)
/data/system_de/0    968c1abfab823670318fdec9d398b1af  (user 0 DE key)
/data/system_ce/0    8906d2abb1f93729a40a0d3d11196bd6  (user 0 CE key)
/data/media/0        8906d2abb1f93729a40a0d3d11196bd6  (user 0 CE key)
```

## 3. ADB / MTP stability

After UI/MTP initialization:

```text
host lsusb:
Bus 003 Device ...: ID 18d1:4ee2 Google Inc. Nexus/Pixel Device (MTP + debug)

device props:
sys.usb.config=mtp,adb
sys.usb.state=mtp,adb
sys.usb.ffs.ready=1
sys.usb.ffs.mtp.ready=1
sys.usb.controller=4e00000.dwc3

/config/usb_gadget/g1/configs/b.1/:
f1 -> ../../../../usb_gadget/g1/functions/ffs.mtp
f2 -> ../../../../usb_gadget/g1/functions/ffs.adb

/config/usb_gadget/g1/UDC:
4e00000.dwc3
```

Host polling every 3 s for 60 s after the MTP switch-over showed
`adb get-state = recovery` at every sample (no disconnects).

`keystore_cli_v2`:

```text
/system/bin/keystore_cli_v2 list
Keys:
(rc=0)
```

`keystore_cli_v2 generate --seclevel=tee` / `sign-verify` / `delete` were also
verified earlier after the KeyMint/QSEECom/RNG fixes.

## 4. Device state after recovery

```text
misc first 32 bytes: 00 00 ... (00)
services:
  recovery=running
  keystore2=running
  vendor.qseecomd=running
  vendor.keymint-qti=running
  gatekeeper-1-0=running
  prepdecrypt=stopped (oneshot completed)
```

Only `recovery_b` was flashed; `boot`, `system`, `vendor`, `init_boot`,
`vendor_boot`, `dtbo`, `super` and userdata were not modified/wiped by this
project. Stock recovery rollback image SHA-256:
`aae4779384a1ca91931f1dfb3deccec451e3b04d6290aabde2b67ee4c59470a5`.

## 5. Reproducible build check

Running `make build` in this repository with the documented inputs recreated
the exact chain and final SHA-256:

```text
8057394e7bb570df767c2f82e322d1e9e290adab3ec5a2668eb60acb373f4539  OrangeFox-...-port.img
bb35d980ece5fcd987d4cc32d8bb85198bfde7113ee16be86b4691f8ee554492  test-merged-libs.img
362c54dbf01375108957faadb55e88cc85e69953b2d3cb8f7fa0bd13e5dc1434  test-merged-libs-k2unpacked.img
4044f63848acbba0aaa1bd2be0ab3d83a9426f56239734280496bb8867b4b  test-merged-libs-k2-vintf.img
a770df9b15af01c1031bdb38d9dca18b2baae9896b6b0ce866dbb5456abf49c0  OrangeFox-...-decrypt.img
```
