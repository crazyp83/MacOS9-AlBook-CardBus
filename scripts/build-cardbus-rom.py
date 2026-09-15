#!/usr/bin/env python3
"""build-cardbus-rom.py — build a Mac OS ROM whose CardBus socket driver binds GENERICALLY.

    build-cardbus-rom.py <base-ROM> <tag> <out.hqx>

★ WHY THIS EXISTS AND IS NOT build-rom-hqx.py. That script ALWAYS injects the EHCI driver, which has
no business in this artefact: this is a pure CardBus-enablement ROM that ships Apple's own socket
driver and Apple's own Card Services, with no code of ours in it at all. Everything else about the
two is deliberately the same, and the fork guards below are copied from it verbatim in substance:
.hqx output, never a MacBinary wrapper, never a version stamp, and verify rather than trust.
See build-rom-hqx.py's banner for why each of those rules is a rule.

WHAT IT PATCHES. Two gates in Apple's ROM reject any CardBus controller that is not a TI PCI1210 or
PCI1410, and both must be opened or nothing changes. Full reasoning in docs/ALBOOK17-CARDBUS.md.

  GATE 1, the parcel table. Apple ships exactly two parcels that attach the socket driver:
        prop flags=0x0000c a=pci104c,ac1a b=cardbus     (TI PCI1210)
        prop flags=0x0000c a=pci104c,ac50 b=cardbus     (TI PCI1410)
    A parcel matches when device_type == b AND compatible CONTAINS a. Every CardBus bridge measured
    so far carries the generic name `cardbus-bridge` in its compatible list (TiBook ac50 and two
    PowerBook5,1 ac56 machines, all three logged), so re-keying ONE parcel on that name matches every
    CardBus bridge on every machine without enumerating controllers one at a time.

    ⚠ We REPLACE the ac50 parcel rather than ADD a third one. Adding would leave a TiBook node matched
    by two parcels at once, each carrying an ndrv and an nlib, and nothing in the parcel format says
    that is safe. Replacing keeps exactly one parcel per node.

    ⚠ The ac1a parcel is deliberately left ALONE. `cardbus-bridge` is measured on ac50 and ac56 nodes
    and on NO ac1a node, because nobody on this project owns a PCI1210 machine. Re-keying a match
    string for a machine class we cannot test would trade a working binding for an assumption.

  GATE 2, the driver's own whitelist. ti1210-1.0d1.pef refuses anything but 104c:ac1a / ac1e / ac50,
    returning -9070 before it touches hardware. `ac1e` (PCI1211) is bound by no parcel in any ROM
    Apple shipped, so that branch is unreachable and is free to repurpose. Two bytes:

        offset 13180 (0x337C)   38 80 ac 1e   li r4,0xac1e     <- the instruction
        offset 13182 (0x337E)         ac 1e -> ac 56           <- the two bytes that change

    No instruction is added or removed, nothing moves, no relocation changes and the container does
    not grow, so the cfrg length trap does not apply. The li/addis idiom that materialises the
    constant works unchanged for 0xac56 because bit 15 is set in both values.

★ THE TWO GATES COMPOSE INTO OFFER-AND-ACCEPT, which is what makes gate 1 safe to make generic. The
parcel only OFFERS a node to the driver; the driver's own whitelist still decides. A machine with a
Ricoh or O2Micro bridge is offered and cleanly refused with -9070, exactly as today.

⚠ GATE 2 HAS NO SPARE SLOTS LEFT AFTER THIS. `ac1e` was the only unreachable branch. A second
unlisted controller would need code space found somewhere.
"""
import os, shutil, subprocess, sys, tempfile
from os import path

HERE = path.dirname(path.abspath(__file__))

OLD_PARCEL = 'prop flags=0x0000c a=pci104c,ac50 b=cardbus'
NEW_PARCEL = 'prop flags=0x0000c a=cardbus-bridge b=cardbus'
KEEP_PARCEL = 'prop flags=0x0000c a=pci104c,ac1a b=cardbus'

PEF_NAME = 'ti1210-1.0d1.pef'
OLD_INSN = b'\x38\x80\xac\x1e'          # li r4,0xac1e   (PCI1211, unreachable)
NEW_INSN = b'\x38\x80\xac\x56'          # li r4,0xac56   (PCI1510)


def die(msg):
    raise SystemExit('REFUSING TO BUILD: ' + msg)


def patch_parcelfile(dump):
    """Gate 1. Text file, so read it whole, transform, write a TEMP and rename over it."""
    p = path.join(dump, 'Parcels.src', 'Parcelfile')
    text = open(p, encoding='mac-roman').read()

    if text.count(OLD_PARCEL) != 1:
        die('expected exactly one %r in the Parcelfile, found %d. This base is not shaped the way '
            'every ROM examined so far is; stop and look at it.' % (OLD_PARCEL, text.count(OLD_PARCEL)))
    if KEEP_PARCEL not in text:
        die('the ac1a parcel is missing from this base. Unexpected; stop and look at it.')
    if NEW_PARCEL in text:
        die('this base is ALREADY patched.')

    out = text.replace(OLD_PARCEL, NEW_PARCEL)
    tmp = p + '.tmp'
    with open(tmp, 'w', encoding='mac-roman') as f:
        f.write(out)
    os.replace(tmp, p)                   # atomic; never open(original,'w')
    return text, out


