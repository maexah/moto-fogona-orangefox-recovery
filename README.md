# moto-fogona-orangefox-recovery

Working **OrangeFox R12.0_0 Unofficial** (`fox_12.1`, release v7.2 / V.7.2.1)
custom recovery port for the **Motorola Moto G Play 2024** (`fogona`, Cricket
`XT2413-1`) on stock Android 14 build **`U1TFS34.100-35-4-1`**, with full
metadata + FBE decryption, internal storage, ADB and MTP.

**Status: cold-boot verified on the spare test unit (2026-12-18).** See
[`docs/TECHNICAL-WRITEUP.md`](docs/TECHNICAL-WRITEUP.md),
[`docs/VERIFICATION.md`](docs/VERIFICATION.md), and
[`docs/DEBUGGING-JOURNAL.md`](docs/DEBUGGING-JOURNAL.md).
[Latest release](https://github.com/maexah/moto-fogona-orangefox-recovery/releases/latest)
(prebuilt flashable image attached as a release asset — source build reproduces
the same SHA-256).

> **Companion project:** bootloader unlock for this device lives at
> [maexah/moto-abl-bufswap-unlock](https://github.com/maexah/moto-abl-bufswap-unlock).
> Unlock the bootloader first; this recovery is flashed to `recovery_b` and does
> not modify `boot`, `system`, `vendor`, `super` or userdata.

> **Warning:** Built and verified only for `fogona` XT2413-1 on Android 14
> `U1TFS34.100-35-4-1` / kernel 5.15.123. Other firmware builds have different
> kernel module vermagic, KeyMint blobs/VINTF, vendor fstab, etc. Do not flash
> this image on another build or model without re-porting/re-verifying. Keep the
> matching stock `recovery.img` for rollback. See
> [`docs/FLASHING-AND-RECOVERY.md`](docs/FLASHING-AND-RECOVERY.md).

---

## What works

Verified on cold boot in OrangeFox recovery:

- OrangeFox UI (720×1600 DRM), touch/navigation (Chipone panel), ADB, USB.
- **`/data` decryption:**
  - metadata encryption (`dm-default-key`, `aes-256-xts:wrappedkey_v0`) via
    KeyMint TEE -> `/dev/block/dm-12`;
  - FBE DE keys + user 0 CE decryption with default password (`!`);
  - `Successfully decrypted metadata encrypted data partition...`,
    `User 0 Decrypted Successfully!`, `Data successfully decrypted`,
    `Successfully decrypted with default password.`
- **Internal storage:** `/sdcard` bind-mounted to `/data/media/0`, showing
  plaintext `Alarms`, `Android`, `DCIM`, `Download`, `Pictures`, etc.
- **ADB stays connected** after MTP enables (USB gadget `mtp,adb` / `18d1:4ee2`).
- **MTP** server runs and exports `/data/media/0`.
- **KeyMint/keystore2:** `keystore_cli_v2 generate/sign-verify/delete/list` work.
- Only `recovery_b` modified; stock Android still boots with userdata intact
  (`misc` BCB zero; normal reboot goes to Android).

## Final image

- File: `OrangeFox-R12.0_0-Unofficial-fogona-3541-decrypt.img`
- Size: `104,857,600` bytes (100 MiB partition)
- SHA-256:
  `a770df9b15af01c1031bdb38d9dca18b2baae9896b6b0ce866dbb5456abf49c0`
- Ramdisk: `31,188,196` bytes (LZ4 legacy), header v4, `kernel_size=0`,
  `signature_size=4096`, AVB hash footer (`algorithm NONE`, unlocked bootloader).
- Distribution: attached to the GitHub release (the raw image is 100 MiB, over
  GitHub's 100 MB git file limit). Local build with `make build` reproduces the
  exact same SHA-256.

## Quick install

Prerequisite: unlocked bootloader (see companion unlock repo) and active slot
`b` (if slot `a`, use `recovery_a`). Verify SHA-256 first.

```bash
fastboot flash recovery_b OrangeFox-R12.0_0-Unofficial-fogona-3541-decrypt.img
fastboot reboot recovery
```

Do **not** use `fastboot boot <image>`: kernel-less recovery layout fails with
ABL `No valid operating system could be found`. Full instructions, BCB (`misc`)
handling, rollback and checks:
[`docs/FLASHING-AND-RECOVERY.md`](docs/FLASHING-AND-RECOVERY.md).

## Why this port needed work

Upstream OrangeFox v7.2.1 targets 35-14-1-xx (modules vermagic 5.15.185) while
this phone runs kernel 5.15.123, and the stock Android 14 encryption stack needs
several recovery-side fixes. Summary of everything baked into the final image:

1. **242 stock 35-4-1 kernel modules** (236 from `vendor_boot` + 6 from
   `vendor_dlkm`) matched to kernel `5.15.123-00163-g7e5e16894ceb[-ab]`; plus
   `qrng_dlkm.ko` loaded by init.
2. **Merged SELinux policy:** stock 35-4-1 platform/vendor CIL + OrangeFox
   permissive domains (`ueventd recovery su postinstall adbd logd init fastbootd
   vendor_init`) + OrangeFox-only types (`assets/custom_ofx.cil`,
   `assets/merged_ofx_policy.bin`, 2,308,441 B).
3. **5 VNDK 33 libs** from stock `com.android.vndk.v33.apex` for vendor
   keymint/secureclock/sharedsecret/dmabufheap/ion.
4. **Stock `libvintf.so` + stock `/system/etc/vintf`** so keystore2 registers
   with VINTF; unpacked keystore2 copy.
5. **Correct stock A14 props** in `prop.default` (release 14, sdk 34, security
   patch + vendor patch 2024-10-01, fingerprint) so KeyMint key upgrade passes.
6. **KeyMint TEE fixes:** ueventd rules + runtime permissions for
   `/dev/dma_heap/qcom,*` (`0444 system:system`) and UFS RPMB node
   `/dev/0:0:0:49476` (`0600 system:system`), and `insmod qrng_dlkm.ko`.
   Without these, qseecomd's RPMB/GPT/SSD/etc. listeners failed with DMA-BUF
   EACCES and KeyMint returned `-49 SECURE_HW_COMMUNICATION_FAILED` (and `-8` on
   metadata keys).
7. **Startup synchronization (`prepdecrypt.sh`)**:
   - creates `/etc/fstab` FIFO so TWRP's `Write_Fstab()` blocks before
     `Decrypt_Data()`; detects `recovery` blocked in `wait_for_partner`;
   - creates session keyring `fscrypt` via `foxkeyring` (`add_key("keyring",
     "fscrypt", ...)`) so vold's fscrypt-provisioning keys install;
   - mounts `/vendor`, active-slot `firmware_mnt` (ext4 `modem_b`; upstream
     wrongly tried vfat `modem_a`), `/mnt/vendor/persist`;
   - overwrites `/etc/additional.fstab` and `/etc/recovery.fstab` with stock
     `/vendor/etc/fstab.qcom` (fixes TWRP picking `/first_stage_ramdisk/fstab.qcom`
     which lacks `/data`, and gives libfs_mgr a parseable fstab so the lazy boot
     HAL `IBootControl` registers instead of blocking `cp_needsCheckpoint()`
     forever);
   - starts `vendor.qseecomd` → `vendor.keymint-qti` → `gatekeeper-1-0` →
     `keystore2` (removed from late-init autostart), waits for `keystore2` via
     `keystore_cli_v2 list`, then releases the FIFO.
8. **USB configfs `mtp,adb` support in `init.rc`** (`ffs.mtp` function/mount,
   trigger binding `ffs.mtp` + `ffs.adb` to UDC). Without it, TWRP's
   `Enable_MTP()` unbound UDC and ADB never came back.
9. **Removed bogus `/sdcard` microSD entry** from `recovery.fstab` to enable
   TWRP datamedia (`/data/media/0` → `/sdcard`), keep `/data` mounted (so FBE
   keys aren't dropped on unmount), and make internal storage plaintext.

Full details, root-cause evidence, and file-by-file change list:
[`docs/TECHNICAL-WRITEUP.md`](docs/TECHNICAL-WRITEUP.md).

## Repository layout

```text
.
├── README.md
├── LICENSE                       # GPL-3.0 (see docs/CREDITS-AND-LICENSES.md)
├── CHANGELOG.md
├── Makefile                      # make build / verify / clean
├── requirements.txt              # lz4
├── assets/
│   ├── merged_ofx_policy.bin     # compiled merged SELinux policy
│   ├── custom_ofx.cil            # OrangeFox permissive domains + types
│   ├── vndk33/                   # 5 VNDK 33 libs
│   ├── libvintf.so               # stock 35-4-1 libvintf
│   ├── system_vintf/             # stock 35-4-1 /system/etc/vintf files
│   ├── fstab.qcom                # stock 35-4-1 /vendor/etc/fstab.qcom
│   ├── keystore2_unpacked        # unpacked OrangeFox keystore2
│   └── foxkeyring                # 312-byte static AArch64 helper
├── tools/
│   ├── avbtool.py                # AOSP avbtool
│   └── make_foxkeyring.py        # generator for assets/foxkeyring
├── scripts/
│   ├── build_port.py             # stage 1: stock module-matched port
│   ├── build_fixed.py            # stage 2: policy + VNDK libs
│   ├── build_fixed2.py           # stage 3: unpacked keystore2
│   ├── build_fixed3.py           # stage 4: stock libvintf
│   ├── build_final.py            # stage 5: final decrypt/USB/storage fixes
│   └── unpack_ramdisk.py         # helper to unpack boot/vendor_boot images
├── docs/
│   ├── TECHNICAL-WRITEUP.md      # root causes + file-by-file changes + evidence
│   ├── BUILD.md                  # inputs, deterministic build, expected hashes
│   ├── FLASHING-AND-RECOVERY.md  # install, checks, BCB, rollback, caveats
│   ├── DEBUGGING-JOURNAL.md      # sanitized investigation timeline
│   ├── VERIFICATION.md           # cold-boot verification outputs
│   └── CREDITS-AND-LICENSES.md   # upstream credits / licensing notes
├── inputs/                       # gitignored: stock firmware + upstream OrangeFox
└── out/                          # gitignored: build outputs
```

## Building from source

Requires Python 3 + `lz4`, and local copies of the proprietary inputs (not
committed):

- upstream OrangeFox `v.7.2` / `V.7.2.1` `OrangeFox.zip` (extracted to
  `inputs/ofx721/.../recovery_WORKING.img`, SHA-256 `8f392c8b...`);
- matching stock 35-4-1 `recovery.img` (SHA-256 `aae47793...`), stock
  `vendor_boot` modules tree and stock `vendor_dlkm` modules tree under
  `inputs/stock/`.

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
# populate inputs/ as described in docs/BUILD.md
make build
make verify
```

See [`docs/BUILD.md`](docs/BUILD.md) for the exact input layout, module checks,
and expected intermediate/final SHA-256 values.

## Credits and links

- Upstream OrangeFox `fogona` release and device tree:
  <https://github.com/PhantomVr1133/android_device_motorola_fogona> /
  <https://github.com/PhantomVr1133/android_device_motorola_fogona/releases>
- OrangeFox Recovery: <https://github.com/OrangeFoxRecovery>
- TWRP / AOSP / Linux fscrypt / QTI vendor stack as described in the write-up.
- Bootloader unlock: <https://github.com/maexah/moto-abl-bufswap-unlock>

Licensing notes: [`docs/CREDITS-AND-LICENSES.md`](docs/CREDITS-AND-LICENSES.md).
