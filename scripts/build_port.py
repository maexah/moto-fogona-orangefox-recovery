#!/usr/bin/env python3
"""
Build and validate a 35-4-1 module-matched OrangeFox v7.2.1 recovery image for fogona.
Local-only; does not touch the device.
"""
import hashlib
import os
import shutil
import struct
import subprocess
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BASE)
import lz4.block  # noqa: E402

SRC_IMG = os.path.join(ROOT, 'inputs', 'ofx721', 'FOGONA_WORKING_BACKUP', 'recovery_WORKING.img')
OUT_DIR = os.path.join(ROOT, 'out')
OUT_IMG = os.path.join(OUT_DIR, 'OrangeFox-R12.0_0-Unofficial-fogona-3541-port.img')
OUT_CPIO = os.path.join(OUT_DIR, 'ported_ramdisk.cpio')
OUT_LOG = os.path.join(OUT_DIR, 'build-report.txt')
AVBTOOL = os.path.join(ROOT, 'tools', 'avbtool.py')

STOCK_VB_MODS = os.path.join(ROOT, 'inputs', 'stock', 'vendor_ramdisk_root', 'lib', 'modules')
STOCK_DLKM_MODS = os.path.join(ROOT, 'inputs', 'stock', 'vendor_dlkm_root', 'lib', 'modules')

PAGE = 4096
PART_SIZE = 104857600
MAX_RAMDISK = 32 * 1024 * 1024
SALT = '7c2f35b1d923b6fe50052974343d6e419ea391e89d745aef8564d346ea993bf9'
EXPECTED_UPSTREAM_SHA = '8f392c8b674b7f1644a6ef6828a8a5f4969a149f360d896230a89dc6576e8f36'
EXPECTED_STOCK_REC_SHA = 'aae4779384a1ca91931f1dfb3deccec451e3b04d6290aabde2b67ee4c59470a5'

log_lines = []


def log(msg=''):
    print(msg)
    log_lines.append(str(msg))


def sha256(b):
    return hashlib.sha256(b).hexdigest()


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def parse_cpio(d):
    """Parse newc cpio; return entries, trailer offset."""
    entries = []
    off = 0
    while True:
        assert d[off:off + 6] == b'070701', f'bad cpio magic at {off}: {d[off:off+8]!r}'
        hdr = d[off:off + 110]
        fields = [int(hdr[6 + i * 8:6 + (i + 1) * 8], 16) for i in range(13)]
        (ino, mode, uid, gid, nlink, mtime, filesz, devmaj, devmin,
         rdevmaj, rdevmin, namesz, chk) = fields
        name = d[off + 110:off + 110 + namesz - 1].decode('utf-8')
        data_off = (off + 110 + namesz + 3) & ~3
        data = d[data_off:data_off + filesz]
        end = (data_off + filesz + 3) & ~3
        raw = d[off:end]  # includes header, name, pad, data, pad
        if name == 'TRAILER!!!':
            return entries, off, d[off:]
        entries.append(dict(
            name=name, fields=fields, name_bytes=d[off + 110:off + 110 + namesz],
            data=data, raw=raw, off=off, end=end,
        ))
        off = end


def build_entry(e, new_data=None):
    """Rebuild one newc entry, preserving all metadata, optionally replacing data."""
    if new_data is None:
        return e['raw']
    fields = list(e['fields'])
    fields[6] = len(new_data)
    hdr = b'070701' + b''.join(f'{v:08x}'.encode() for v in fields)
    name = e['name_bytes']
    out = bytearray(hdr + name)
    out += b'\0' * ((-len(out)) % 4)
    out += new_data
    out += b'\0' * ((-len(out)) % 4)
    return bytes(out)


def lz4_legacy_decompress(data):
    assert data[:4] == b'\x02\x21\x4c\x18'
    out = []
    off = 4
    n = len(data)
    while off + 4 <= n:
        (bsz,) = struct.unpack_from('<I', data, off)
        off += 4
        if bsz == 0:
            break
        blk = data[off:off + bsz]
        off += bsz
        out.append(lz4.block.decompress(blk, uncompressed_size=8 * 1024 * 1024))
    return b''.join(out), off


def lz4_legacy_compress(raw):
    chunks = [raw[i:i + 8 * 1024 * 1024] for i in range(0, len(raw), 8 * 1024 * 1024)]
    out = bytearray(b'\x02\x21\x4c\x18')
    info = []
    for c in chunks:
        blk = lz4.block.compress(c, mode='high_compression', compression=9, store_size=False)
        out += struct.pack('<I', len(blk)) + blk
        info.append((len(c), len(blk)))
    return bytes(out), info


