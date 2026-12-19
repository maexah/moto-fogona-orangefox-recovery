# Building the fogona OrangeFox recovery

The build chain is deterministic. With the inputs below, `make build` reproduces
the exact released image SHA-256:
`a770df9b15af01c1031bdb38d9dca18b2baae9896b6b0ce866dbb5456abf49c0`.

Only free/open scripts and small helper assets are committed here. Proprietary
stock firmware binaries and the upstream OrangeFox release archive are **not**
redistributed; place them under `inputs/` as described below.

## 1. Host requirements

- Linux host (x86_64 or aarch64), Python 3.8+
- Python package `lz4` (`pip install -r requirements.txt`)
- `unzip`, `fsck.erofs` (from `erofs-utils`) or another way to extract the
  vendor_dlkm EROFS image, `cpio`, `modinfo` (kmod), `sha256sum`
- `avbtool.py` is included in `tools/avbtool.py` (from AOSP external/avb)
- For flashing: Android `platform-tools` (`adb`, `fastboot`)

```bash
git clone https://github.com/maexah/moto-fogona-orangefox-recovery.git
cd moto-fogona-orangefox-recovery
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
```

## 2. Inputs (not committed)

Create an `inputs/` directory with this exact layout:

```text
inputs/
├── ofx721/
│   └── FOGONA_WORKING_BACKUP/
│       └── recovery_WORKING.img
└── stock/
    ├── recovery.img
    ├── vendor_ramdisk_root/
    │   └── lib/modules/*.ko
    └── vendor_dlkm_root/
        └── lib/modules/*.ko
```

### 2.1 Upstream OrangeFox v7.2.1

Download the `OrangeFox.zip` asset from the upstream `fogona` release (tag
`v.7.2` / release `V.7.2.1`) at
<https://github.com/PhantomVr1133/android_device_motorola_fogona/releases>.

Expected SHA-256:
`e1118bca961d9b0986ad31fe7401bebfe4bb993fc3cc062f4a15cf2730517d8c`

Unzip it so that `inputs/ofx721/FOGONA_WORKING_BACKUP/recovery_WORKING.img`
exists. Expected inner image SHA-256:
`8f392c8b674b7f1644a6ef6828a8a5f4969a149f360d896230a89dc6576e8f36`.

### 2.2 Matching stock firmware (35-4-1)

Obtain the Motorola/Lenovo firmware package for:
**Moto G Play 2024 Cricket XT2413-1, Android 14 build
`U1TFS34.100-35-4-1`** (archive `35-4-1-cc`; do not use the newer 35-14-1-xx
firmware for this build).

Extract / copy:

1. Stock `recovery.img` → `inputs/stock/recovery.img`.
   Expected SHA-256:
   `aae4779384a1ca91931f1dfb3deccec451e3b04d6290aabde2b67ee4c59470a5`.
2. Stock `vendor_boot.img` vendor ramdisk contents to
   `inputs/stock/vendor_ramdisk_root/` such that
   `inputs/stock/vendor_ramdisk_root/lib/modules/*.ko` contains the 35-4-1
   modules (including `qrng_dlkm.ko`).
   You can unpack the vendor ramdisk with `scripts/unpack_ramdisk.py` followed
   by `cpio -idmv` (the vendor ramdisk is the 3rd-stage ramdisk in `vendor_boot`
   v4; its extracted tree contains `lib/modules/`).
3. Stock `vendor_dlkm_a.img` (from the super/lp images in the firmware zip,
   EROFS) extracted with `fsck.erofs --extract=<dir> vendor_dlkm_a.img`, then
   copy its `lib/modules` directory to
   `inputs/stock/vendor_dlkm_root/lib/modules/`. This supplies the 6 extras
   (`chipone_tddi_v2_mmi.ko`, `ilitek_v3_mmi.ko`, `ldo_vibrator_mmi.ko`,
   `nova_0flash_mmi.ko`, `q6_pdr_dlkm.ko`, `sensors_class.ko`).

Sanity checks used by the build:

- All 242 modules in the upstream OrangeFox ramdisk must have a same-named stock
  35-4-1 source in `vendor_ramdisk_root` or `vendor_dlkm_root`.
- Module vermagic must be `5.15.123-00163-g7e5e16894ceb` or `...-ab`
  (27 / 215 split), and no module may contain `5.15.185-` strings.
- `qrng_dlkm.ko` from stock must be present at
  `inputs/stock/vendor_ramdisk_root/lib/modules/qrng_dlkm.ko` (if your
  `vendor_boot` extraction does not list it, copy it from the extracted
  `vendor_dlkm_root/lib/modules/` into that path).

## 3. Committed assets

