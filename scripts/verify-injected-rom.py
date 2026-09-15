#!/usr/bin/env python3
"""verify-injected-rom.py — structurally verify an injected Mac OS ROM against its base.

Why this exists: injecting into a foreign base ROM can fail in ways that look fine until the machine
refuses to boot, and the failure modes are all detectable WITHOUT hardware. This runs the same
checklist we apply to every build, but base-vs-output instead of build-vs-build, so a new ROM variant
can be cleared (or rejected) from the desk.

    python3 scripts/verify-injected-rom.py <base ROM|dumpdir> <injected ROM|dumpdir> [driver.pef]

Exit 0 = every check passed. Non-zero = at least one FAIL; read the report.

The checks, and what each one catches:
  1. every base parcel still present      — the injection must ADD, never replace or drop
  2. exactly one new parcel, and it is
     our driver                           — a base whose parcel table we disturbed
  3. every shared parcel byte-identical   — collateral damage to a parcel we do not own
  4. SysEnabler present + same size       — trap #1: a lost resource fork silently drops it
  5. Bootscript present + same size       — the boot script must survive untouched
  6. MacOS.elf present + same size        — ditto the nanokernel
  7. output no smaller than the base       — the recorded tell for dropped content
  8. embedded driver PEF cmp-clean         — the ROM must carry the driver we think it does
"""
import os, subprocess, sys, tempfile, shutil
from os import path

HERE = path.dirname(path.abspath(__file__))

# ★★★ MULTI-PARCEL (2026-08-15). This script was single-parcel: one OUR_PARCEL constant threaded
# through checks 2, 3, 3b and 8. The combined "mass storage" MDD ROM carries TWO driver parcels
# (EHCI + the SiI3512 eSATA driver), so every one of those checks had to become set-based or it
# would fail a CORRECT two-parcel ROM — check 2's `added == [OUR_PARCEL]` most sharply, since exact
# list equality rejects any second parcel outright.
#
# ⚠ BACKWARDS COMPATIBILITY IS LOAD-BEARING: the released USB2 ROMs are verified by the legacy
# invocation `verify-injected-rom.py <base> <out> [driver.pef]`, which must keep behaving EXACTLY as
# before (drivers = {ehci}, third positional = its PEF). Multi-parcel mode is opt-in via --driver.
#
# Each entry: the parcel FILENAME tbxi writes into Parcels.src (it renames the source PEF to
# "<match>-1.0.pef" -- the rename trap that once appended a second parcel), plus the prefixes that
# identify our lines/files in the Parcelfile and parcel table, plus the default built PEF to cmp.
KNOWN_DRIVERS = {
    'ehci': {
        'parcel':   'pciclass,0c0320-1.0.pef',
        'prefixes': ('pciclass,0c0320', 'EHCIUIM'),
        'pef':      path.normpath(path.join(HERE, '..', 'build', 'EHCIUIM.pef')),
    },
    'sil3512': {
        'parcel':   'SunrichSATA3512-1.0.pef',
        'prefixes': ('SunrichSATA3512', 'SiI3512SATA'),
        'pef':      path.normpath(path.join(HERE, '..', '..', 'esata-sil3512',
                                            'build', 'SiI3512SATA.pef')),
    },
}


def parse_args(argv):
    """Legacy: <base> <out> [driver.pef].  Multi: <base> <out> --driver name[=pef] ..."""
    pos, drivers = [], []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == '--driver':
            i += 1
            if i >= len(argv):
                raise SystemExit('--driver needs name[=path]')
            spec = argv[i]
            name, _, pef = spec.partition('=')
            if name not in KNOWN_DRIVERS:
                raise SystemExit('unknown driver %r (known: %s)'
                                 % (name, ', '.join(sorted(KNOWN_DRIVERS))))
            d = dict(KNOWN_DRIVERS[name])
            d['name'] = name
            if pef:
                d['pef'] = pef
            drivers.append(d)
        else:
            pos.append(a)
        i += 1
    if len(pos) < 2:
        raise SystemExit(__doc__)
    if not drivers:                                    # legacy single-parcel behaviour, unchanged
        d = dict(KNOWN_DRIVERS['ehci']); d['name'] = 'ehci'
        if len(pos) > 2:
            d['pef'] = pos[2]
        drivers = [d]
    return pos[0], pos[1], drivers