def read_image(p):
    d = open(p, 'rb').read()
    assert d[:8] == b'ANDROID!'
    ksz, rsz, osver, hsz = struct.unpack_from('<IIII', d, 8)
    hv, = struct.unpack_from('<I', d, 40)
    sigsz, = struct.unpack_from('<I', d, 44 + 1536)
    assert ksz == 0 and hv == 4 and hsz == 1584
    return d, rsz, sigsz, d[PAGE:PAGE + rsz]


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    log('=== fogona OrangeFox v7.2.1 -> 35-4-1 module-matched port ===')
    base_bytes = open(SRC_IMG, 'rb').read()
    if sha256(base_bytes) != EXPECTED_UPSTREAM_SHA:
        raise SystemExit('upstream recovery image hash mismatch')
    stock_rec = open(os.path.join(ROOT, 'inputs', 'stock', 'recovery.img'), 'rb').read()
    if sha256(stock_rec) != EXPECTED_STOCK_REC_SHA:
        raise SystemExit('stock recovery image hash mismatch')
    log(f'upstream image: {SRC_IMG}')
    log(f'upstream sha256: {EXPECTED_UPSTREAM_SHA}')
    log(f'stock recovery sha256: {EXPECTED_STOCK_REC_SHA}')

    # --- unpack upstream ramdisk ---
    _, rsz, sigsz, rd = read_image(SRC_IMG)
    log(f'upstream: ramdisk_size={rsz} signature_size={sigsz}')
    orig_cpio, used = lz4_legacy_decompress(rd)
    assert used == len(rd), (used, len(rd))
    entries, trail_off, trailer_tail = parse_cpio(orig_cpio)
    log(f'upstream raw cpio: {len(orig_cpio)} bytes; trailer offset {trail_off}; trailer tail {len(trailer_tail)} bytes')
    log(f'upstream entries: {len(entries)}')
    by_name = {e['name']: e for e in entries}
    assert len(by_name) == len(entries), 'duplicate cpio names'

    # --- gather replacement modules ---
    module_sources = {}
    for e in entries:
        n = e['name']
        if n.startswith('lib/modules/') and n.endswith('.ko'):
            bn = os.path.basename(n)
            cands = [os.path.join(STOCK_VB_MODS, bn), os.path.join(STOCK_DLKM_MODS, bn)]
            src = next((p for p in cands if os.path.isfile(p)), None)
            if src is None:
                raise SystemExit(f'NO stock 35-4-1 source for module {bn}')
            module_sources[n] = src
    log(f'upstream modules to replace: {len(module_sources)}')
    log(f'  from stock vendor_boot: {sum(1 for n, s in module_sources.items() if s == os.path.join(STOCK_VB_MODS, os.path.basename(n)))}')
    log(f'  from stock vendor_dlkm: {sum(1 for n, s in module_sources.items() if s == os.path.join(STOCK_DLKM_MODS, os.path.basename(n)))}')
    # verify every insmod target is in the rebuilt module set
    rc = by_name.get('init.recovery.qcom.rc')
    assert rc is not None
    insmods = []
    for line in rc['data'].decode('utf-8', 'replace').splitlines():
        if 'insmod /lib/modules/' in line:
            insmods.append(line.split('/lib/modules/')[1].split()[0])
    missing_ins = [m for m in insmods if ('lib/modules/' + m) not in module_sources]
    if missing_ins:
        raise SystemExit(f'insmod refs missing from module set: {missing_ins}')
    log(f'insmod lines in init.recovery.qcom.rc: {len(insmods)} (unique {len(set(insmods))}); all resolve')

    # --- replacement module metadata checks ---
    from collections import Counter
    verm = Counter()
    ext_modules = []
    for n, src in module_sources.items():
        data = open(src, 'rb').read()
        out = run(['modinfo', '-F', 'vermagic', src])
        v = out.stdout.strip()
        if out.returncode != 0 or not v:
            raise SystemExit(f'modinfo failed for {src}: {out.stderr}')
        short = v.split(' ')[0]
        verm[short] += 1
        if short != '5.15.123-00163-g7e5e16894ceb' and short != '5.15.123-00163-g7e5e16894ceb-ab':
            raise SystemExit(f'unexpected vermagic in replacement {n}: {v}')
        if b'rpmsg_register_device_override' in data:
            raise SystemExit(f'replacement module {n} still references rpmsg_register_device_override')
        if any(k in n for k in ('chipone', 'ilitek', 'nova_0flash', 'ldo_vibrator_mmi', 'sensors_class', 'q6_pdr_dlkm')):
            ext_modules.append(n)
    log(f'replacement vermagic groups: {dict(verm)}')
    log(f'vendor_dlkm extras present: {sorted(os.path.basename(x) for x in ext_modules)}')
    assert verm == Counter({'5.15.123-00163-g7e5e16894ceb-ab': 215, '5.15.123-00163-g7e5e16894ceb': 27}), verm
    assert len(module_sources) == 242

    # --- update ramdisk-files.sha256sum ---
    man = by_name.get('ramdisk-files.sha256sum')
    assert man is not None
    man_lines = man['data'].decode('utf-8').splitlines()
    new_man_lines = []
    updated_mod_hashes = 0
    for line in man_lines:
        h, sep, path = line.partition('  ')
        if sep and path.startswith('./lib/modules/') and path.endswith('.ko'):
            cpio_name = path[2:]
            if cpio_name not in module_sources:
                raise SystemExit(f'manifest module not in cpio: {path}')
            new_h = sha256(open(module_sources[cpio_name], 'rb').read())
            new_man_lines.append(f'{new_h}  {path}')
            updated_mod_hashes += 1
        else:
            new_man_lines.append(line)
    assert updated_mod_hashes == 242, updated_mod_hashes
    new_man_data = ('\n'.join(new_man_lines) + '\n').encode('utf-8')
    log(f'ramdisk-files.sha256sum: {len(man_lines)} lines, {updated_mod_hashes} module hashes updated (size {len(man["data"])} -> {len(new_man_data)})')

    # --- rebuild cpio ---
    changed = set(module_sources) | {'ramdisk-files.sha256sum'}
    chunks = []
    for e in entries:
        n = e['name']
        if n in module_sources:
            chunks.append(build_entry(e, open(module_sources[n], 'rb').read()))
        elif n == 'ramdisk-files.sha256sum':
            chunks.append(build_entry(e, new_man_data))
        else:
            chunks.append(e['raw'])
    new_cpio = b''.join(chunks) + trailer_tail
    log(f'new raw cpio: {len(new_cpio)} bytes (delta {len(new_cpio) - len(orig_cpio):+d})')
    open(OUT_CPIO, 'wb').write(new_cpio)

    # --- validate cpio round-trip ---
    new_entries, ntrail_off, ntail = parse_cpio(new_cpio)
    assert ntrail_off == len(new_cpio) - len(trailer_tail) and ntail == trailer_tail
    assert len(new_entries) == len(entries)
    changed_data = 0
    for old, new in zip(entries, new_entries):
        assert old['name'] == new['name']
        assert old['fields'][0:6] == new['fields'][0:6] and old['fields'][7:12] == new['fields'][7:12]
        if old['name'] in module_sources:
            assert new['data'] == open(module_sources[old['name']], 'rb').read()
            changed_data += 1
        elif old['name'] == 'ramdisk-files.sha256sum':
            assert new['data'] == new_man_data
            changed_data += 1
        else:
            assert new['raw'] == old['raw']
    log(f'cpio validation: {len(new_entries)} entries, {changed_data} changed, all others byte-identical')

    # verify every module in new cpio is byte-identical to its stock 35-4-1 source
    mods_new = {e['name']: e['data'] for e in new_entries if e['name'].startswith('lib/modules/') and e['name'].endswith('.ko')}
    assert len(mods_new) == 242
    for n, data in mods_new.items():
        assert data == open(module_sources[n], 'rb').read()
    log('all 242 modules in new cpio match stock 35-4-1 sources byte-for-byte')

    # --- compress LZ4 legacy ---
    new_rd, block_info = lz4_legacy_compress(new_cpio)
    log(f'new compressed ramdisk: {len(new_rd)} bytes (upstream {rsz}; delta {len(new_rd) - rsz:+d}); blocks: {block_info}')
    if len(new_rd) > MAX_RAMDISK:
        raise SystemExit(f'new ramdisk {len(new_rd)} exceeds 32 MiB limit {MAX_RAMDISK}')
    if len(new_rd) > rsz + 1024 * 1024:
        log('WARNING: ramdisk grew by more than 1 MiB')
    # decompress round-trip
    rt, used = lz4_legacy_decompress(new_rd)
    if rt != new_cpio or used != len(new_rd):
        raise SystemExit('LZ4 round-trip mismatch')
    log('LZ4 legacy decompression round-trip: exact match')

    # --- build boot v4 image header ---
    header = bytearray(base_bytes[:PAGE])
    struct.pack_into('<I', header, 12, len(new_rd))  # ramdisk_size
    assert struct.unpack_from('<I', header, 8)[0] == 0  # kernel_size
    assert struct.unpack_from('<I', header, 44 + 1536)[0] == 4096  # signature_size
    content_end = PAGE + len(new_rd)
    vboff = ((content_end + PAGE - 1) // PAGE) * PAGE + PAGE  # extra signature page as upstream
    log(f'image layout: header {PAGE} + ramdisk {len(new_rd)}; vbmeta offset {vboff}; partition {PART_SIZE}')
    pre = bytearray(header) + new_rd
    pre += b'\0' * (vboff - len(pre))
    assert len(pre) == vboff
    tmp = OUT_IMG + '.pre'
    open(tmp, 'wb').write(pre)
    r = run([sys.executable, AVBTOOL, 'add_hash_footer',
             '--image', OUT_IMG + '.pre',
             '--partition_size', str(PART_SIZE),
             '--partition_name', 'recovery',
             '--hash_algorithm', 'sha256',
             '--salt', SALT,
             '--algorithm', 'NONE'])
    # avbtool modifies image in place
    if r.returncode != 0:
        log('avbtool stdout: ' + r.stdout)
        log('avbtool stderr: ' + r.stderr)
        raise SystemExit('avbtool add_hash_footer failed')
    if r.stdout.strip():
        log('avbtool: ' + r.stdout.strip().replace('\n', ' | '))
    if r.stderr.strip():
        log('avbtool stderr: ' + r.stderr.strip())
    assert os.path.getsize(tmp) == PART_SIZE, os.path.getsize(tmp)
    os.replace(tmp, OUT_IMG)

    # --- final validation ---
    final = open(OUT_IMG, 'rb').read()
    assert len(final) == PART_SIZE
    f_rsz = struct.unpack_from('<I', final, 12)[0]
    assert f_rsz == len(new_rd)
    assert final[:len(header)] == bytes(header)
    assert final[PAGE:PAGE + f_rsz] == new_rd
    footer = final[-64:]
    assert footer[:4] == b'AVBf'
    orig_size, vb_off, vb_sz = struct.unpack_from('>QQQ', footer, 12)
    assert orig_size == vboff and vb_off == vboff and vb_sz == 512, (orig_size, vb_off, vb_sz)
    assert final[vb_off:vb_off + 4] == b'AVB0'
    log(f'final image: {OUT_IMG}')
    log(f'final size: {len(final)} bytes; sha256: {sha256(final)}')
    log(f'final header: kernel_size={struct.unpack_from("<I", final, 8)[0]} ramdisk_size={f_rsz} signature_size={struct.unpack_from("<I", final, 44+1536)[0]} header_version={struct.unpack_from("<I", final, 40)[0]}')
    log(f'AVB footer: original_image_size={orig_size} vbmeta_offset={vb_off} vbmeta_size={vb_sz}')

    info = run([sys.executable, AVBTOOL, 'info_image', '--image', OUT_IMG])
    log('--- avbtool info_image ---')
    log(info.stdout.strip())
    if info.returncode != 0:
        log('avbtool info stderr: ' + info.stderr)
    # avbtool verify_image looks for a sibling file named after the partition (recovery.img)
    vdir = os.path.join(OUT_DIR, 'avbverify')
    os.makedirs(vdir, exist_ok=True)
    shutil.copyfile(OUT_IMG, os.path.join(vdir, 'recovery.img'))
    ver = run([sys.executable, AVBTOOL, 'verify_image', '--image', os.path.join(vdir, 'recovery.img')])
    log(f'--- avbtool verify_image rc={ver.returncode} ---')
    log((ver.stdout + ver.stderr).strip() or '(no output)')
    if ver.returncode != 0:
        raise SystemExit('avbtool verify_image failed')
    shutil.rmtree(vdir, ignore_errors=True)

    # internal consistency check of manifest module hashes inside final ramdisk
    f_cpio, used_f = lz4_legacy_decompress(final[PAGE:PAGE + f_rsz])
    assert used_f == f_rsz
    assert f_cpio == new_cpio
    f_entries, _, _ = parse_cpio(f_cpio)
    fe = {e['name']: e['data'] for e in f_entries}
    bad = []
    for line in fe['ramdisk-files.sha256sum'].decode().splitlines():
        h, sep, p = line.partition('  ')
        if sep and p.startswith('./lib/modules/') and p.endswith('.ko'):
            if sha256(fe[p[2:]]) != h:
                bad.append(p)
    log(f'manifest self-check: bad module entries = {len(bad)}')
    assert not bad
    # module count in final ramdisk
    final_mods = [n for n in fe if n.startswith('lib/modules/') and n.endswith('.ko')]
    assert len(final_mods) == 242
    log(f'final ramdisk module count: {len(final_mods)}')
    # verify no leftover 5.15.185 vermagic strings in modules
    leftover = []
    for n in final_mods:
        if b'5.15.185-' in fe[n]:
            leftover.append(n)
    log(f'modules containing 5.15.185- strings: {len(leftover)}')
    assert not leftover

    log('')
    log('VALIDATION: PASS')
    open(OUT_LOG, 'w').write('\n'.join(log_lines) + '\n')
    print(f'\nReport written to {OUT_LOG}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
