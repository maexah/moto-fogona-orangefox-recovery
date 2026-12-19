#!/usr/bin/env python3
"""Build merged-policy + VNDK-libs recovery test image from the known-good port."""
import os, sys, struct, subprocess
BASE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BASE)
sys.path.insert(0, BASE)
import build_port as bp

SRC = os.path.join(ROOT, 'out', 'OrangeFox-R12.0_0-Unofficial-fogona-3541-port.img')
OUT = os.path.join(ROOT, 'out', 'test-merged-libs.img')
POLICY = os.path.join(ROOT, 'assets', 'merged_ofx_policy.bin')
VNDK = os.path.join(ROOT, 'assets', 'vndk33')
LIBS = [
    'android.hardware.security.keymint-V2-ndk.so',
    'android.hardware.security.secureclock-V1-ndk.so',
    'android.hardware.security.sharedsecret-V1-ndk.so',
    'libdmabufheap.so',
    'libion.so',
]
PAGE = 4096


def new_entry(name, data, ino):
    fields = [ino, 0o100644, 0, 0, 1, 0, len(data), 0, 0, 0, 0, len(name) + 1, 0]
    hdr = b'070701' + b''.join(f'{v:08x}'.encode() for v in fields)
    nb = name.encode() + b'\0'
    out = bytearray(hdr + nb)
    out += b'\0' * ((-len(out)) % 4)
    out += data
    out += b'\0' * ((-len(out)) % 4)
    return bytes(out)


def main():
    final = open(SRC, 'rb').read()
    rsz = struct.unpack_from('<I', final, 12)[0]
    cpio, used = bp.lz4_legacy_decompress(final[PAGE:PAGE + rsz])
    assert used == rsz
    entries, trail_off, trailer_tail = bp.parse_cpio(cpio)
    by_name = {e['name']: e for e in entries}
    new_pol = open(POLICY, 'rb').read()
    print('old sepolicy', len(by_name['sepolicy']['data']), 'new', len(new_pol), bp.sha256(new_pol)[:16])

    lib_data = {}
    for lib in LIBS:
        name = 'system/lib64/' + lib
        assert name not in by_name, 'already present: ' + name
        lib_data[name] = open(os.path.join(VNDK, lib), 'rb').read()
        assert lib_data[name][:4] == b'\x7fELF'

    txt = by_name['ramdisk-files.txt']['data'].decode().splitlines()
    for name in lib_data:
        txt.append(name)
    new_txt = ('\n'.join(txt) + '\n').encode()

    man = by_name['ramdisk-files.sha256sum']['data'].decode().splitlines()
    out_man = []
    for line in man:
        h, sep, path = line.partition('  ')
        if sep and path == './sepolicy':
            out_man.append(f'{bp.sha256(new_pol)}  {path}')
        elif sep and path == './ramdisk-files.txt':
            out_man.append(f'{bp.sha256(new_txt)}  {path}')
        else:
            out_man.append(line)
    for name, data in lib_data.items():
        out_man.append(f'{bp.sha256(data)}  ./{name}')
    new_man = ('\n'.join(out_man) + '\n').encode()

    chunks = []
    for e in entries:
        if e['name'] == 'sepolicy':
            chunks.append(bp.build_entry(e, new_pol))
        elif e['name'] == 'ramdisk-files.sha256sum':
            chunks.append(bp.build_entry(e, new_man))
        elif e['name'] == 'ramdisk-files.txt':
            chunks.append(bp.build_entry(e, new_txt))
        else:
            chunks.append(e['raw'])
    max_ino = max(e['fields'][0] for e in entries)
    for i, (name, data) in enumerate(lib_data.items()):
        chunks.append(new_entry(name, data, max_ino + 1 + i))
    new_cpio = b''.join(chunks) + trailer_tail
    new_rd, blocks = bp.lz4_legacy_compress(new_cpio)
    print('cpio', len(cpio), '->', len(new_cpio), 'ramdisk', rsz, '->', len(new_rd), 'headroom', bp.MAX_RAMDISK - len(new_rd))
    assert len(new_rd) <= bp.MAX_RAMDISK
    rt, used2 = bp.lz4_legacy_decompress(new_rd)
    assert rt == new_cpio and used2 == len(new_rd)

    header = bytearray(final[:PAGE])
    struct.pack_into('<I', header, 12, len(new_rd))
    content_end = PAGE + len(new_rd)
    vboff = ((content_end + PAGE - 1) // PAGE) * PAGE + PAGE
    pre = bytearray(header) + new_rd + b'\0' * (vboff - PAGE - len(new_rd))
    open(OUT, 'wb').write(pre)
    r = subprocess.run([sys.executable, bp.AVBTOOL, 'add_hash_footer', '--image', OUT,
                        '--partition_size', str(bp.PART_SIZE), '--partition_name', 'recovery',
                        '--hash_algorithm', 'sha256', '--salt', bp.SALT, '--algorithm', 'NONE'],
                       capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stdout, r.stderr); raise SystemExit('avbtool failed')
    assert os.path.getsize(OUT) == bp.PART_SIZE
    out = open(OUT, 'rb').read()
    f2, rsz2, _, rd2 = bp.read_image(OUT)
    assert rsz2 == len(new_rd)
    c2, _ = bp.lz4_legacy_decompress(rd2)
    assert c2 == new_cpio
    e2, _, _ = bp.parse_cpio(c2)
    e2d = {e['name']: e['data'] for e in e2}
    assert e2d['sepolicy'] == new_pol
    for name, data in lib_data.items():
        assert e2d[name] == data, name
    # manifest self-check
    bad = []
    for line in e2d['ramdisk-files.sha256sum'].decode().splitlines():
        h, sep, p = line.partition('  ')
        if sep:
            nm = p[2:] if p.startswith('./') else p
            if nm in e2d and bp.sha256(e2d[nm]) != h:
                bad.append(nm)
    print('manifest mismatches:', bad)
    # two stale non-module entries were already mismatched in upstream OrangeFox
    assert set(bad) <= {'twres/pages/settings.xml', 'system/etc/recovery.fstab'}, bad
    print('FINAL', OUT, 'size', len(out), 'sha256', bp.sha256(out))
    print('ramdisk_size', len(new_rd), 'vboff', struct.unpack_from('>Q', out[-64:], 20)[0])
    print('VALIDATION PASS')


if __name__ == '__main__':
    main()