def is_ours(name, drivers):
    return any(name.startswith(p) for d in drivers for p in d['prefixes'])


def dump(src, dest):
    """tbxi dump, unless src is already a dump directory."""
    if path.isdir(src):
        return src
    r = subprocess.run([sys.executable, '-m', 'tbxi', 'dump', '-o', dest, src],
                       capture_output=True, text=True)
    if not path.isdir(dest):
        raise SystemExit('FATAL: tbxi dump failed on %s\n%s%s' % (src, r.stdout, r.stderr))
    # tbxi only WARNS about a missing resource fork; surface it, because it is trap #1.
    for line in (r.stdout + r.stderr).splitlines():
        if 'resource fork' in line.lower() or 'orphan' in line.lower():
            print('  !! tbxi said: %s' % line.strip())
    return dest


def sizes(d):
    out = {}
    for f in os.listdir(d):
        p = path.join(d, f)
        if path.isfile(p):
            out[f] = path.getsize(p)
    return out


def parcels(d):
    pd = path.join(d, 'Parcels.src')
    if not path.isdir(pd):
        return {}
    return {f: (path.getsize(path.join(pd, f)) if path.isfile(path.join(pd, f)) else -1)
            for f in os.listdir(pd)}


def main():
    base_in, out_in, drivers = parse_args(sys.argv[1:])

    tmp = tempfile.mkdtemp(prefix='verifyrom.')
    fails, warns = [], []
    try:
        print('base:     %s' % base_in)
        print('injected: %s' % out_in)
        print()
        b = dump(base_in, path.join(tmp, 'base'))
        o = dump(out_in, path.join(tmp, 'out'))
        bp, op = parcels(b), parcels(o)
        bs, os_ = sizes(b), sizes(o)

        # 1 + 2 — the parcel table: additive only, and the addition is ours.
        missing = sorted(set(bp) - set(op))
        added = sorted(set(op) - set(bp))
        if missing:
            fails.append('parcels DROPPED from the base: %s' % ', '.join(missing))
        else:
            print('PASS  1. all %d base parcels still present' % len(bp))
        # ★ UPDATE MODE. If the base ALREADY carries our parcel, this was a re-inject to refresh the driver, and
        # then "no parcel added" and "our parcel changed" are the CORRECT outcomes, not failures. Detecting it
        # from the base rather than a flag means the caller cannot get it wrong.
        # ⚠ update_mode is now PER DRIVER, not global. Deciding it from "is ANY of our parcels in the
        # base" was the sharp edge for the combined ROM: injecting the eSATA parcel on top of a ROM
        # that already carries EHCI would read as "this is an update" and then fail the genuinely
        # new parcel as a duplicate. Each driver is judged on whether ITS OWN parcel is in the base.
        for d in drivers:
            d['update'] = any(f.startswith(p) for f in bp for p in d['prefixes'])
        upd = [d['name'] for d in drivers if d['update']]
        new_d = [d for d in drivers if not d['update']]
        if upd:
            print('MODE: the base already carries the %s parcel(s) — verifying those as a DRIVER UPDATE,'
                  % ', '.join(upd))
            print('      so no new parcel and no Parcelfile change are expected for them.')
        expected_new = sorted(d['parcel'] for d in new_d)
        if added == expected_new:
            if expected_new:
                print('PASS  2. exactly the expected parcel(s) added: %s' % ', '.join(expected_new))
            else:
                print('PASS  2. update: no parcel added, so no entry was duplicated')
        elif not added and expected_new:
            fails.append('NO parcel was added — expected %s (the driver never got injected)'
                         % ', '.join(expected_new))
        else:
            unexpected = [a for a in added if a not in expected_new]
            absent = [e for e in expected_new if e not in added]
            if unexpected:
                fails.append('unexpected parcel(s) added: %s%s' % (', '.join(unexpected),
                             ' (an update that DUPLICATED an entry?)' if upd else ''))
            if absent:
                fails.append('expected parcel(s) never added: %s' % ', '.join(absent))

        # 3 — shared parcels must be untouched.
        # ⚠ `Parcelfile` is the parcel INDEX, not a parcel, and appending our entry to it is the whole
        # injection mechanism — so it MUST differ. Checking it as "byte-identical" was a false positive in
        # the first cut of this script. What matters is that the change is strictly ADDITIVE: every line the
        # base had must survive, and the only new lines are ours.
        diff = []
        for f in sorted(set(bp) & set(op)):
            if f == 'Parcelfile':
                continue
            if any(d['update'] and f.startswith(p) for d in drivers for p in d['prefixes']):
                continue      # our own parcel is SUPPOSED to change in an update
            fb, fo = path.join(b, 'Parcels.src', f), path.join(o, 'Parcels.src', f)
            if path.isdir(fb):
                r = subprocess.run(['diff', '-rq', fb, fo], capture_output=True)
                if r.returncode:
                    diff.append(f + '/')
            elif open(fb, 'rb').read() != open(fo, 'rb').read():
                diff.append(f)
        if diff:
            fails.append('shared parcels CHANGED (we should not have touched these): %s' % ', '.join(diff))
        else:
            print('PASS  3. every shared parcel byte-identical (Parcelfile checked separately)')

        # 3b — Parcelfile must be a strict append of our two lines.
        pb_, po_ = path.join(b, 'Parcels.src', 'Parcelfile'), path.join(o, 'Parcels.src', 'Parcelfile')
        if path.isfile(pb_) and path.isfile(po_):
            lb = [l.rstrip() for l in open(pb_, errors='replace') if l.strip()]
            lo = [l.rstrip() for l in open(po_, errors='replace') if l.strip()]
            lost = [l for l in lb if l not in lo]
            new = [l for l in lo if l not in lb]
            ours = [l for l in new if any(p in l for d in drivers for p in d['prefixes'])]
            if lost:
                fails.append('Parcelfile LOST %d base line(s) — the index was rewritten, not appended to: %s'
                             % (len(lost), lost[0][:70]))
            elif not new_d:          # every selected driver was an update: expect NO new lines
                if new:
                    fails.append('this is an update, but Parcelfile gained line(s): %s'
                                 % [l[:70] for l in new])
                else:
                    print('PASS  3b. update: Parcelfile unchanged, every base line intact')
            elif not new:
                fails.append('Parcelfile gained no lines — the parcel entry was never added')
            elif len(new) != len(ours):
                fails.append('Parcelfile gained line(s) that are not ours: %s'
                             % [l[:70] for l in new if l not in ours])
            else:
                print('PASS  3b. Parcelfile is a strict append of our %d line(s), every base line intact'
                      % len(ours))

        # 4-6 — the three big non-parcel components. A lost resource fork shows up here first.
        for n, label in (('SysEnabler', 4), ('Bootscript', 5), ('MacOS.elf', 6)):
            if n not in bs:
                # ★★ A BROKEN BASE MUST NOT YIELD A PASSING OUTPUT. This compares output-to-base, so if the
                # base is ALREADY missing SysEnabler — i.e. its resource fork was lost before we ever saw it —
                # then "unchanged from the base" is true and useless: both are unbootable. That is exactly the
                # mdd-original-rom case (build trap #1), and an earlier version of this script passed it.
                # SysEnabler is where a NewWorld ROM keeps its enabler, so its absence is disqualifying.
                if n == 'SysEnabler':
                    fails.append('SysEnabler is missing from the BASE as well as the output — this base ROM has '
                                 'already lost its resource fork, so the result cannot boot no matter what we '
                                 'inject. Get a complete copy of the ROM. (If some variant legitimately has no '
                                 'SysEnabler, this check needs revisiting — but every NewWorld ROM seen so far '
                                 'has one.)')
                else:
                    warns.append('%s absent from the BASE too — nothing to compare' % n)
                    print('WARN  %d. %s not in the base dump' % (label, n))
            elif n == 'SysEnabler' and bs[n] == 0:
                # ★★ EMPTY IS AS BAD AS MISSING — UNLESS THE FORK ITSELF PROVES OTHERWISE. The escape hatch
                # this check reserved ("if some variant legitimately has no SysEnabler, this check needs
                # revisiting") was CASHED IN on 2026-08-11: the 8.7 variant (2001-11-07, "Mac OS 9.2.2
                # Update SMI", the B&W's retail ROM) legitimately has NO enabler — enablers teach the OS
                # about machines it does not know, and retail 9.2.2 already knows its machines. The machine
                # BOOTS from that exact file. The discriminator between "legitimately enabler-less" and
                # "fork was lost" is the FORK ITSELF: a genuine retail fork dumps ~3.5 KB of the ROM file's
                # own resources (vers "Mac OS ROM 8.7", STR warnings...); a lost fork dumps nothing or a
                # stub. docs/BW-ROM-INTAKE.md carries the full decode. So: require a non-trivial base fork
                # AND that the output's fork is byte-identical to it.
                b_rd = path.join(b, 'SysEnabler.rdump'); o_rd = path.join(o, 'SysEnabler.rdump')
                b_rds = path.getsize(b_rd) if path.isfile(b_rd) else 0
                if b_rds < 1000:
                    fails.append('SysEnabler is EMPTY and the base resource fork is trivial (%d bytes of '
                                 'rdump) — this base lost its fork. A genuine enabler-less retail base '
                                 'still dumps ~3.5 KB of its own resources. Get a complete copy.' % b_rds)
                elif not path.isfile(o_rd) or open(b_rd, 'rb').read() != open(o_rd, 'rb').read():
                    fails.append('enabler-less base, but the OUTPUT resource fork differs from the base — '
                                 'the build modified a fork it must never touch (the h23 class).')
                else:
                    print('PASS  %d. SysEnabler empty in base AND output, fork byte-identical '
                          '(enabler-less RETAIL base, boot-proven variant 8.7)' % label)
            elif n not in os_:
                fails.append('%s is MISSING from the output (base had %d bytes) — the classic '
                             'dropped-resource-fork symptom' % (n, bs[n]))
            elif bs[n] != os_[n]:
                fails.append('%s changed size: base %d -> output %d' % (n, bs[n], os_[n]))
            else:
                print('PASS  %d. %s present and unchanged (%d bytes)' % (label, n, bs[n]))

        # 7 — the universal tell.
        if not path.isdir(base_in) and not path.isdir(out_in):
            db, do = path.getsize(base_in), path.getsize(out_in)
            if do < db:
                fails.append('output is SMALLER than the base (%d vs %d, %d KB lost) — content was '
                             'dropped' % (do, db, (db - do) // 1024))
            else:
                print('PASS  7. output no smaller than base (grew %d KB)' % ((do - db) // 1024))
        else:
            print('SKIP  7. size check needs two files (a dump directory was given)')

        # 8 — the ROM must carry the driver(s) we believe it does. One cmp PER driver: with two
        # parcels, checking only one would let a stale or wrong second driver ship unnoticed, which
        # is precisely the "the thing you edited is NOT what gets shipped" trap this check exists for.
        for d in drivers:
            emb, drv = path.join(o, 'Parcels.src', d['parcel']), d['pef']
            if not path.isfile(emb):
                fails.append('no %s in the output to compare (%s)' % (d['parcel'], d['name']))
            elif not path.isfile(drv):
                warns.append('%s PEF not found at %s — skipped the cmp' % (d['name'], drv))
                print('WARN  8. %s PEF not found, cmp skipped' % d['name'])
            elif open(emb, 'rb').read() != open(drv, 'rb').read():
                fails.append('the embedded %s PEF does NOT match %s' % (d['name'], drv))
            else:
                print('PASS  8. embedded %s PEF cmp-clean against %s'
                      % (d['name'], path.basename(drv)))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print()
    for w in warns:
        print('WARN: %s' % w)
    if fails:
        print('RESULT: %d CHECK(S) FAILED — do NOT install this ROM' % len(fails))
        for f in fails:
            print('  FAIL: %s' % f)
        return 1
    print('RESULT: all checks passed — structurally sound.')
    print('        (Structural only. It says the ROM is well-formed and carries our driver; it cannot')
    print('         say the machine will boot it, or that the EHCI node matches on that hardware.)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
