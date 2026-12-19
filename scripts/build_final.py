#!/usr/bin/env python3
"""Build the full decrypt-fixed OrangeFox fogona image from test-merged-libs-k2-vintf.img.

Bakes:
 - stock /system/etc/vintf files (keystore2 registration)
 - qrng_dlkm.ko + insmod
 - ueventd rules for /dev/dma_heap/qcom,* and /dev/0:0:0:49476
 - foxkeyring helper (add_key keyring "fscrypt" into init session keyring)
 - prepdecrypt.sh: FIFO-synchronized startup, vendor/firmware/persist mounts,
   node permissions, ordered qseecom/keymint/gatekeeper/keystore2 start,
   swap /etc/recovery.fstab to AOSP fstab for the lazy boot HAL
 - prop.default: stock Android 14 build/security-patch props for KeyMint
 - keystore2.rc: don't auto-start keystore2 on late-init (prepdecrypt starts it)
 - init.recovery.qcom.rc: remove bogus vfat modem mount, add qrng insmod
"""
import os, sys, struct, subprocess, shutil
BASE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BASE)
sys.path.insert(0, BASE)
import build_port as bp

BASE_IMG = os.path.join(ROOT, 'out', 'test-merged-libs-k2-vintf.img')
OUT_IMG = os.path.join(ROOT, 'out', 'OrangeFox-R12.0_0-Unofficial-fogona-3541-decrypt.img')
PAGE = bp.PAGE

STOCK_VINTF = os.path.join(ROOT, 'assets', 'system_vintf')
QRNG = os.path.join(ROOT, 'inputs', 'stock', 'vendor_ramdisk_root', 'lib', 'modules', 'qrng_dlkm.ko')
FOXKEYRING = os.path.join(ROOT, 'assets', 'foxkeyring')
FSTAB_QCOM = os.path.join(ROOT, 'assets', 'fstab.qcom')

