import struct, sys, lz4.block
def lz4_legacy_decompress(data):
    assert data[:4] == b'\x02\x21\x4c\x18', data[:4].hex()
    out=[]; off=4; n=len(data)
    while off + 4 <= n:
        (bsz,) = struct.unpack_from('<I', data, off); off += 4
        if bsz == 0: break
        if bsz > 16*1024*1024 or off + bsz > n:
            raise ValueError(f'bad block size {bsz} at {off} of {n}')
        blk=data[off:off+bsz]; off += bsz
        try:
            dec=lz4.block.decompress(blk, uncompressed_size=8*1024*1024)
        except Exception as e:
            # try smaller capacity
            dec=lz4.block.decompress(blk)
        out.append(dec)
    return b''.join(out)
def read_boot(p):
    d=open(p,'rb').read()
    ksz,rsz = struct.unpack_from('<II', d, 8)
    hv, = struct.unpack_from('<I', d, 40)
    off = 4096 + ((ksz + 4095)//4096)*4096
    return d, ksz, rsz, hv, d[off:off+rsz]
if __name__ == '__main__':
    src, dst = sys.argv[1], sys.argv[2]
    d, ksz, rsz, hv, rd = read_boot(src)
    print(src, 'hv', hv, 'kernel', ksz, 'ramdisk', rsz, 'magic', rd[:4].hex())
    raw = lz4_legacy_decompress(rd) if rd[:4] == b'\x02\x21\x4c\x18' else rd
    print('decompressed', len(raw), 'first16', raw[:16].hex(), 'ascii', raw[:6])
    open(dst,'wb').write(raw)
