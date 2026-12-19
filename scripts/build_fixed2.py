#!/usr/bin/env python3
"""Replace compressed keystore2 with its UPX-unpacked copy in the merged-libs test image."""
import os, sys, struct, subprocess
BASE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BASE)
sys.path.insert(0, BASE)
import build_port as bp

SRC = os.path.join(ROOT, 'out', 'test-merged-libs.img')
OUT = os.path.join(ROOT, 'out', 'test-merged-libs-k2unpacked.img')
NEW_K2 = os.path.join(ROOT, 'assets', 'keystore2_unpacked')
PAGE = 4096


def main():
    final = open(SRC, 'rb').read()
    rsz = struct.unpack_from('<I', final, 12)[0]
    cpio, used = bp.lz4_legacy_decompress(final[PAGE:PAGE + rsz])
    assert used == rsz
    entries, trail_off, trailer_tail = bp.parse_cpio(cpio)
    by = {e['name']: e for e in entries}
    k2 = open(NEW_K2, 'rb').read()
    print('keystore2 old', len(by['system/bin/keystore2']['data']), 'new', len(k2), k2[:4])
    man = by['ramdisk-files.sha256sum']['data'].decode().splitlines()
    out = []
    seen = False
    for line in man:
        h, sep, p = line.partition('  ')
        if sep and p == './system/bin/keystore2':
            out.append(f'{bp.sha256(k2)}  {p}')
            seen = True
        else:
            out.append(line)
    assert seen
    new_man = ('\n'.join(out) + '\n').encode()
    chunks = []
    for e in entries:
        if e['name'] == 'system/bin/keystore2':
            chunks.append(bp.build_entry(e, k2))
        elif e['name'] == 'ramdisk-files.sha256sum':
            chunks.append(bp.build_entry(e, new_man))
        else:
            chunks.append(e['raw'])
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
    open(OUT, 'wb').write(pre)
    r = subprocess.run([sys.executable, bp.AVBTOOL, 'add_hash_footer', '--image', OUT,
                        '--partition_size', str(bp.PART_SIZE), '--partition_name', 'recovery',
                        '--hash_algorithm', 'sha256', '--salt', bp.SALT, '--algorithm', 'NONE'],
                       capture_output=True, text=True)
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert os.path.getsize(OUT) == bp.PART_SIZE
    fin = open(OUT, 'rb').read()
    f2, rsz2, sig, rd2 = bp.read_image(OUT)
    assert rsz2 == len(new_rd) and rd2 == new_rd
    print('FINAL', OUT, 'sha256', bp.sha256(fin))
    print('ramdisk_size', len(new_rd), 'VALIDATION PASS')


if __name__ == '__main__':
    main()