PREPDECRYPT = r'''#!/system/bin/sh

SLOT=$(getprop ro.boot.slot_suffix)
[ -z "$SLOT" ] && SLOT="_a"

# Background USB peripheral mode + UDC controller setup (hands off to OrangeFox's built-in usb.rc!)
(
    for i in $(seq 1 20); do
        for mode_file in /sys/class/udc/*/device/../mode; do
            [ -w "$mode_file" ] && echo "peripheral" > "$mode_file" 2>/dev/null
        done
        for role in /sys/class/usb_role/*/role; do
            [ -w "$role" ] && echo "device" > "$role" 2>/dev/null
        done
        UDC_DEV=$(ls /sys/class/udc/ 2>/dev/null | head -n 1)
        if [ -n "$UDC_DEV" ]; then
            setprop sys.usb.controller "$UDC_DEV"
            CUR_CFG=$(getprop sys.usb.config)
            [ -z "$CUR_CFG" ] && CUR_CFG="mtp,adb"
            setprop sys.usb.config none
            sleep 0.2
            setprop sys.usb.config "$CUR_CFG"
            break
        fi
        sleep 0.5
    done
) &

# Create the kernel "fscrypt" keyring in init's session keyring.
# TWRP/vold needs it for fscrypt-provisioning keys (FS_IOC_ADD_ENCRYPTION_KEY path).
/system/bin/foxkeyring 2>/dev/null

# Synchronization: TWRP parses /etc/recovery.fstab early, then calls Write_Fstab()
# (fopen("/etc/fstab","w")) just before Decrypt_Data().  Make /etc/fstab a FIFO so
# TWRP blocks there until vendor/KeyMint/keystore2/keyring are all ready.
rm -f /etc/fstab
mkfifo /etc/fstab

BLOCKED=0
i=0
while [ $i -lt 150 ]; do
    for p in /proc/[0-9]*; do
        [ "$(cat "$p/comm" 2>/dev/null)" = "recovery" ] || continue
        w=$(cat "$p/wchan" 2>/dev/null)
        if [ "$w" = "wait_for_partner" ]; then
            BLOCKED=1
            break
        fi
    done
    [ "$BLOCKED" = "1" ] && break
    sleep 0.2
    i=$((i+1))
done

# Make sure /vendor is mounted (TWRP normally unmounts it right before Write_Fstab).
if ! grep -q " /vendor " /proc/mounts 2>/dev/null; then
    for j in $(seq 1 20); do
        if [ -b "/dev/block/mapper/vendor${SLOT}" ] || [ -b "/dev/block/mapper/vendor_a" ]; then
            break
        fi
        sleep 0.25
    done
    if [ -b "/dev/block/mapper/vendor${SLOT}" ]; then
        mount -t erofs -o ro "/dev/block/mapper/vendor${SLOT}" /vendor 2>/dev/null || \
        mount -t ext4 -o ro "/dev/block/mapper/vendor${SLOT}" /vendor 2>/dev/null
    elif [ -b "/dev/block/mapper/vendor_a" ]; then
        mount -t erofs -o ro "/dev/block/mapper/vendor_a" /vendor 2>/dev/null || \
        mount -t ext4 -o ro "/dev/block/mapper/vendor_a" /vendor 2>/dev/null
    fi
fi

# TWRP has already parsed recovery.fstab and copied a vendor fstab into
# /etc/additional.fstab.  If /vendor was not mounted at Process_Fstab time, TWRP
# picked /first_stage_ramdisk/fstab.qcom (which has NO /data entry), so fix
# /etc/additional.fstab with the full stock fstab now (needed by Decrypt_Data).
# Also replace /etc/recovery.fstab with this standard AOSP fstab: the lazy boot
# HAL (android.hardware.boot@1.2-service, started by cp_needsCheckpoint during
# fs_mgr_do_mount) reads the default fstab through libfs_mgr, which cannot parse
# OrangeFox's 4-field recovery.fstab.
if [ -f /vendor/etc/fstab.qcom ]; then
    cp /vendor/etc/fstab.qcom /etc/additional.fstab
    chmod 600 /etc/additional.fstab
    cp /vendor/etc/fstab.qcom /etc/recovery.fstab
    chmod 644 /etc/recovery.fstab
elif [ -f /etc/additional.fstab ]; then
    cp /etc/additional.fstab /etc/recovery.fstab
    chmod 644 /etc/recovery.fstab
fi

# Mount firmware (TEE/TA firmware path) and persist.
if [ -d /vendor/firmware_mnt ] && ! grep -q " /vendor/firmware_mnt " /proc/mounts 2>/dev/null; then
    MODEM="/dev/block/bootdevice/by-name/modem${SLOT}"
    [ -b "$MODEM" ] || MODEM="/dev/block/bootdevice/by-name/modem_a"
    [ -b "$MODEM" ] && mount -t ext4 -o ro,nosuid,nodev "$MODEM" /vendor/firmware_mnt 2>/dev/null
fi
mkdir -p /mnt/vendor/persist
if ! grep -q " /mnt/vendor/persist " /proc/mounts 2>/dev/null; then
    mount -t ext4 -o rw,nosuid,nodev /dev/block/bootdevice/by-name/persist /mnt/vendor/persist 2>/dev/null
fi

# Device node permissions (stock vendor ueventd rules, applied before qseecomd starts).
for f in /dev/dma_heap/qcom,*; do
    if [ -e "$f" ]; then
        chown system:system "$f" 2>/dev/null
        chmod 0444 "$f" 2>/dev/null
    fi
done
chown system:system /dev/0:0:0:49476 2>/dev/null
chmod 0600 /dev/0:0:0:49476 2>/dev/null
chmod 0666 /dev/qseecom /dev/smcinvoke 2>/dev/null

# Start vendor secure services in order. keystore2 is disabled in its rc and started here.
start vendor.qseecomd
for i in $(seq 1 20); do [ "$(getprop init.svc.vendor.qseecomd)" = "running" ] && break; sleep 0.25; done
sleep 1
start vendor.keymint-qti
for i in $(seq 1 20); do [ "$(getprop init.svc.vendor.keymint-qti)" = "running" ] && break; sleep 0.25; done
sleep 3
start gatekeeper-1-0
for i in $(seq 1 20); do [ "$(getprop init.svc.gatekeeper-1-0)" = "running" ] && break; sleep 0.25; done
sleep 1
start keystore2
for i in $(seq 1 40); do [ "$(getprop init.svc.keystore2)" = "running" ] && break; sleep 0.25; done
# Wait until keystore2 has actually registered with servicemanager (can take ~3s+)
KEY_OK=0
for i in $(seq 1 80); do
    if /system/bin/keystore_cli_v2 list >/dev/null 2>&1; then
        KEY_OK=1
        break
    fi
    sleep 0.25
done
sleep 0.3

setprop vendor.gatekeeper.is_security_level_spu 0
setprop crypto.ready 1

# Unblock TWRP's Write_Fstab() now that decrypt prerequisites are ready.
if [ "$BLOCKED" = "1" ] && [ -p /etc/fstab ]; then
    cat /etc/fstab > /tmp/fstab.real
    rm -f /etc/fstab
    mv /tmp/fstab.real /etc/fstab
    chmod 644 /etc/fstab
else
    rm -f /etc/fstab
fi
'''