def patch_driver(dump):
    """Gate 2. Binary, so the same temp-then-rename discipline."""
    p = path.join(dump, 'Parcels.src', PEF_NAME)
    if not path.isfile(p):
        die('%s is not in this dump. This ROM does not carry the socket driver.' % PEF_NAME)
    data = open(p, 'rb').read()

    n = data.count(OLD_INSN)
    if n != 1:
        die('expected exactly one %r in %s, found %d. The patch is only unambiguous because that '
            'immediate is unique in the whole binary.' % (OLD_INSN.hex(), PEF_NAME, n))
    if data.count(NEW_INSN):
        die('%s already contains the ac56 immediate.' % PEF_NAME)

    off = data.find(OLD_INSN)
    new = data.replace(OLD_INSN, NEW_INSN)
    if len(new) != len(data):
        die('the driver changed size. It must not.')
    if sum(a != b for a, b in zip(data, new)) != 1:
        die('more than one byte changed in the driver. Expected exactly the low byte of the immediate.')

    tmp = p + '.tmp'
    with open(tmp, 'wb') as f:
        f.write(new)
    os.replace(tmp, p)
    return off, len(data)


def main():
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    base, tag, out = sys.argv[1], sys.argv[2], sys.argv[3]
    if not out.lower().endswith('.hqx'):
        die('output must end in .hqx (that is the fork-safe format; see build-rom-hqx.py)')

    workdir = tempfile.mkdtemp(prefix='cbrom')
    dump = path.join(workdir, 'romdump')
    try:
        print('1. dumping the base ROM ...')
        if subprocess.run([sys.executable, '-m', 'tbxi', 'dump', '-o', dump, base],
                          stdout=subprocess.DEVNULL).returncode != 0:
            die('tbxi could not dump the base ROM')

        rdump = path.join(dump, 'SysEnabler.rdump')
        if not path.isfile(rdump):
            die('no SysEnabler.rdump in the dump, so this base reached us WITHOUT ITS RESOURCE FORK '
                'and a built ROM would lose it. ⚠ On macOS the resource fork IS an xattr: `ditto` '
                'drops it silently and `xattr -c` DESTROYS it. Re-copy the base via '
                '"..namedfork/rsrc" and cmp both forks.')
        base_rdump = open(rdump, encoding='mac-roman').read()
        base_se = path.getsize(path.join(dump, 'SysEnabler'))

        print('2. gate 1: re-keying the ac50 parcel on the generic cardbus-bridge name ...')
        patch_parcelfile(dump)
        print('   %r\n   -> %r' % (OLD_PARCEL, NEW_PARCEL))
        print('   (the ac1a parcel is left untouched, deliberately)')

        print('3. gate 2: opening the driver whitelist at the unreachable PCI1211 branch ...')
        off, dlen = patch_driver(dump)
        print('   %s  offset %d (0x%X)  ac1e -> ac56   [%d bytes, unchanged]' % (PEF_NAME, off + 2, off + 2, dlen))

        print('4. NOT stamping a vers resource. A vers (1) mis-versions the System Enabler and stops')
        print('   the machine booting (h23). Build tag %r lives in the FILENAME only.' % tag)

        print('5. building %s ...' % out)
        if subprocess.run([sys.executable, '-m', 'tbxi', 'build', '-o', out, dump]).returncode != 0:
            die('tbxi build FAILED')

        # ---------- verify, rather than trust ----------
        print('\nverifying the built ROM by dumping it back ...')
        chk = path.join(workdir, 'verify')
        if subprocess.run([sys.executable, '-m', 'tbxi', 'dump', '-o', chk, out],
                          stdout=subprocess.DEVNULL).returncode != 0:
            die('the built .hqx could not be dumped back -- do NOT boot it')

        se = path.getsize(path.join(chk, 'SysEnabler'))
        if se != base_se:
            die('SysEnabler CHANGED: base %d bytes -> output %d. The fork was damaged.' % (base_se, se))
        vfork = open(path.join(chk, 'SysEnabler.rdump'), encoding='mac-roman').read()
        if vfork != base_rdump:
            die('the ROM resource fork CHANGED between base and output. This tool must never modify '
                'that fork (h23). Do NOT boot this ROM.')

        vtext = open(path.join(chk, 'Parcels.src', 'Parcelfile'), encoding='mac-roman').read()
        if NEW_PARCEL not in vtext:
            die('gate 1 did not survive the build')
        if OLD_PARCEL in vtext:
            die('the ac50 parcel is still present after the build')
        if KEEP_PARCEL not in vtext:
            die('the ac1a parcel was lost in the build')
        if vtext.count('b=cardbus') != 2:
            die('expected exactly 2 cardbus parcels after the build, found %d' % vtext.count('b=cardbus'))

        vdrv = open(path.join(chk, 'Parcels.src', PEF_NAME), 'rb').read()
        if vdrv.count(NEW_INSN) != 1 or vdrv.count(OLD_INSN) != 0:
            die('gate 2 did not survive the build')

        print('  SysEnabler        %d bytes  (matches the base)' % se)
        print('  resource fork     byte-identical to the base  <- REQUIRED; we add NOTHING to it')
        print('  vers (2) intact   %s' % ('yes' if "data 'vers' (2" in vfork else 'n/a on this base'))
        print('  gate 1            cardbus-bridge parcel present, ac50 gone, ac1a kept, 2 total')
        print('  gate 2            ac56 present exactly once, ac1e gone')
        print('\ndone: %s' % out)
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


if __name__ == '__main__':
    main()
