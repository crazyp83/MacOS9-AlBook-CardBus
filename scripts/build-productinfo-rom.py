#!/usr/bin/env python3
"""build-productinfo-rom.py -- set the PC Card capability bit in the machine's ProductInfo record.

    build-productinfo-rom.py <base-ROM> <tag> <out.hqx>

★ WHAT THIS IS FOR. Apple's Card Services (`PCCard.pef` in the ROM) begins its CFM initialisation by
reading low memory 0x0DD8 (UnivInfoPtr), dereferencing to this machine's ProductInfo record, and
testing bit 0x00020000 of extValid1 at +0x28. If that bit is CLEAR it returns noErr having done
nothing at all: no Gestalt, no Socket Services, no enumeration and no error anybody can see. On a
machine in that state a CardBus slot is dead however correct the ROM's driver tables are, which is
exactly what a patched aluminium PowerBook measured. See docs/ALBOOK17-CARDBUS.md sections 3bb-3ff.

⛔ THE RECORD IS NOT IN THE ROM, so there is no table to patch. It is deposited in RAM by the
machine's own NewWorld firmware before any ROM code runs; the value 0x1dc680ef appears nowhere in
the raw file, in any decompressed component, or in any of the three resource forks.

★ SO THIS PATCHES THE ONE PLACE THE ROM TOUCHES IT. The 68K ROM's startup does not create the
record, it RELOCATES it: at 0x1d08 it BlockMoves 536 bytes to permanent RAM, fixes up twelve pointer
fields, then publishes the copy to UnivInfoPtr at 0x1d90. At that instant the record is in A4, in
RAM, writable, and Card Services will not be prepared for a long time yet. One OR does it.

    at 0x1d90   21cc 0dd8            movel %a4,0xdd8        ->  6100 0010   bsr.w 0x1da2
    at 0x1da2   00ac 0002 0000 0028  ori.l #$00020000,0x28(%a4)
                21cc 0dd8            movel %a4,0xdd8
                4e75                 rts

`bsr.w` is PC-relative from 0x1d92, so the displacement is 0x1da2 - 0x1d92 = 0x10, and the `rts`
returns to 0x1d94, the original next instruction. The stub occupies exactly the 14 bytes of zero
padding that follow the routine's own `rts`.

⛔⛔ THE TARGET IS `Mac68KROM.src/MainCode`, **NOT** THE `Mac68KROM` BLOB. tbxi's dispatcher prefers
`<name>.src`, so the blob is rebuilt from the decomposed directory and any edit written to the blob
is silently discarded. It still prints "supermario" during the build, so it looks like it worked.
Measured 2026-09-11: a byte flipped in the blob came back unchanged after a build and re-dump. A
patch written there would boot perfectly and do nothing.

✅ THE 68K ROM CHECKSUM IS HANDLED. It is a real, valid checksum (sum of 16-bit words from offset 4,
stored at offset 0) and `supermario_build.py` recomputes it. Proven end to end: a flipped byte moved
it from 0xecd3453f to 0xecd3f2ec, self-consistent.

⚠⚠ THIS SETS THE BIT ON EVERY MACHINE THAT RUNS THE ROM. The relocation code is not machine
specific. On a Mac where Apple deliberately cleared the bit the consequences are unknown, so the
first test belongs on a machine where the bit is ALREADY SET and the patch must therefore be a
provable no-op.
"""
import os, shutil, struct, subprocess, sys, tempfile
from os import path

PUBLISH_OFF = 0x1D90                       # movel %a4,0xdd8
STUB_OFF    = 0x1DA2                       # the 14 bytes of padding after the routine's rts
ORIG_PUBLISH = bytes.fromhex('21cc0dd8')
NEW_BRANCH   = bytes.fromhex('61000010')   # bsr.w 0x1da2  (0x1da2 - 0x1d92)
GATE_BIT = 0x00020000                      # the Card Services capability bit


def make_stub(bit):
    """ori.l #<bit>,0x28(%a4) / movel %a4,0xdd8 / rts -- exactly 14 bytes either way."""
    return (bytes.fromhex('00ac') + struct.pack('>I', bit) + bytes.fromhex('0028') +
            bytes.fromhex('21cc0dd8') +    # movel %a4,0xdd8
            bytes.fromhex('4e75'))         # rts


