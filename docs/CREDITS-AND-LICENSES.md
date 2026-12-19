# Credits and licenses

This repository publishes build scripts, documentation, configuration assets and
a prebuilt recovery image derived from open-source recovery projects.

## Upstream projects

- **OrangeFox Recovery Project** (R12.0_0, fox_12.1) — GPL-3.0.
  <https://github.com/OrangeFoxRecovery>
  Upstream fogona device tree and release build by PhantomVr1133:
  <https://github.com/PhantomVr1133/android_device_motorola_fogona>
- **Team Win Recovery Project (TWRP)** — GPL-3.0 / Apache-2.0 components.
  <https://github.com/TeamWin/android_bootable_recovery>
  OrangeFox's vold/recovery source is derived from TWRP/AOSP.
- **Android Open Source Project (AOSP)** — Apache-2.0; components such as
  `libvintf`, keystore2, VNDK libraries, `avbtool`, fscrypt/fs_mgr/init pieces.
- **Linux kernel / Qualcomm vendor modules** — GPL-2.0; stock 35-4-1 modules
  (including `qrng_dlkm.ko`) are taken from the device's Motorola firmware
  package and are not redistributed in this repository.
- **Motorola stock firmware** — proprietary; not redistributed. Users must
  obtain the matching Android 14 `U1TFS34.100-35-4-1` firmware package for
  `fogona` / XT2413-1 themselves.

## License of this repository

Documentation, build scripts, and original helper assets in this repository are
licensed under **GPL-3.0** (see `LICENSE`), consistent with distributing a
modified OrangeFox recovery image. The prebuilt recovery image contains
OrangeFox/TWRP/AOSP components under their respective licenses; corresponding
source is available from the upstream repositories linked above plus the build
scripts/assets in this repository.

The 5 VNDK 33 shared libraries under `assets/vndk33/` and `assets/libvintf.so`
are unmodified AOSP binaries (Apache-2.0 / Android notices as shipped by AOSP).
The stock VINTF XML files under `assets/system_vintf/` and stock
`assets/fstab.qcom` are device configuration files from the matching Motorola
firmware package, included solely as build inputs/fallbacks for this recovery
port.

## Independent analysis during debugging

Two independent model consults (GLM and Qwen) were used as second opinions on
the KeyMint `-49`/`-8` error chain. Both converged on the QSEECom DMA-BUF heap
permissions/RPMB listener failure and the missing `qrng_dlkm.ko` as the root
cause; those fixes unblocked KeyMint TEE operations and decryption. See
`docs/DEBUGGING-JOURNAL.md`.