| Asset | Purpose |
|---|---|
| `assets/merged_ofx_policy.bin` | Compiled merged SELinux policy (stock 35-4-1 CIL + OrangeFox permissive domains; 2,308,441 B) |
| `assets/custom_ofx.cil` | Source additions compiled into the merged policy |
| `assets/vndk33/*.so` (5 files) | VNDK 33 libs required by vendor QTI HALs (`keymint-V2-ndk`, `secureclock-V1-ndk`, `sharedsecret-V1-ndk`, `libdmabufheap.so`, `libion.so`) |
| `assets/libvintf.so` | Stock 35-4-1 `libvintf.so` (fixes keystore2 VINTF crash) |
| `assets/system_vintf/` | Stock 35-4-1 `/system/etc/vintf` manifest fragments and compatibility matrices |
| `assets/fstab.qcom` | Stock 35-4-1 `/vendor/etc/fstab.qcom` (baked as fallback `/etc/additional.fstab` and used at runtime to replace `/etc/additional.fstab` + `/etc/recovery.fstab`) |
| `assets/keystore2_unpacked` | OrangeFox's keystore2 unpacked from UPX (same binary, SHA-256 `e07e6c82...`) |
| `assets/foxkeyring` | 312-byte static AArch64 ELF adding the `fscrypt` keyring; regenerate with `python3 tools/make_foxkeyring.py` |
| `tools/avbtool.py` | AOSP avbtool for the AVB hash footer |
| `assets/SHA256SUMS` | SHA-256 checksums for all committed `assets/` files |
| `scripts/build_*.py` | Deterministic repack builders |

`assets/foxkeyring` is generated from `tools/make_foxkeyring.py`; `make build`
regenerates it and checks reproducibility.

## 4. Build

```bash
make build
```

The chain runs:

1. `scripts/build_port.py` — module-matched base port from upstream OrangeFox
   image (replaces all 242 modules with stock 35-4-1 modules, updates manifests,
   repacks LZ4-legacy ramdisk and AVB footer) → `out/OrangeFox-R12.0_0-Unofficial-fogona-3541-port.img`
2. `scripts/build_fixed.py` — merges in the compiled SELinux policy and 5 VNDK
   libs → `out/test-merged-libs.img`
3. `scripts/build_fixed2.py` — swaps in unpacked keystore2 →
   `out/test-merged-libs-k2unpacked.img`
4. `scripts/build_fixed3.py` — swaps in stock `libvintf.so` →
   `out/test-merged-libs-k2-vintf.img`
5. `scripts/build_final.py` — bakes all final decrypt/startup/USB/storage fixes:
   stock `/system/etc/vintf`, `qrng_dlkm.ko` + insmod, ueventd rules,
   `foxkeyring`, `prop.default` A14 props, `keystore2.rc`, `init.rc` configfs
   `mtp,adb`, `recovery.fstab` datamedia fix, `prepdecrypt.sh` FIFO startup/
   mounts/perms/fstab replacement/keystore2 readiness wait →
   `out/OrangeFox-R12.0_0-Unofficial-fogona-3541-decrypt.img`

Expected intermediate/final SHA-256 hashes (verified reproducible):

```text
8057394e7bb570df767c2f82e322d1e9e290adab3ec5a2668eb60acb373f4539  out/OrangeFox-R12.0_0-Unofficial-fogona-3541-port.img
bb35d980ece5fcd987d4cc32d8bb85198bfde7113ee16be86b4691f8ee554492  out/test-merged-libs.img
362c54dbf01375108957faadb55e88cc85e69953b2d3cb8f7fa0bd13e5dc1434  out/test-merged-libs-k2unpacked.img
4044f63848acbba0aaa1bd2be0ab3d83a9426f56239734280496bb8867b4b  out/test-merged-libs-k2-vintf.img
a770df9b15af01c1031bdb38d9dca18b2baae9896b6b0ce866dbb5456abf49c0  out/OrangeFox-R12.0_0-Unofficial-fogona-3541-decrypt.img
```

`make verify` prints the final image hash.

Notes:

- `build_port.py` runs `modinfo` on the stock module sources to validate
  vermagic. `modinfo` is in `kmod`.
- The target image is 104,857,600 bytes (100 MiB). GitHub's repository file
  limit is 100 MB, so the prebuilt image is distributed as a release asset
  rather than committed to git; the source build reproduces it.
- Pre-existing upstream manifest mismatch for `./twres/pages/settings.xml` is
  ignored by the scripts (it exists in the upstream OrangeFox ramdisk).

## 5. Flash and verify

See [`FLASHING-AND-RECOVERY.md`](FLASHING-AND-RECOVERY.md). Short version:

```bash
fastboot flash recovery_b out/OrangeFox-R12.0_0-Unofficial-fogona-3541-decrypt.img
fastboot reboot recovery
```

Then confirm with:

```bash
adb devices                              # recovery
adb shell 'mount | grep "dm-12.* /data "' # decrypted /data
adb shell 'ls /sdcard'                   # plaintext internal storage
adb shell 'getprop sys.usb.config'       # mtp,adb after UI initializes MTP
```