# ★ THE BIT IS A PARAMETER SO THE MECHANISM CAN BE TESTED WHERE ITS EFFECT IS VISIBLE.
# Every test so far ran on a machine where the gate bit was ALREADY SET, which made the patch a
# deliberate no-op: it proved the code runs, and could not prove its effect reaches the record that
# Card Services actually reads. Passing a bit that is CLEAR on the test machine closes that gap,
# because the probe will either report it or it will not. Bit 0x80000000 is the highest in
# extValid1, is clear on the TiBook, and is defined in no table in the reverse-engineered sources,
# whose feature list stops at bit 37 of that word.


def die(m):
    raise SystemExit('REFUSING TO BUILD: ' + m)


def rom_checksum(d):
    s = 0
    for i in range(4, len(d) - 1, 2):
        s = (s + struct.unpack('>H', d[i:i + 2])[0]) & 0xFFFFFFFF
    return s


def patch_maincode(dump, bit):
    p = path.join(dump, 'Parcels.src', 'MacROM.src', 'Mac68KROM.src', 'MainCode')
    if not path.isfile(p):
        die('no Mac68KROM.src/MainCode in this dump. ⚠ Do NOT fall back to the Mac68KROM blob: '
            'tbxi rebuilds it from this directory and an edit to the blob is silently discarded.')
    d = bytearray(open(p, 'rb').read())

    if bytes(d[PUBLISH_OFF:PUBLISH_OFF + 4]) != ORIG_PUBLISH:
        die('the bytes at %#x are %s, not the expected %s. This base does not have the relocation '
            'routine where every ROM examined so far has it; stop and look at it.'
            % (PUBLISH_OFF, d[PUBLISH_OFF:PUBLISH_OFF + 4].hex(), ORIG_PUBLISH.hex()))
    STUB = make_stub(bit)
    if any(d[STUB_OFF:STUB_OFF + len(STUB)]):
        die('the %d bytes at %#x are not all zero, so this is not free padding and the stub would '
            'overwrite something. Bytes: %s'
            % (len(STUB), STUB_OFF, d[STUB_OFF:STUB_OFF + len(STUB)].hex()))
    if bytes(d[PUBLISH_OFF:PUBLISH_OFF + 4]) == NEW_BRANCH:
        die('already patched')

    d[PUBLISH_OFF:PUBLISH_OFF + 4] = NEW_BRANCH
    d[STUB_OFF:STUB_OFF + len(STUB)] = STUB
    tmp = p + '.tmp'
    with open(tmp, 'wb') as f:
        f.write(bytes(d))
    os.replace(tmp, p)                     # atomic; never open(original,'w')
    return len(d)