def build_entry_new(name, data, mode, uid=0, gid=0, ino=900000):
    fields = [ino, mode, uid, gid, 1, 0, len(data), 0, 0, 0, 0, len(name) + 1, 0]
    hdr = b'070701' + b''.join(f'{v:08x}'.encode() for v in fields)
    nb = name.encode() + b'\0'
    out = bytearray(hdr + nb)
    out += b'\0' * ((-len(out)) % 4)
    out += data
    out += b'\0' * ((-len(out)) % 4)
    return bytes(out)


def patch_prop(text):
    vals = {
        'ro.build.version.release': '14',
        'ro.build.version.release_or_codename': '14',
        'ro.build.version.sdk': '34',
        'ro.build.version.security_patch': '2024-10-01',
        'ro.system.build.version.release': '14',
        'ro.system.build.version.release_or_codename': '14',
        'ro.system.build.version.sdk': '34',
        'ro.product.build.version.release': '14',
        'ro.product.build.version.release_or_codename': '14',
        'ro.product.build.version.sdk': '34',
        'ro.vendor.build.version.release': '13',
        'ro.vendor.build.version.release_or_codename': '13',
        'ro.vendor.build.version.sdk': '33',
        'ro.vendor.build.security_patch': '2024-10-01',
        'ro.vendor.build.fingerprint': 'motorola/fogona/fogona:13/U1TFS34.100-35-4-1/21139:user/release-keys',
        'ro.build.fingerprint': 'motorola/fogona/fogona:13/U1TFS34.100-35-4-1/21139:user/release-keys',
    }
    out = []
    seen = set()
    for line in text.splitlines():
        k, sep, v = line.partition('=')
        if sep and k in vals:
            out.append(f'{k}={vals[k]}')
            seen.add(k)
        else:
            out.append(line)
    for k, v in vals.items():
        if k not in seen:
            out.append(f'{k}={v}')
    return '\n'.join(out) + '\n'


