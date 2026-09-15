#!/bin/bash
# package-probe-dist.sh — turn a Retro68 build .bin into artifacts a STRANGER can actually open.
#
# WHY THIS EXISTS. Retro68's `Rez -o file.bin` writes a MacBinary header whose CRC (bytes 124-125)
# strict decoders REJECT: Apple's /usr/bin/macbinary ("CRC does not verify"), The Unarchiver, and
# current StuffIt Expander all refuse it. The user's own OS 9 StuffIt tolerates it, so a build can
# pass every local test and still be unopenable for a forum tester. That is why the dev loop may
# stage a raw .bin but anything handed to a community member goes through here first.
#
# ⚠ A .sit is NOT the fix and never was. BinHex is: .hqx is pure 7-bit ASCII, survives any transfer
# or forum attachment, needs no archiver, and StuffIt always decodes it. Ship BOTH, lead with .hqx.
#
# Type, creator and Finder flags are READ FROM THE SOURCE and reapplied, never invented, so this
# works for any Retro68 artifact and cannot silently change an app's identity.
#
# Usage:  scripts/package-probe-dist.sh <built .bin> <output dir> [output basename]

set -eu
SRC="${1:?path to the Retro68-built .bin}"
OUT="${2:?output directory}"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT

read -r NAME TYPE CREATOR FLAGS <<<"$(python3 - "$SRC" <<'PY'
import sys, struct
d = open(sys.argv[1], 'rb').read()
if len(d) < 128:
    raise SystemExit('not a MacBinary file: shorter than a header')
nlen = d[1]
name = d[2:2+nlen].decode('mac-roman')
print(name, d[65:69].decode('mac-roman'), d[69:73].decode('mac-roman'), '0x%02x' % d[73])
PY
)"
BASE="${3:-$NAME}"

# Rebuild a real forked file from the MacBinary. Both forks matter: for a PPC 'cfrg' build the PEF
# lives in the DATA fork and only the resources are in the resource fork, so reading from offset 128
# as "the resource fork" would silently drop the executable. Forks are padded to 128-byte multiples.
python3 - "$SRC" "$TMP/$BASE" <<'PY'
import sys, struct
src, dst = sys.argv[1], sys.argv[2]
d = open(src, 'rb').read()
dlen = struct.unpack('>I', d[83:87])[0]
rlen = struct.unpack('>I', d[87:91])[0]
dstart = 128
rstart = 128 + ((dlen + 127) // 128) * 128
if rstart + rlen > len(d):
    raise SystemExit('truncated MacBinary: forks run past end of file')
open(dst, 'wb').write(d[dstart:dstart+dlen])
open(dst + '/..namedfork/rsrc', 'wb').write(d[rstart:rstart+rlen])
print('  data fork %d bytes, resource fork %d bytes' % (dlen, rlen))
PY

echo "  type '$TYPE' creator '$CREATOR' flags $FLAGS (read from the source, not invented)"
/usr/bin/SetFile -t "$TYPE" -c "$CREATOR" "$TMP/$BASE"

mkdir -p "$OUT"
/usr/bin/macbinary encode -t 2 "$TMP/$BASE" -o "$OUT/$BASE.bin" -n
/usr/bin/macbinary probe "$OUT/$BASE.bin"
/usr/bin/binhex encode "$TMP/$BASE" -o "$OUT/$BASE.hqx" -n
/usr/bin/binhex probe "$OUT/$BASE.hqx"

# VERIFY, do not assume: decode each artifact back and compare BOTH forks against the source.
# A packaging step that corrupts a fork is exactly the failure this script exists to prevent.
python3 - "$SRC" "$OUT/$BASE.bin" "$OUT/$BASE.hqx" "$TMP" "$BASE" <<'PY'
import sys, struct, subprocess, os, filecmp
src, binp, hqxp, tmp, base = sys.argv[1:6]
d = open(src, 'rb').read()
dlen = struct.unpack('>I', d[83:87])[0]
rlen = struct.unpack('>I', d[87:91])[0]
rstart = 128 + ((dlen + 127) // 128) * 128
want_data = d[128:128+dlen]
want_rsrc = d[rstart:rstart+rlen]
ok = True
for label, path, tool in (('MacBinary', binp, 'macbinary'), ('BinHex', hqxp, 'binhex')):
    out = os.path.join(tmp, 'rt_' + label)
    os.makedirs(out, exist_ok=True)
    subprocess.run(['/usr/bin/' + tool, 'decode', path, '-o', os.path.join(out, base), '-n'],
                   check=True, capture_output=True)
    got_d = open(os.path.join(out, base), 'rb').read()
    got_r = open(os.path.join(out, base) + '/..namedfork/rsrc', 'rb').read()
    dok, rok = got_d == want_data, got_r == want_rsrc
    ok = ok and dok and rok
    print('  %-10s round-trip: data %s, resource %s'
          % (label, 'OK' if dok else 'MISMATCH', 'OK' if rok else 'MISMATCH'))
raise SystemExit(0 if ok else 'ROUND-TRIP FAILED -- do NOT ship these artifacts')
PY

echo "OK: $OUT/$BASE.bin (MacBinary II, valid CRC) and $OUT/$BASE.hqx (BinHex)"