def main():
    args = list(sys.argv[1:])
    bit = GATE_BIT
    for a in list(args):
        if a.startswith('--bit='):
            bit = int(a.split('=', 1)[1], 0); args.remove(a)
    if len(args) != 3:
        raise SystemExit(__doc__)
    base, tag, out = args
    if not out.lower().endswith('.hqx'):
        die('output must end in .hqx (the fork-safe format; see build-rom-hqx.py)')

    work = tempfile.mkdtemp(prefix='pirom')
    dump = path.join(work, 'romdump')
    try:
        print('1. dumping the base ROM ...')
        if subprocess.run([sys.executable, '-m', 'tbxi', 'dump', '-o', dump, base],
                          stdout=subprocess.DEVNULL).returncode != 0:
            die('tbxi could not dump the base ROM')

        rdump = path.join(dump, 'SysEnabler.rdump')
        if not path.isfile(rdump):
            die('no SysEnabler.rdump: this base arrived WITHOUT ITS RESOURCE FORK. On macOS the '
                'fork IS an xattr, so ditto drops it and xattr -c destroys it. Re-copy via '
                '"..namedfork/rsrc" and cmp both forks.')
        base_rdump = open(rdump, encoding='mac-roman').read()
        base_se = path.getsize(path.join(dump, 'SysEnabler'))
        base_ck = rom_checksum(open(path.join(dump, 'Parcels.src', 'MacROM.src', 'Mac68KROM'), 'rb').read())

        print('2. patching Mac68KROM.src/MainCode (NOT the blob) ...')
        n = patch_maincode(dump, bit)
        print('   %#x  movel %%a4,0xdd8   ->  bsr.w %#x' % (PUBLISH_OFF, STUB_OFF))
        print('   %#x  stub: ori.l #%#010x,0x28(%%a4) / movel %%a4,0xdd8 / rts  (%d bytes)'
              % (STUB_OFF, bit, len(make_stub(bit))))
        print('   MainCode is %d bytes, unchanged in size' % n)

        print('3. NOT stamping a vers resource (h23: it stops the machine booting).')
        print('   Build tag %r lives in the FILENAME only.' % tag)

        print('4. building %s ...' % out)
        if subprocess.run([sys.executable, '-m', 'tbxi', 'build', '-o', out, dump]).returncode != 0:
            die('tbxi build FAILED')

        # ---------------- verify by dumping the result back ----------------
        print('\nverifying ...')
        chk = path.join(work, 'verify')
        if subprocess.run([sys.executable, '-m', 'tbxi', 'dump', '-o', chk, out],
                          stdout=subprocess.DEVNULL).returncode != 0:
            die('the built .hqx could not be dumped back -- do NOT boot it')

        mc = open(path.join(chk, 'Parcels.src', 'MacROM.src', 'Mac68KROM.src', 'MainCode'), 'rb').read()
        if bytes(mc[PUBLISH_OFF:PUBLISH_OFF + 4]) != NEW_BRANCH:
            die('the branch did not survive the build -- this is the blob-vs-src trap')
        if bytes(mc[STUB_OFF:STUB_OFF + len(make_stub(bit))]) != make_stub(bit):
            die('the stub did not survive the build')

        rom = open(path.join(chk, 'Parcels.src', 'MacROM.src', 'Mac68KROM'), 'rb').read()
        stored, computed = struct.unpack('>I', rom[0:4])[0], rom_checksum(rom)
        if stored != computed:
            die('the 68K ROM checksum is INCONSISTENT after the build (stored %#010x, computed '
                '%#010x). Do NOT boot this ROM.' % (stored, computed))
        if stored == base_ck:
            die('the 68K ROM checksum did not CHANGE, which means the patch never reached the '
                'rebuilt ROM. Do NOT boot this ROM.')

        se = path.getsize(path.join(chk, 'SysEnabler'))
        if se != base_se:
            die('SysEnabler changed: %d -> %d. The fork was damaged.' % (base_se, se))
        if open(path.join(chk, 'SysEnabler.rdump'), encoding='mac-roman').read() != base_rdump:
            die('the ROM resource fork changed. This tool must never modify it (h23).')

        # ⚠ The cardbus parcels must be in one of exactly two known states, and the log says which.
        # The first build of this kind was a deliberate no-op test on a STOCK base, where any parcel
        # change would have muddied the result. But the machine that actually needs this patch also
        # needs the gate-1 fix, because Card Services coming up is necessary and not sufficient: the
        # socket driver still has to be attached to the bridge. So a cb1 base is legitimate, and
        # refusing it outright would have forced the guard to be bypassed, which is worse than
        # teaching it the second valid state.
        ptxt = open(path.join(chk, 'Parcels.src', 'Parcelfile'), encoding='mac-roman').read()
        n_cb = ptxt.count('b=cardbus')
        stock = 'a=pci104c,ac50' in ptxt and 'a=cardbus-bridge' not in ptxt
        gate1 = 'a=cardbus-bridge' in ptxt and 'a=pci104c,ac50' not in ptxt
        if n_cb != 2 or not (stock or gate1):
            die('the cardbus parcels are in neither known state. Expected either the stock '
                'ac1a + ac50 pair, or the gate-1 ac1a + cardbus-bridge pair, and found %d cardbus '
                'parcels. Stop and look at this base.' % n_cb)
        parcel_state = ('STOCK, so this is a pure ProductInfo patch'
                        if stock else
                        'gate-1 patched (cardbus-bridge), so this ROM carries BOTH fixes')

        print('  branch + stub     present in the rebuilt MainCode')
        print('  68K ROM checksum  %#010x -> %#010x, recomputed and consistent' % (base_ck, stored))
        print('  SysEnabler        %d bytes (matches the base)' % se)
        print('  resource fork     byte-identical to the base')
        print('  cardbus parcels   %s' % parcel_state)
        print('\ndone: %s' % out)
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == '__main__':
    main()