def main():
    final = open(BASE_IMG, 'rb').read()
    rsz = struct.unpack_from('<I', final, 12)[0]
    cpio, used = bp.lz4_legacy_decompress(final[PAGE:PAGE + rsz])
    assert used == rsz
    entries, trail_off, trailer_tail = bp.parse_cpio(cpio)
    by = {e['name']: e for e in entries}
    print('base ramdisk', rsz, 'entries', len(entries))

    replaces = {}   # existing entry name -> new data
    adds = {}       # new cpio name -> (data, mode)

    # --- prop.default ---
    replaces['prop.default'] = patch_prop(by['prop.default']['data'].decode()).encode()

    # --- keystore2.rc ---
    replaces['system/etc/init/keystore2.rc'] = (
        "# Started on demand by prepdecrypt after /vendor, KeyMint and Gatekeeper are ready.\n"
        "service keystore2 /system/bin/keystore2 /tmp/misc/keystore\n"
        "    class early_hal\n"
        "    user root\n"
        "    group keystore readproc log\n"
        "    writepid /dev/cpuset/foreground/tasks\n"
        "    seclabel u:r:recovery:s0\n"
        "    disabled\n"
    ).encode()

    # --- init.recovery.qcom.rc ---
    rc = by['init.recovery.qcom.rc']['data'].decode()
    old_mount = '    mount vfat /dev/block/bootdevice/by-name/modem_a /vendor/firmware_mnt ro shortname=lower,uid=1000,gid=1000,dmask=227,fmask=337,context=u:object_r:firmware_file:s0\n'
    assert old_mount in rc
    rc = rc.replace(old_mount, '    # firmware_mnt (ext4, active slot) is mounted by prepdecrypt after /vendor is mounted\n')
    old_smc = '    insmod /lib/modules/smcinvoke_dlkm.ko\n'
    assert old_smc in rc and 'qrng_dlkm' not in rc
    rc = rc.replace(old_smc, old_smc + '    insmod /lib/modules/qrng_dlkm.ko\n')
    replaces['init.recovery.qcom.rc'] = rc.encode()

    # --- prepdecrypt.sh ---
    replaces['system/bin/prepdecrypt.sh'] = PREPDECRYPT.encode()

    # --- init.rc: add configfs MTP+ADB gadget support (TWRP Enable_MTP switches to mtp,adb) ---
    irc = by['system/etc/init/hw/init.rc']['data'].decode()
    old_fn = '    mkdir /config/usb_gadget/g1/functions/ffs.fastboot\n'
    assert old_fn in irc and 'ffs.mtp' not in irc
    irc = irc.replace(old_fn, old_fn + '    mkdir /config/usb_gadget/g1/functions/ffs.mtp\n')
    old_mnt = '    mount functionfs fastboot /dev/usb-ffs/fastboot rmode=0770,fmode=0660,uid=1000,gid=1000\n'
    assert old_mnt in irc
    irc = irc.replace(old_mnt, old_mnt +
        '    mkdir /dev/usb-ffs/mtp 0770 shell shell\n'
        '    mount functionfs mtp /dev/usb-ffs/mtp rmode=0770,fmode=0660,uid=2000,gid=2000\n')
    old_rm = '    rm /config/usb_gadget/g1/configs/b.1/f1\n    setprop sys.usb.state ${sys.usb.config}\n'
    assert old_rm in irc
    irc = irc.replace(old_rm, '    rm /config/usb_gadget/g1/configs/b.1/f1\n    rm /config/usb_gadget/g1/configs/b.1/f2\n    setprop sys.usb.state ${sys.usb.config}\n', 1)
    old_adb_trig = 'on property:sys.usb.config=adb\n    start adbd\n'
    assert old_adb_trig in irc
    irc = irc.replace(old_adb_trig, old_adb_trig +
        '\non property:sys.usb.config=mtp,adb\n    start adbd\n')
    mtp_block = (
        '\non property:sys.usb.config=mtp,adb && property:sys.usb.ffs.ready=1 && property:sys.usb.ffs.mtp.ready=1 && property:sys.usb.configfs=1\n'
        '    write /config/usb_gadget/g1/idProduct 0x4EE2\n'
        '    write /config/usb_gadget/g1/configs/b.1/strings/0x409/configuration "mtp_adb"\n'
        '    rm /config/usb_gadget/g1/configs/b.1/f1\n'
        '    rm /config/usb_gadget/g1/configs/b.1/f2\n'
        '    symlink /config/usb_gadget/g1/functions/ffs.mtp /config/usb_gadget/g1/configs/b.1/f1\n'
        '    symlink /config/usb_gadget/g1/functions/ffs.adb /config/usb_gadget/g1/configs/b.1/f2\n'
        '    write /config/usb_gadget/g1/UDC ${sys.usb.controller}\n'
        '    setprop sys.usb.state ${sys.usb.config}\n'
    )
    marker = '    write /config/usb_gadget/g1/UDC ${sys.usb.controller}\n    setprop sys.usb.state ${sys.usb.config}\n'
    # append at end of file (after all property triggers)
    irc = irc + mtp_block
    replaces['system/etc/init/hw/init.rc'] = irc.encode()

    # --- recovery.fstab: drop bogus /sdcard microSD entry so TWRP uses data/media emulation ---
    rf_lines = by['system/etc/recovery.fstab']['data'].decode().splitlines()
    out_rf = []
    removed = False
    for line in rf_lines:
        if line.startswith('/sdcard ') and 'mmcblk1p1' in line:
            out_rf.append('# /sdcard removed: TWRP datamedia internal storage is /data/media/0')
            removed = True
        else:
            out_rf.append(line)
    assert removed
    replaces['system/etc/recovery.fstab'] = ('\n'.join(out_rf) + '\n').encode()

    # --- ueventd.rc ---
    ue = by['system/etc/ueventd.rc']['data'].decode()
    anchor = '/dev/dma_heap/system-secure        0444   system     system\n'
    assert anchor in ue and '/dev/0:0:0:49476' not in ue
    ue = ue.replace(anchor, anchor + '/dev/dma_heap/qcom,*            0444   system     system\n/dev/0:0:0:49476                0600   system     system\n')
    replaces['system/etc/ueventd.rc'] = ue.encode()

    # --- stock system VINTF files ---
    for root, dirs, files in os.walk(STOCK_VINTF):
        for fn in files:
            src = os.path.join(root, fn)
            rel = os.path.relpath(src, STOCK_VINTF)
            cp = 'system/etc/vintf/' + rel.replace(os.sep, '/')
            data = open(src, 'rb').read()
            if cp in by:
                replaces[cp] = data
            else:
                adds[cp] = (data, 0o100644)

    # --- additional.fstab fallback (same as /vendor/etc/fstab.qcom) ---
    adds['system/etc/additional.fstab'] = (open(FSTAB_QCOM, 'rb').read(), 0o100644)

    # --- foxkeyring helper ---
    adds['system/bin/foxkeyring'] = (open(FOXKEYRING, 'rb').read(), 0o100755)

    # --- qrng_dlkm.ko ---
    qrng = open(QRNG, 'rb').read()
    adds['lib/modules/qrng_dlkm.ko'] = (qrng, 0o100644)

    # sanity: ensure replaces keys exist
    for k in replaces:
        assert k in by, k

    # --- manifest ---
    man = by['ramdisk-files.sha256sum']['data'].decode().splitlines()
    man_map = {}
    order = []
    for line in man:
        h, sep, p = line.partition('  ')
        if sep:
            man_map[p] = h
            order.append(p)
        else:
            order.append(None)
    out_lines = []
    for i, line in enumerate(man):
        h, sep, p = line.partition('  ')
        if not sep:
            out_lines.append(line)
            continue
        rel = p[2:] if p.startswith('./') else p
        if rel in replaces:
            nh = bp.sha256(replaces[rel])
        elif rel in adds:
            nh = bp.sha256(adds[rel][0])
        else:
            out_lines.append(line)
            continue
        out_lines.append(f'{nh}  {p}')
    existing_paths = set(man_map.keys())
    for cp, (data, mode) in sorted(adds.items()):
        p = './' + cp
        if p not in existing_paths:
            out_lines.append(f'{bp.sha256(data)}  {p}')
    new_man = ('\n'.join(out_lines) + '\n').encode()

    # --- build cpio ---
    chunks = []
    for e in entries:
        n = e['name']
        if n == 'ramdisk-files.sha256sum':
            chunks.append(bp.build_entry(e, new_man))
        elif n in replaces:
            chunks.append(bp.build_entry(e, replaces[n]))
        else:
            chunks.append(e['raw'])
    ino = 900001
    for cp in sorted(adds):
        data, mode = adds[cp]
        chunks.append(build_entry_new(cp, data, mode, ino=ino))
        ino += 1
    new_cpio = b''.join(chunks) + trailer_tail
    new_rd, blocks = bp.lz4_legacy_compress(new_cpio)
    print('ramdisk', rsz, '->', len(new_rd), 'headroom', bp.MAX_RAMDISK - len(new_rd))
    assert len(new_rd) <= bp.MAX_RAMDISK
    rt, u = bp.lz4_legacy_decompress(new_rd)
    assert rt == new_cpio and u == len(new_rd)

    header = bytearray(final[:PAGE])
    struct.pack_into('<I', header, 12, len(new_rd))
    vboff = ((PAGE + len(new_rd) + PAGE - 1) // PAGE) * PAGE + PAGE
    pre = bytearray(header) + new_rd + b'\0' * (vboff - PAGE - len(new_rd))
    open(OUT_IMG, 'wb').write(pre)
    r = subprocess.run([sys.executable, bp.AVBTOOL, 'add_hash_footer', '--image', OUT_IMG,
                        '--partition_size', str(bp.PART_SIZE), '--partition_name', 'recovery',
                        '--hash_algorithm', 'sha256', '--salt', bp.SALT, '--algorithm', 'NONE'],
                       capture_output=True, text=True)
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert os.path.getsize(OUT_IMG) == bp.PART_SIZE

    # --- verify round-trip ---
    fin = open(OUT_IMG, 'rb').read()
    _, rsz2, _, rd2 = bp.read_image(OUT_IMG)
    assert rsz2 == len(new_rd) and rd2 == new_rd
    c2, _ = bp.lz4_legacy_decompress(rd2)
    e2, _, _ = bp.parse_cpio(c2)
    d2 = {e['name']: e['data'] for e in e2}
    for k, v in replaces.items():
        assert d2[k] == v, k
    for k, (v, mode) in adds.items():
        assert d2[k] == v, k
    # manifest self-check for every line
    bad = 0
    for line in d2['ramdisk-files.sha256sum'].decode().splitlines():
        h, sep, p = line.partition('  ')
        if not sep:
            continue
        rel = p[2:] if p.startswith('./') else p
        if rel in d2 and bp.sha256(d2[rel]) != h:
            print('manifest mismatch', p); bad += 1
    print('manifest mismatches:', bad)
    print('replaced:', sorted(replaces))
    print('added:', sorted(adds))
    print('FINAL', OUT_IMG, 'size', len(fin), 'sha256', bp.sha256(fin), 'ramdisk', len(new_rd))
    print('VALIDATION PASS')


if __name__ == '__main__':
    main()
