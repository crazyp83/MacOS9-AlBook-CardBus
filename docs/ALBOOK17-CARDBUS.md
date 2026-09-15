# CardBus on the 17-inch aluminium PowerBook G4 under Mac OS 9

Research record, 2026-09-06. Question asked: the 17" AlBook has a CardBus slot, it is reported dead
under the MacOS9Lives patched ROM, and we now know more about OS 9 CardBus than anyone. Could it be
restored, and how?

**Answer: yes, and the mechanism is now known rather than guessed.** Two gates in Apple's own ROM
reject the machine's controller. Both are visible in the binaries on this disk, and each has a
candidate patch of a few bytes. What is not yet known is whether the silicon underneath cooperates,
and that is a hardware question no amount of reading will settle.

---

## 1. What is actually wrong

### The hardware

| | Controller | PCI ID | In Apple's OS 9 whitelist? |
|---|---|---|---|
| PowerBook G4 Titanium 15" (867 MHz / 1 GHz) | TI **PCI1410A** | `104c:ac50` | **yes** |
| PowerBook G4 17" aluminium | TI **PCI1510A** | `104c:ac56` | **no** |

Both from Apple's own developer notes. The Titanium row is our positive control: it is the machine
the CardBus USB 2.0 work was developed on, and its slot works.

The 17" aluminium is not OS 9 bootable as shipped (EveryMac: Classic only), so any OS 9 on it is
already running the MacOS9Lives modified iMic ROM. On that ROM, DieHard's report in macos9lives
topic 3912 is `Cardbus Appears "dead"`, later confirmed as `CardSlot (Cardbus) also appears to be
"Dead"`. Nobody in that thread mentions Card Services or PCMCIA, so the slot has been observed
dead but never diagnosed.

### Gate 1 — the ROM parcel table never matches the node

`tbxi dump` on three different Mac OS ROM files (8.7f0 from the B&W base, 9.6f1 generic, 10.2f1 from
the MDD, which is the last one Apple shipped) produces the same two entries and no others:

```
prop flags=0x0000c a=pci104c,ac1a b=cardbus
        ndrv flags=0x00016 name=driver,AAPL,MacOS,PowerPC src=ti1210-1.0d1.pef.lzss
        nlib flags=0x10094 name=PCCard src=PCCard.pef.lzss

prop flags=0x0000c a=pci104c,ac50 b=cardbus
        ndrv flags=0x00016 name=driver,AAPL,MacOS,PowerPC src=ti1210-1.0d1.pef.lzss
        nlib flags=0x10094 name=PCCard src=PCCard.pef.lzss
```

`flags=0x0000c` means, per tbxi's own decoding of the parcel format, *match this node if
`device_type` == the `b` field **and** `compatible` contains the `a` field*. So the ROM attaches the
socket driver to `pci104c,ac1a` (TI PCI1210) and `pci104c,ac50` (TI PCI1410). `pci104c,ac56` is in
no ROM Apple ever shipped.

⚠ **The consequence is larger than "no socket driver".** The `nlib name=PCCard` child rides on the
same parcel. `PCCard.pef` **is** Card Services. No matching node means the Card Services library is
never registered either, so it is not that CardBus enumerates and finds nothing: the entire PC Card
software stack is absent. That is exactly what "dead" looks like from the Finder.

### Gate 2 — the driver has its own whitelist, and it is stricter than the ROM's

`ti1210-1.0d1.pef` is 18,584 bytes. Extracted, run through `pef2elf`, and disassembled, its
initialisation path calls one function before it touches anything:

```
    ExpMgrConfigReadWord(node, 0x00, &vendor)
    ExpMgrConfigReadWord(node, 0x02, &device)
    r3 = -9070                       ; the failure return, set before the tests
0x800032e0  cmpwi   r4, 0x104c       ; vendor must be Texas Instruments
0x800032e4  bne     fail
0x800032ec  li      r4, 0xac1a       ; PCI1210
0x800032f8  beq     ok
0x800032fc  li      r4, 0xac1e       ; PCI1211   <-- never bound by any parcel
0x80003308  beq     ok
0x8000330c  li      r4, 0xac50       ; PCI1410
0x80003318  bne     fail
    ok:  r3 = 0
```

Called from `0x800000d8`, immediately after `RegistryEntryIDCopy` and immediately before the driver
writes `0x0007` to the PCI command register. So it is the first thing the driver does and it gates
everything.

Three facts about this function that make it a good patch target:

1. **It is a pure predicate.** It reads config space into stack locals, compares, returns 0 or
   -9070. It stores nothing. There is no second, later use of the device ID anywhere in the
   binary: `ac1a`, `ac1e`, `ac50` and `104c` each occur exactly once in the whole file, all four
   inside this one function. **The driver's only device-ID dependence is this accept/reject test.**
2. **`0xac1e` (PCI1211) is dead weight.** It appears in no parcel table in any of the three ROMs, so
   in every ROM Apple shipped that branch is unreachable. It is a free slot.
3. **All three immediates sit in the PEF code section** (0x80..0x4338), which is stored
   uncompressed. The *data* section is PEF pattern-compressed, which matters below.

The driver is byte-identical between the 8.7f0 and 10.2f1 ROMs apart from four bytes at 0x10..0x13,
the PEF timestamp. One binary, unchanged across the entire NewWorld era, driving two generations of
TI silicon.

### Why this is a good sign rather than a bad one

The driver imports `ExpMgrConfigRead/Write{Byte,Word,Long}` from PCILib, `CreateInterruptSet` /
`InstallInterruptFunctions` from DriverServicesLib, and `CSReportStatusChange` from PCCard, and it
reads `AAPL,address`, `assigned-addresses`, `bus-range`, `driver-ist` and `AAPL,zoomed-video` off
the node. That is a generic Yenta socket driver with no chip-specific machinery: config space,
a memory-mapped socket register block from a BAR, an interrupt set, and a callback into Card
Services. It publishes itself as service category `'pccd'`, type `'sock'`.

The PCI1410 and PCI1510 are the same programming model. Linux corroborates the direction of the
difference: `yenta_socket.c` maps the 1410 to `ti1250_override()` and the 1510 to
`ti12xx_override()`, and `ti1250_override()` is literally *"adjust the diagnostic register at 0x93,
then call `ti12xx_override()`"*. The 1410's setup is a **superset** of the 1510's. A driver already
correct for the harder part is a plausible fit for the easier one.

---

## 2. What Apple's own shipping practice proves about delivery

The Mac OS 9.2.2 universal install image contains a `cfrg` listing these fragments in one extension
file:

```
pccard-serial0  ndrv  "PCCard Serial Driver"
pccard-sram     ndrv  "PCCard SRAM Driver"
pccard-ata      ndrv  "PCCard AIM"
ti1130          ndrv  "TI1130 Driver"          <--
DefaultPCCardEnabler ndrv "MacOS DefaultPCCardEnabler"
```

**`ti1130` is a CardBus socket driver shipped as an `ndrv` inside an ordinary extension file.** For
the older TI PCI1130/1131 parts, Apple delivered socket services from the System Folder. For the
newer PCI12xx/14xx parts they moved it into the ROM as a parcel.

Searching the whole 607 MB image, `ti1210` occurs three times and every occurrence is inside a Mac
OS ROM file (the surrounding bytes are LZSS-fragmented parcel data). **There is no file-based copy
of `ti1210` anywhere in OS 9.** On the 17" AlBook, therefore, every piece of CardBus lives in the
ROM, behind a gate that is shut.

The useful half of that finding: Apple established the precedent that a socket driver can live in a
file. An extension carrying a patched `ti1210` is the shape Apple already used, not an invention.

---

## 3. Routes

### Route A — restore Apple's stack (this is the one that restores *CardBus*, not just our card)

Both gates must be opened; either alone does nothing.

**A1. The driver whitelist.** Change one immediate at file offset **13180** (0x337C) in
`ti1210-1.0d1.pef`, `38 80 ac 1e` -> `38 80 ac 56`. Two bytes. It repurposes the provably unreachable
PCI1211 branch, so no working machine loses a branch it was using. No instruction is added or
removed, nothing moves, no relocation changes, and the container does not grow, so the `cfrg`
length trap does not apply. The `li`/`addis r4,r4,1` idiom that materialises the constant works
unchanged for `0xac56` because bit 15 is set in both values.

**A2. The binding.** Two vehicles:

- **A2-ROM.** Add a third parcel, `a=pci104c,ac56 b=cardbus`, with the same two children, and
  `tbxi build`. This is what the community already does and how they already distribute for this
  machine, so it reaches users through an existing channel.
- **A2-EXT.** Ship the patched driver in an extension and bind it ourselves with
  `InstallDriverFromMemory` + `OpenInstalledDriver` against the CardBus node, which is the exact
  mechanism the CardBus EHCI extension already uses in production. This layers on any ROM and
  matches the standing preference for extension-only deliverables.
  ⚠ Card Services must also be present. `PCCard.pef` would have to be registered as a CFM shared
  library so the driver's import of `CSReportStatusChange` resolves. Unproven, and the main risk in
  this vehicle.

⚠ **Do not plan on editing `nameInfoStr`.** It is `ti1210` and it lives in the PEF's
pattern-compressed data section. Both vehicles above bind explicitly, so neither needs it changed.
This is the single detail that decides which route is cheap.

### Route B — bypass Card Services, extend our own extension

Drive the socket ourselves and configure the NEC card directly, with no Apple PC Card stack at all.
We already do most of this on the TiBook: raw type-1 config cycles, function enumeration, BAR
sizing and placement inside the bridge window, command-register control, and a fully polled EHCI so
no interrupt routing is needed. Missing: socket power-up and card reset through the Yenta socket
register block, and bus-number/window programming if Open Firmware has not already done it.

Bounded, and it reuses proven code. But it restores **our USB 2.0 card only** and nothing else ever
plugs into that slot again. It is the fallback if Route A dies on the silicon, not the first choice.

---

## 3a. The TiBook control run, 2026-09-06 (CardBusCompat 1.1)

The known-good machine, so that the AlBook log has something to be compared against rather than
interpreted alone.

```
  bridge vendor-id 0x0000104c      device-id 0x0000ac50    revision-id 0x00000002
  name         = cardbus
  device_type  = cardbus
  compatible   = ti1410 | pci104c,ac50 | cardbus-bridge
  model        = TXN,PCI1410-02
  bus-range    1 .. 5
  driver,AAPL,MacOS,PowerPC = PRESENT
  ORACLE PASSED   selector retries 0
```

**Gate 1 is confirmed on real hardware, not merely inferred from a ROM dump.** `device_type` is
exactly `cardbus`, `compatible` contains exactly `pci104c,ac50`, and the driver property is present:
the parcel matched, precisely as the parcel table said it would.

Three things in that output were not predicted and two of them change the plan.

**★ `compatible` carries THREE names, and one of them is generic.** `cardbus-bridge` is not
chip-specific: any Apple CardBus controller should carry it. The ROM's parcels match on
*compatible contains a*, so **a single parcel `a=cardbus-bridge b=cardbus` would match every CardBus
bridge on every machine**, with no need to know any particular controller's ID. That is a better
patch than adding `pci104c,ac56` one machine at a time, and it is safe by construction *because
gate 2 exists*: the parcel only offers the node, and the driver's own vendor/device whitelist still
decides whether to accept it, returning -9070 for silicon it does not know. The two gates, which
looked like two obstacles, turn out to compose into offer-and-accept.
⚠ Conditional on the AlBook carrying `cardbus-bridge` too. That is now the single most valuable
line in LarsG5's log.

**★ `model = TXN,PCI1410-02` settles chip identity from the machine itself.** The AlBook's log will
name its controller outright, so the PCI1510A attribution stops depending on Apple's developer note.

**`bus-range 1..5`** means Open Firmware assigned the bridge a secondary bus range before Mac OS 9
ever looked at it. If OF does the same on a machine where no socket driver ever binds, then bus
numbers and windows are already programmed there too, which removes a chunk of Route B's work.

⚠ **One correction to make about our own code.** The extension finds the config-address pair by
walking up from the card to "the first parent carrying `AAPL,address`". On the TiBook that walk
stops at the **CardBus bridge**, whose own `AAPL,address` is `0xf2009010` — not at the host bus. So
the extension is adding `0x800000` to a device BAR, and it works only because UniNorth aliases its
config-address pair across the window instead of decoding the low bits. Verified working (oracle
passed, zero selector retries) but undocumented and load-bearing. CardBusCompat 1.2 now prints the
whole parent chain so that a failure on another machine can be told apart from a different
config-cycle convention; the oracle deliberately still uses the extension's own rule, because a
probe that quietly uses a better rule would pass where the extension fails.

## 3b. The dry run, 2026-09-06 (CardBusCompat 1.5, Stor card inserted)

The TiBook with a card in the slot that Mac OS 9 publishes nothing for is the closest analogue to
the AlBook we can build, and getting the probe to survive it took four revisions. Each failure was
a false negative on a machine we know works, and each would have been the AlBook's answer:

| ver | what it reported | why it was wrong |
|---|---|---|
| 1.0 | `MACHINE: UNKNOWN`, "insert a card Mac OS 9 recognises" | impossible to satisfy where nothing is ever published |
| 1.2 | `MACHINE: NO`, "host bridge differs" | the walk began at the bridge's PARENT, skipping the only `AAPL,address` in the chain |
| 1.4 | `MACHINE: NO`, both bases `0xffffffff` | a **type-1** cycle cannot address bus 0, and the bridge is at bus 0 device 26 |
| 1.5 | `MACHINE: YES` | type-0 for bus 0, type-1 for the slot's bus |

The 1.5 result:

```
  subject bus 0x00000000   subject device 0x0000001a
  CANDIDATE 1 base 0xf2009010   cycle type: 0   raw 0xac50104c == trusted   PASSED
  CANDIDATE 2 base 0xf2000000   cycle type: 0   raw 0xac50104c == trusted   PASSED
  Both bases reach the same registers, which is the UniNorth aliasing, measured.
  SLOT sweep of bus 1: four functions, all 0x30381106, all class 0x000c0300
MACHINE:  YES - pair verified (type 0) AND a card answered a type-1 sweep: both cycle types work.
CARD:     PRESENT but UNPUBLISHED
```

**★ The sweep identified a card Mac OS 9 cannot see, which is the capability the AlBook run needs.**
The Stor is `1106:3038`, VIA, four functions, every one of them class `0c0300` — programming
interface `0x00` is **UHCI**. There is no `0c0320` function on it at all.

That explains a card this project has treated as haunted since the release testing. Mac OS 9's USB
stack is **OHCI only**: `OHCI` appears 26 times in the 9.2.2 install image, `EHCI` zero times, and
the single `UHCI` hit is coincidental bytes inside compressed data. So Mac OS 9 has no driver that
can ever bind to this card, and it is invisible by design rather than by malfunction. It is also
USB 1.1 throughout, so our own driver could never have helped it either.

**The CompUSA card is deliberately not identified.** It crashes the TiBook more consistently than
the Stor does, and the owner's call, 2026-09-06, is that the answer is not worth another boot. That
is right: nothing we are about to do is gated on knowing its chipset, and it ships to nobody.

⚠ Recorded honestly as an assumption rather than a finding. What is **known** is two data points:
the Stor is VIA UHCI, invisible and crashing; the SIIG is NEC OHCI+EHCI, working and has never
crashed once. What is **assumed** is that the CompUSA is a third non-NEC part behaving like the
first. Plausible, since almost every non-NEC USB 2.0 CardBus card of the era is VIA or ALi, but not
measured.

⚠ And the causal story is NOT established, which is the part worth not forgetting. Mac OS 9 has no
UHCI driver at all, so it should never have tried to bind to the Stor, yet the Stor still takes the
machine down. The crash is therefore something going wrong during Card Services enumeration, not a
driver binding badly, and that mechanism might apply to any unsupported card or might be specific
to these. Our extension is not implicated either way: the earlier A/B showed both cards destabilise
Mac OS 9 with the extension removed entirely.

★ It is now free if it ever happens anyway. The 1.5 raw sweep identifies any card in the slot
whether or not Mac OS 9 can see it, so if the CompUSA is ever inserted for some other reason, one
run answers this at no extra cost. No test needs to be planned for it.

⚠ **A wording defect this exposes, not yet fixed.** "PRESENT but UNPUBLISHED" is inferred from
finding no *OHCI-class* node under the bridge. A card Mac OS 9 published as some other class would
be mislabelled. It does not affect the AlBook, where nothing is published for anything because
Card Services is absent, so it is recorded as a follow-up rather than changed mid-sequence on a
validated instrument.

## 3c. CardBusCompat 1.5 validation matrix — complete, 2026-09-06

Every state the probe can meet on a machine with a CardBus slot, all on the TiBook, all passing.
The middle row is the one that matters: it is the AlBook's state, and it is the row that failed in
1.0, 1.2 and 1.4.

| slot state | subject | cycle | oracle | sweep | MACHINE | CARD |
|---|---|---|---|---|---|---|
| NEC card, published | card fn, bus 1 dev 0 | **1** | both bases `0x00351033` | 3 fns, `0c0310` ×2 + `0c0320` | YES | YES |
| Stor card, unpublished | bridge, bus 0 dev 26 | **0** | both bases `0xac50104c` | 4 fns, all `0c0300` UHCI | YES | PRESENT but UNPUBLISHED |
| empty | bridge, bus 0 dev 26 | **0** | both bases `0xac50104c` | nothing answered | YES, as far as an empty slot can show | NONE |

Both candidate bases pass in all three, so the UniNorth aliasing holds for a device BAR and a host
bus base alike, measured three times. Selector retries were 0 in every run.

⇒ **The probe is fit to hand to a stranger.** It answers with a card, without a card, and with a
card the operating system cannot see, and in the one case it cannot fully answer it says so in the
verdict instead of guessing.

## 3d. ★★ FIRST FIELD SIGHTING OF `ac56`, 2026-09-07 (macos9lives user `vectrex`)

An unsolicited log from a real machine, and it carries the one number this whole document is about:

```
--- MACHINE: is there a CardBus bridge? ---
  bridge vendor-id 0x0000104c
  bridge device-id 0x0000ac56          <-- TI PCI1510
  CardBus bridge FOUND.
```

**`104c:ac56` exists in the wild, under Mac OS 9, on somebody else's hardware.** Until now the
PCI1510 attribution rested on Apple's developer note for the 17-inch aluminium PowerBook. It is now
a measurement. The machine is not yet identified (1.0 does not print `model`, `name` or
`compatible`), so whether it is a 17-inch aluminium or another PowerBook with the same controller
is open, and it is the first thing to ask.

**⚠ And it is version 1.0, which cannot answer on this machine. By construction.** The rest of the
log is the exact dead end this file's section 3b was written about:

```
  No USB 1.1 function published UNDER THE BRIDGE.
  Cannot test: no card function is published, so there is no known-good answer to check
  the raw path against. Insert a CardBus card Mac OS 9 recognises and run this again.
MACHINE:  UNKNOWN
CARD:     NONE - no card detected in the slot.
```

Every line of that is wrong or unanswerable for the reason we already know: with `ac56` the ROM
binds no socket driver, so Card Services never loads, so **nothing is ever published for any card**,
so 1.0's oracle can never run and its instruction to "insert a card Mac OS 9 recognises" cannot be
satisfied on this machine at any time, with any card. `CARD: NONE` is not evidence the slot is
empty; 1.0 could not tell.

⇒ **This is the single best validation the 1.1 to 1.6 work could have received.** The failure was
predicted from a ROM dump, reproduced deliberately on our own TiBook with an unpublishable card,
and has now arrived unprompted from a stranger's machine in the exact predicted form. The four
false negatives fixed this session were not hypothetical.

⇒ **Action: ask `vectrex` to re-run 1.6**, which is already public. It answers with no published
card, identifies the machine from `model` and `compatible`, reads gate 1 directly off the
`driver,AAPL,MacOS,PowerPC` property, and sweeps the slot raw so "is a card present" gets a real
answer. Also worth asking whether a card was in the slot at all during this run, because 1.0's
`CARD: NONE` does not distinguish that.

## 3e. ★★★ `vectrex` RE-RAN ON 1.6, AND IT SETTLES THE CENTRAL QUESTIONS

2026-09-07. The first `ac56` machine measured properly. Machine model still not stated by its owner,
but every property we needed is here.

### Gate 1, confirmed on running hardware rather than inferred from a ROM dump

```
  device_type  = cardbus
  compatible   = pci104c,ac56 | cardbus-bridge
  driver,AAPL,MacOS,PowerPC = ABSENT
```

`device_type` is exactly `cardbus`, so the parcel's `b` field would match. `compatible` contains
`pci104c,ac56`, which appears in no Mac OS ROM Apple shipped. And the driver property is **ABSENT**:
the ROM looked at this node and declined it. That is the whole diagnosis, read off the machine.

### ★★★ `cardbus-bridge` IS PRESENT, so the universal patch is real

This was named as the single most valuable line the run could produce, and it is there. Compare:

| machine | `compatible` |
|---|---|
| TiBook (works) | `ti1410` \| `pci104c,ac50` \| **`cardbus-bridge`** |
| vectrex (dead) | `pci104c,ac56` \| **`cardbus-bridge`** |

**Both carry the generic name.** So a single added parcel, `a=cardbus-bridge b=cardbus`, would match
every CardBus bridge on every machine, with no per-controller enumeration, and gate 2 (the driver's
own vendor/device whitelist) still decides acceptance. Offer-and-accept, exactly as hoped. That is a
better fix than adding `pci104c,ac56` one machine at a time, and it is no longer conditional.

### The machine is capable: MACHINE YES, both bases, on the first try

```
  subject bus 0x00000000   subject device 0x00000013
  CANDIDATE 1 base 0xf2009010  cycle type 0  raw 0xac56104c == trusted  PASSED
  CANDIDATE 2 base 0xf2000000  cycle type 0  raw 0xac56104c == trusted  PASSED
```

⇒ **Unknown 2 is closed.** This machine's host bridge follows the UniNorth `+0x800000 / +0xC00000`
convention, the aliasing holds exactly as on the TiBook, and the addresses are even identical
(`0xf2009010` and `0xf2000000`). Zero selector retries. Nothing about the north bridge is an
obstacle.

⇒ And note what would have happened without this session's work: 1.0 could not have run this test at
all, and 1.4 would have read `0xffffffff` twice and reported `MACHINE: NO ... host bridge differs`.
Both wrong, on a machine that is fine.

### ⚠⚠ NEW FINDING, AND IT IS A REAL OBSTACLE: `bus-range` is ABSENT

```
  bus-range = (ABSENT)          (TiBook: 1 .. 5)
```

Open Firmware published **no secondary bus number range** for this bridge. That has two consequences
and one important ambiguity:

1. **The slot could not be swept.** The sweep needs a secondary bus number and takes it from
   `bus-range`, so `CARD: NONE PUBLISHED` here genuinely means "not determined", not "empty".
2. **It falsifies an assumption I recorded in section 3a.** From the TiBook's `bus-range 1..5` I
   wrote that Open Firmware assigns the bridge's bus numbers before Mac OS 9 looks, "which removes a
   chunk of Route B's work". On a machine where no driver binds, that is **not** in evidence.
3. ⚠ **But the causality is genuinely ambiguous and must not be guessed.** The `ti1210` driver
   imports `RegistryPropertyCreate` and the string `bus-range` appears in it. So `bus-range` may
   well be **created by the socket driver**, in which case its absence here is a *consequence* of
   gate 1 rather than an independent obstacle, and Route A would supply it. The TiBook cannot
   distinguish these, because there the driver ran.

⇒ **This is decidable, cheaply, and read-only:** the raw path is now proven on that machine, so read
the bridge's own config registers 0x18/0x19/0x1A (primary / secondary / subordinate bus) and the
memory and I/O windows. If Open Firmware programmed the hardware, the numbers are there whatever the
registry says. That single reading tells us whether Route B must do the whole bridge bring-up or
merely inherit it.

### Two smaller observations

- `model = TXN,PCIXXXX-00` and `revision-id 0` (TiBook: `TXN,PCI1410-02`, revision 2). Open Firmware
  did not resolve this part to a model name, so **the log does not independently confirm "PCI1510"**;
  that still rests on `ac56` from the PCI ID and Apple's developer note. Worth not overstating.
- The bridge is at bus 0 **device 19**, against 26 on the TiBook. Both are >= 11, so type-0
  addressing works on both, which is the guard the code already carries.

## 3f. The TiBook's bridge, read correctly at last (CardBusCompat 1.8, 2026-09-07)

1.7's dump was corrupted by a probe defect (data window indexed at `reg & 3` instead of `reg & 7`,
wrong since 1.0, invisible until 1.7 read a register with bit 2 set). 1.8 reads it properly:

```
  0x04 command/status      0x02100007   memory YES  I/O YES  bus master YES
  0x10 socket BAR0         0xa0000000
  0x18 bus numbers         0x40040100   primary 0, secondary 1, subordinate 4
  0x1c/0x20 mem window 0   0x90000000 .. 0x90002000     (8 KB)
  0x24..0x38               all zero     (no second memory window, no I/O windows)
  0x3c int/bridge control  0x040001ff   with card
                           0x04c001ff   with an EMPTY slot
  => PROGRAMMED
```

**★ The bridge control word changes with the slot, and it decodes exactly as it should.** Byte 0x3e-0x3f
is `0x0400` with a card in and `0x04C0` empty. The difference is bits 6 and 7:

| bit | Yenta name | meaning | empty | card in |
|---|---|---|---|---|
| 0x0400 | POSTEN | write posting | on | on |
| 0x0080 | INTR | route socket IRQ to PCI | **on** | off |
| 0x0040 | **CRST** | **hold the CardBus card in RESET** | **ASSERTED** | released |

That is Card Services doing its job: an empty socket is held in reset, and the reset is released when
a card is seated. It also means **the same register read twice returned different, physically
sensible values**, which is the best confirmation available that the `reg & 7` fix is right and the
dump is now real data rather than an echo of the selector.

⇒ **A useful consequence for the ac56 machines: CRST is readable from config space alone.** No
memory-mapped access and no Card Services needed. On a machine where no socket driver ever binds,
whether the socket sits with CRST asserted is a direct question about whether a card could power up
at all, and it can be decoded by eye from byte 0x3e of the `0x3c` dword in any log. **No probe
change is needed for that**, which is why 1.8 ships as it stands.

⚠ **`AAPL,address` is definitively NOT the socket register base.** BAR0 is `0xa0000000`; the
`AAPL,address` page is `0xf2009000`. The socket-state guard refused to dereference on exactly that
mismatch, which is the guard working for the right reason. It also finally explains why two
different machines with different bridge device numbers both report `0xf2009010`: whatever that
address is, it is not derived from this device's BAR. The config-cycle arithmetic that adds
`0x800000` to it works by UniNorth aliasing, as recorded in 3a, and not because it is a sensible
base.

## 3g. If the ROM were patched, would the EHCI stack just work there?

Asked 2026-09-08. Short answer: likely, and the case is much stronger than it was, but "the same way
as the TiBook" rests on one thing no amount of reading can settle.

**Already established, by measurement rather than assumption:**

- **Raw type-1 config access works on that machine.** vectrex's 1.6 run passed both candidate bases
  with zero retries. This was the unknown most likely to be fatal and it is closed.
- **The EHCI driver core is chipset-specific, not machine-specific.** It drives the NEC controller
  on the card. Same card, same silicon, same code path.
- **The CardBus build is FORCE_POLLED.** No interrupt routing at all, which deletes the largest
  class of per-machine risk. It is why this ported cleanly to CardBus in the first place.
- The bridge is a TI Yenta part from the same family, and `device_type` / `compatible` are shaped
  the same, so node searching and parcel matching behave identically.

**Must hold, and none of it is verified:**

1. ⚠ **`ti1210` must actually drive PCI1510 silicon.** Opening gate 2 lets it try; whether it works
   is a question about the chip. Linux's structure is encouraging, since `ti1250_override` (the
   1410's path) is `ti12xx_override` (the 1510's path) plus one diagnostic-register write, making
   the 1410's setup a superset. But those are Linux's needs, not Mac OS 9's, and MFUNC routing at
   config 0x8C is the specific worry: if Open Firmware leaves the pins as Mac OS X expects and the
   driver never touches 0x8C, the socket may never raise an interrupt. **This is the one item that
   only hardware can answer.**
2. **Card Services must publish the card's fn0 and fn1 the same way.** Our extension's trigger is
   exactly two or more NEC OHCI nodes. It should follow from 1, since it is the same Card Services
   code, but it follows only if 1 holds.
3. **The bridge memory window must be programmed and large enough for fn2's BAR.** The extension
   refuses to place a BAR outside the bridge's window, so it aborts safely rather than misbehaving,
   but it aborts. The TiBook's window is 8 KB at 0x90000000. What the AlBook has is exactly what
   1.9's bridge dump reports.

**★ One hazard checked and largely cleared.** Outstanding item 2, `bootmain.c` counting NEC OHCI
nodes anywhere in the Name Registry rather than under the bridge, would misfire on any machine with
built-in NEC USB: it would see the machine's own controller and try to bring up a card in an empty
slot. Apple's 17-inch developer note settles it for that model: *"The Intrepid IC implements three
independent USB controllers"*, USB 1.1 only, Apple silicon, so **vendor 0x106b and not NEC**. The
gate cannot be satisfied by the built-in ports there.
⚠ But that note covers the PowerBook5,1 and 5,3 generation. **The 2005 aluminium models have USB
2.0**, whose controller vendor we have not established, and we still do not know which aluminium
PowerBook vectrex has. `model` from 1.9 decides it. That is a second, independent reason that field
matters, beyond identifying the ROM.

⚠ **Restoring CardBus restores its failure modes too.** The Stor and CompUSA cards destabilise
Mac OS 9 during Card Services enumeration, with our extension removed entirely. Enabling Card
Services on a machine that currently has none brings that hazard with it. Not a reason to decline,
but a thing to say plainly in any release.

⚠ **None of the hardening carries over for free.** Surprise removal, card re-insert, sleep and wake,
and the dirty-volume window were all validated on the TiBook. On a new machine they are unrun.

⇒ **And if `ti1210` does fail on 1510 silicon, the project is not over.** Route B, our own extension
doing the socket work, needs exactly the raw config foundation that vectrex's machine has already
demonstrated.

## 3h. ⛔ HOW THIS GETS BUILT, AND IT IS NOT OVER A FORUM

Owner's constraint, 2026-09-08: *"the back-and-forth on a forum is never an ideal way to test and
troubleshoot a new build. The only reason I'm tolerating it here is because of the CardBus work
we've already proven."*

Right, and this session is the evidence. **CardBusCompat went 1.0 to 1.9 in one day, and all but
the last two versions were forced by defects invisible in the source that appeared only on
hardware**: an unsatisfiable instruction, a walk skipping the only usable address, a type-1 cycle
aimed at bus 0, a populated slot called empty, a FireWire card called unpublished, a config data
window indexed four bytes short for nine versions. Every one of those cycles ran on a machine in
the room with a two-minute turnaround. The same sequence over a forum would have taken months and
exhausted the tester by version three.

**So the work splits by kind, and only one kind travels:**

| kind | travels? | why |
|---|---|---|
| Read-only measurement (a probe, one run, one log) | **yes** | no risk, no skill needed, one round trip per question |
| Iterative development of a fix | **no** | the loop is the whole method, and it needs latency measured in minutes |

⇒ **Plan: finish the remote measurement, then stop.** 1.9 is designed to return everything in a
single run: model, ROM version, whether the bridge is programmed, CRST, and what is in the slot.
After that, no more should be asked of `vectrex` until there is something worth confirming rather
than something to try.

⇒ **Then decide how to get a fast loop before writing any patch.** Acquiring an aluminium PowerBook
is a legitimate answer and very likely a cheaper one than twenty forum round trips. Any `ac56`
machine would answer the `ti1210`-on-1510 question, which is the only remaining unknown that
hardware alone can settle.

⚠ **And the delivery vehicle interacts with this, which is an argument for Route A-EXT over
A-ROM.** A ROM patch is the worst possible thing to iterate remotely: boot-critical, a bad one
gives a grey screen, and recovery needs a working boot or a second Mac. An extension is recoverable
by shift-booting with extensions off. If anything ever must be iterated at a distance, it should be
the extension, never the ROM, even though the ROM route is otherwise the simpler of the two.

## 3i. ★★★★★ LarsG5's PowerBook5,1, 1.9, WITH AND WITHOUT A CARD. THE BEST CASE, EXCEEDED.

2026-09-08. Both runs. This is the result the whole investigation was aimed at.

```
  model      = PowerBook5,1
  compatible = PowerBook5,1 | MacRISC3 | Power Macintosh
  MacOSROMFile-version = 10.2f1
```

**★ The ROM is 10.2f1, which is the exact version dumped from the MDD for this work.** The parcel
table analysed in section 1 is, to the base version, *his* parcel table. The community modification
may have altered it, but it does not need to have: his own log already proves no parcel matched.
And it names the base a patch would be built against, which was the open question in 3g.

### The bridge is FULLY PROGRAMMED, by Open Firmware, with no socket driver anywhere

```
  0x04 command/status  0x02100007   memory YES  I/O YES  bus master YES
  0x10 socket BAR0     0xa0003000
  0x18 bus numbers     0x20010100   primary 0, secondary 1, subordinate 1
  0x1c/0x20 mem window 0x90000000 .. 0x9ffff000        <- 256 MB
  0x2c/0x30 I/O window 0x00001000 .. 0x00008ffc
  => PROGRAMMED
```

⇒ **The ambiguity in 3e is resolved, and in the favourable direction.** `bus-range`'s absence from
the Name Registry was a *registry* artefact, not a hardware one. Open Firmware assigned bus numbers,
a 256 MB memory window (the TiBook's is 8 KB), an I/O window, and enabled all three decodes, on a
machine where no socket driver has ever run. Nothing needs to bring this bridge up. It is up.

### ★★★★ AND THE CARD ANSWERS

```
--- SLOT: raw sweep of the bridge's secondary bus ---
  sweeping bus 0x00000001
  device 0 function 0   0x00351033   0c0310   USB 1.1 (OHCI)
  device 0 function 1   0x00351033   0c0310   USB 1.1 (OHCI)
  device 0 function 2   0x00e01033   0c0320   USB 2.0 (EHCI)
MACHINE:  YES - pair verified (type 0) AND a card answered a type-1 sweep: both cycle types work.
CARD:     NEC chipset present, but Mac OS 9 published nothing for it (raw sweep only).
```

**An NEC card, with its EHCI function at fn2, fully enumerable from Mac OS 9 on an aluminium
PowerBook, today, through the exact config path the shipping extension uses.** That single block
proves the socket is powered, the card is out of reset, the secondary bus forwards config cycles,
and our raw path reaches the card. Every hardware precondition is already satisfied.

⇒ And LarsG5 owns both halves: an `ac56` machine **and** a compatible NEC card.

### CRST is managed with no driver present

Bridge control, byte 0x3e of the 0x3c dword: **`0x0440` empty, `0x0400` with a card.** Bit 6 is
CRST. So the socket holds an empty slot in reset and releases it on insertion **with no Card
Services at all**, which means the TI bridge is doing card detect and reset in hardware rather than
Apple's driver doing it. Compare the TiBook, where Card Services additionally sets INTR (0x80) when
empty; that bit is the only difference between the two machines' behaviour.

### ⇒ WHAT THIS DOES TO THE TWO ROUTES

**Route B has collapsed in cost and is now the leading candidate.** In section 3 it was the fallback,
needing "socket power-up and card reset through the Yenta socket register block, and bus-number and
window programming if Open Firmware has not already done it". Open Firmware has already done all of
it. What remains for an extension-only USB 2.0 fix on this machine is:

| step | status |
|---|---|
| reach config space | ✅ proven on his machine, both cycle types |
| bridge configured, windows assigned | ✅ done by Open Firmware |
| socket powered, card out of reset | ✅ CRST released with a card in |
| enumerate the card | ✅ the sweep does exactly this |
| place fn2's BAR inside the bridge window | already shipping code, and 256 MB of room |
| bring up EHCI, block driver, polled | already shipping code |
| **detect the card** | ⚠ **the one real change** |
| **the pre-write oracle** | ⚠ **the other real change** |

⚠ **Both changes come from the same fact: nothing is published, so the two things that currently
depend on published nodes must be replaced.** `bootmain.c` gates on "two or more NEC OHCI nodes in
the Name Registry", which is zero here, so the extension does nothing today. And before it writes
anything it runs an oracle that compares raw reads against `ExpMgrConfigReadLong` on four registers
of those same published nodes, refusing to write if they disagree. With no published nodes there is
no trusted second opinion to check against, so that safety gate needs a different construction, not
merely deletion. ⛔ **Do not simply remove it**: it is what stands between a wrong base address and
writing a BAR into an innocent device.

**Route A is no longer on the critical path for USB 2.0**, though it remains the only route that
restores CardBus *generally*, for Ethernet cards and everything else. It still depends on
`ti1210` driving PCI1510 silicon, which nothing here tests.

## 3j. ★ OWNER'S DECISION, 2026-09-09: ROUTE A IS THE PRIORITY

*"I think there's a very real chance that LarsG5 could potentially want to use other non-USB CardBus
cards as well. In the spirit of hardware enablement of unsupported G4 machines, I think it makes
more sense to prioritize the ROM patch, rather than a single-scenario solution like Route B."*

Accepted, and vectrex's Adaptec SCSI card is the evidence: the very first stranger to run the probe
turned up with a card Route B can never serve. Route B enables one chipset of one card class; Route A
enables the slot. Route B is not deleted, it is demoted to the fallback it was in section 3, and the
sweep work already done stays valid because Route A needs the same raw config foundation.

### What was measured on this disk today, before any patch was written

| claim | status |
|---|---|
| 10.2f1 carries exactly the two cardbus parcels, `ac1a` and `ac50` | ✅ dumped and read verbatim |
| `ti1210-1.0d1.pef` is identical in 9.6f1 and 10.2f1 | ✅ `cmp` differs at **bytes 0x10..0x13 only**, the PEF timestamp |
| the gate-2 immediates are unique in the whole binary | ✅ `104c`, `ac1a`, `ac1e`, `ac50` occur **exactly once each**; `ac56` **zero** times |
| the driver depends on an interrupt | ✅ imports `CreateInterruptSet` / `InstallInterruptFunctions`, reads `driver-ist` |

⇒ **The gate-2 patch is base-independent.** The same two bytes, at the same offset, in every ROM
Apple shipped. And because each immediate occurs exactly once in 18,584 bytes, the patch can be
applied by *pattern* rather than by offset, which removes the class of error where a base ROM differs
slightly and a hard-coded offset lands somewhere innocent.

⚠ **Precise byte location, since section 3's wording invites an off-by-two.** The *instruction*
`li r4,0xac1e` = `38 80 ac 1e` begins at **13180 (0x337C)**. The two bytes that change are the
immediate at **13182 (0x337E)**: `ac 1e` -> `ac 56`.

### ⚠ REPLACE the ac50 parcel, do not ADD a third one

Section 3a proposed a generic `a=cardbus-bridge b=cardbus` parcel. It is still the right patch, but
the *insertion method* matters and the obvious one is wrong:

- ⛔ **Adding** a generic parcel alongside the existing two means a TiBook's node matches **both**
  `pci104c,ac50` and `cardbus-bridge`. Two parcels claiming one node, each carrying an `ndrv` and an
  `nlib`. Nothing in the parcel format says that is safe and nothing tests it.
- ✅ **Replacing** the `a=pci104c,ac50` parcel's match string with `a=cardbus-bridge`, and leaving
  `a=pci104c,ac1a` untouched, keeps exactly one parcel per node:

| machine class | before | after | tested by |
|---|---|---|---|
| PCI1210 `ac1a` | matches parcel 1 | **unchanged** | nobody owns one; left alone deliberately |
| PCI1410 `ac50` | matches parcel 2 | matches via `cardbus-bridge` | **the TiBook, locally** |
| PCI1510 `ac56` | no match | matches via `cardbus-bridge` | LarsG5 / vectrex |
| any other CardBus bridge | no match | offered, then **gate 2 returns -9070** | by construction |

The `ac1a` parcel is left alone for a specific reason: `cardbus-bridge` is measured in `compatible`
on `ac50` and `ac56` nodes, and on **no** `ac1a` node, because nobody in this project owns a PCI1210
machine. Replacing a match string on a machine class we cannot test would be trading a working
binding for an assumption.

### ⚠⚠ THE UNKNOWN THAT PRIORITISING ROUTE A PROMOTES: INTERRUPTS

This was not on the critical path while Route B led, and it is now, because the two routes differ on
exactly this point:

| | interrupt needed? |
|---|---|
| **Route B**, our extension | **no.** The CardBus build is FORCE_POLLED. This is why it ported cleanly. |
| **Route A**, Apple's stack | **yes.** `ti1210` reads `driver-ist` and calls `CreateInterruptSet` / `InstallInterruptFunctions`, and Card Services learns about insertion and removal from the socket interrupt. |

⇒ **Both gates could open and the slot could still do nothing**, if the AlBook's cardbus node carries
no usable interrupt specification. A socket driver that binds but never receives a status-change
interrupt is a socket that never notices a card.

⚠ **We have never looked.** CardBusCompat 1.9 does not dump `driver-ist`, `AAPL,interrupts` or
`interrupts` from the bridge node, so neither the TiBook logs nor the two field logs can answer it.
This is the single largest measurement gap and it is **read-only and free**.

### ⇒ THE PLAN, AND ITS POINT IS THAT ALMOST ALL OF IT RUNS IN THE ROOM

Section 3h's constraint stands: a ROM is the worst artefact to iterate at a distance. The resolution
is not to iterate it at a distance. **The TiBook is a real Route A test bed**, because the patch is
one transformation applied to a parcel table and a driver that are identical on both machines.

| step | where | answers |
|---|---|---|
| **P1.** CardBusCompat 2.0: dump `driver-ist`, `AAPL,interrupts`, `interrupts`, `assigned-addresses`, and TI config `0x80..0x9F` (MFUNC routing lives at 0x8C) | TiBook first, then one run each from LarsG5 and vectrex | the interrupt gap, and whether MFUNC is routed compatibly |
| **P2.** Build the patched ROM and boot it on the **TiBook** | ⭐ **in the room** | does the generic parcel bind? does the ROM still boot? does Card Services still run? does the SIIG card still work? |
| **P3.** Regression: `cbrel` extension + SIIG on the patched TiBook ROM | ⭐ **in the room** | did we break the shipped USB 2.0 path? |
| **P4.** Only then, one AlBook build | remote, **one** round trip | `ti1210` on 1510 silicon |

**P2 and P3 prove everything except the silicon question.** That is the whole value of the pivot:
the ROM route turns out to be *more* locally testable than expected, not less, because the TiBook is
a machine where CardBus currently works and can therefore detect a regression that a dead AlBook slot
never could.

⚠ **BLOCKER FOR P2, found today.** The TiBook runs **`MacOSROMFile-version = 9.3f1`**; LarsG5 and
vectrex both run **`10.2f1`**. Different base ROMs, and **9.3f1 is not on this disk**. So P2 needs
the TiBook's own `Mac OS ROM` file copied off it first. The patch transformation is base-independent
(the table above proves the driver is, and the two parcels are textually identical in 8.7f0, 9.6f1
and 10.2f1), so patching 9.3f1 for the TiBook and 10.2f1 for the AlBook is the *same* change twice,
not two changes.

### ✅ BLOCKER CLEARED, same day. The TiBook's 9.3f1 is on this disk and verified as a patch base

Copied from the Pi (`ROM Backups/TiBook ROM`) to `usb2-ehci/build/tibook-base/Mac OS ROM`, both forks.

| check | result |
|---|---|
| `MacOSROMFile-version` | **9.3f1**, matching the probe log from the machine |
| cardbus parcels | **textually identical to 10.2f1**: same two entries, same `deduplicate=1`, same children |
| resource fork | 593,809 bytes, 270 resources across 59 types, including the `gbly` enabler |
| SysEnabler | 184,608 bytes, extracted |
| **round trip, untouched** | **rebuilds to the exact original size, 2,782,478**, with **88** differing bytes |
| the MDD 10.2f1 control | same round trip, **80** differing bytes, **at the same byte offsets** |
| `.hqx` path (the shipping one) | resource fork survives **byte-identically** |
| ⚠ `vers` (1) | **absent**; only `vers` (2), which is the stock pattern. Keep it that way. |

⇒ **The 80-to-88-byte round-trip delta is a tbxi artefact, not damage.** It lands at the *same
offsets* in both ROMs, and every USB 2.0 ROM this project has shipped went through that same pipeline
from the MDD dump and booted. That is as much confidence as is available without booting one.

⚠ **Two tooling traps found the hard way, both worth remembering.**
1. **`ditto` silently dropped the resource fork.** Copy it explicitly via `..namedfork/rsrc` and
   `cmp` both forks. This is the exact loss `build-rom-hqx.py`'s docstring was written about.
2. ⛔ **`xattr -c` DESTROYS the resource fork**, because on macOS the fork *is* an xattr. It was run
   to clear a quarantine flag and it wiped 593 KB. The damage was invisible until a round trip showed
   the rebuild 184,632 bytes short, and it was briefly misread as a tbxi defect.
   ⇒ **Never run `xattr -c` on a forked file. And round-trip every base ROM untouched before
   patching it**, because that is the step that caught this.

⚠ Do not attempt to boot a 10.2f1 ROM on the TiBook as a shortcut. It may well work, but a failure
would be uninformative: it would not distinguish "the patch is wrong" from "this machine wants its
own ROM", which is precisely the ambiguity a control run exists to prevent.

⚠ **And the recovery path must be established before P2, not after.** A bad ROM is a grey screen.
The TiBook needs a known-good second boot volume carrying the stock 9.3f1, verified bootable, before
the first patched ROM is ever placed in a System Folder.

## 3k. ★★★★★ GATE 1 IS PROVEN ON HARDWARE. `cb1` BOOTS THE TiBOOK AND CARDBUS IS UNTOUCHED

2026-09-09. `MacOSROM.tibook-cb1.hqx`, built by `scripts/build-cardbus-rom.py` from the machine's own
stock 9.3f1, installed in the System Folder, booted first time.

**CardBusCompat 1.9 with the SIIG inserted returned a log BYTE-IDENTICAL to the stock-ROM baseline of
2026-09-08.** Every field: the oracle, both candidate bases, zero selector retries, the full bridge
config dump, bus numbers, the published nodes, the raw sweep.

```
  driver,AAPL,MacOS,PowerPC = PRESENT
  SOCKET:  BOUND - the ROM attached a socket driver to this bridge, so Card Services is running.
  CARD:    YES - NEC chipset with a USB 2.0 function. Supported.
```

Card Services is **running**, not merely bound: it published `pccard-pci1033,35` and both OHCI
functions, exactly as before.

⇒ **A parcel keyed on the generic `cardbus-bridge` name binds Apple's socket driver and loads Card
Services.** On this ROM the `pci104c,ac50` parcel does not exist any more and the surviving `ac1a`
parcel cannot match an `ac50` node, so `PRESENT` can only have come from `cardbus-bridge`.
⇒ And it does so with **zero regression, to the byte**, on a machine where CardBus already worked.

That is the single most important unknown in Route A, it is now closed, and it is the part that
generalises: it applies to every CardBus machine, not only the aluminium PowerBook.

⚠ **A design fault in my own experiment, recorded so it is not repeated.** I named
`driver,...= PRESENT` as the discriminator, and it is not one: the stock ROM produces it too. The run
could not distinguish "the generic parcel matched" from "the ROM was never replaced", and nothing in
the log identifies which ROM booted because we deliberately never stamp a version. It was closed
afterwards by the installed file's modification date, but that should have been designed in.
⇒ **A pass and a null result must not look the same. Check that before the run, not after.**

### What this run did NOT prove

- **Gate 2.** The TiBook is `ac50`, which is accepted by the third comparison whether the second one
  reads `ac1e` or `ac56`. The patch is inert here by construction, so this is a negative control that
  passed, not a demonstration.
- **`ti1210` on PCI1510 silicon.** Unchanged; only an `ac56` machine answers it.
- **The interrupt question in 3j.** Nothing has looked yet.

### ⚠⚠ AND A DELIVERY CONSTRAINT THAT CHANGES THE ALBOOK ARTEFACT

**We cannot hand `vectrex` or `LarsG5` a patched *stock* 10.2f1.** The PowerBook5,1 is not natively
OS 9 bootable, so both machines are already running the MacOS9Lives modified ROM; replacing it with
any stock ROM, patched or not, would stop OS 9 booting at all. Their `MacOSROMFile-version = 10.2f1`
is the version string *inside a modified file*, not evidence the file is stock.

⇒ **The patch must be applied to THEIR ROM, not to ours.** Two ways:
  - **Obtain the modified ROM** and patch it here. This is a read-only measurement request, not
    iterative development, so it is allowed under 3h. ⚠ It must arrive with **both forks** intact,
    which a forum upload makes easy to get wrong: a data-fork-only copy loses the enabler and cannot
    be built from. `.hqx` is the safe transport and is what we ship anyway.
  - Ship the patcher for them to run. Rejected: it needs Python and tbxi on a modern machine, and it
    puts a boot-critical transformation in the hands of someone who cannot verify the output.

⇒ ★ **The good news is that `build-cardbus-rom.py` is base-independent by construction.** It searches
for the parcel line and for a unique four-byte instruction, refuses if either is not found exactly
once, and verifies both survived the build. Pointing it at a modified 10.2f1 is the same one command.

### ⛔ AND A HARD CONSTRAINT: THERE IS NO IN-PLACE HEX PATCH. MEASURED.

The obvious way to avoid needing anyone's ROM is to ship a byte patch they apply themselves. It is
not possible, and the reason is in the parcel table:

```
src=ti1210-1.0d1.pef.lzss
3880ac1e occurs 0 times in the raw ROM file      (checked on both the TiBook's 9.3f1 and the MDD's 10.2f1)
```

**The socket driver is LZSS-compressed inside the parcel blob**, so the gate-2 instruction does not
exist as raw bytes anywhere in the file. Any patch must decompress and recompress, which means the
build happens here, on their actual base file. There is no way around obtaining it.

## 3l. ✅ P3 PASSED: the shipped USB 2.0 path survives the ROM change

2026-09-09. `cbrel` installed on the `cb1` ROM with the SIIG inserted: **USB 2.0 still mounts.**

Gate 2's patch is confirmed inert on `ac50` silicon, which was predicted by construction (an `ac50`
device is accepted by the third comparison whether the second reads `ac1e` or `ac56`) but is now
measured rather than argued.

⇒ ★★ **Everything Route A can be tested for locally now passes**: the generic parcel binds, Card
Services runs, the probe log is byte-identical to baseline, and USB 2.0 works on top of it. The
remaining unknowns are exactly the three an `ac56` machine must answer, and no more.

## 3m. WHERE THE MODIFIED ROM ACTUALLY LIVES, 2026-09-09

Searched, because a public file is better than a request to a tester. It is public, but not in a
form a script can fetch:

| source | what it has | usable? |
|---|---|---|
| Macintosh Repository | `Mac_OS_9.2.2_Unsupported_G4s.iso`, 530.34 MiB, SHA1 `5df0eec…` | ⛔ files over 100 MB need a **member account** |
| Macintosh Garden | `tbxi15.sit`, 2.22 MB, a **standalone** darthnVader ROM | ⛔ explicitly *"for iBook G4 only"* |
| Macintosh Garden | `Mac_OS_9.2.2_Universal_Install.iso`, 497 MB | ⛔ excludes *"PowerBook G4's manufactured after Nov, 2002"* |
| archive.org | the "Drag and install Universal" item | ⛔ same Universal variant, same exclusion |
| MacOS9Lives downloads board | presumably the right file | ⛔ requires a forum login |

⇒ **Modified by `darthnVader` of MacOS9Lives; ROM 10.2.1, which is the `10.2f1` both field machines
report.** The variants are **machine-tailored** (the Garden's is iBook-specific), and every one of
them reports the same version string, so **no probe log can tell us which variant a tester runs**.

⇒ **The owner has a MacOS9Lives account and can download it directly.** That is the cheapest path and
it needs no tester involvement. Failing that, one `.hqx` per tester settles it definitively.

## 3n. ★★★ THE MODIFIED ROM IS IN HAND, AND darthnVader's CHANGE IS ORTHOGONAL TO OURS

2026-09-09. The owner had `Mac_OS_9.2.2_Unsupported_G4s.iso` burned already and copied the ROM to the
Pi with both forks. `10.2f1`, dated 2014-11-12, data fork 2,796,822, resource fork 616,301.

### What darthnVader actually modified, diffed against stock 10.2f1

```
Bootscript   COMPATIBLE:  MacRISC   ->   MacRISC MacRISC2 MacRISC3 MacRISC4
             + 2dup " macrisc2" $= r> or >r
             + 2dup " macrisc3" $= r> or >r
             + 2dup " macrisc4" $= r> or >r
             abort -> clear
SysEnabler.rdump   differs
```

**And nothing else.** The `Parcelfile` is **byte-identical to stock** and `ti1210-1.0d1.pef` differs
from stock in **zero** bytes, timestamp included.

⇒ **The whole modification is the Open Firmware architecture gate.** He made the ROM loadable on a
MacRISC3 machine and stopped it aborting when the architecture does not match. He never touched the
parcel table, which is precisely why CardBus is dead there: the machine now boots, and the socket
driver's binding rule is still Apple's.

⇒ ★ **Our patch and his do not overlap at any byte.** He changed the boot gate, we change one parcel
match string and one driver byte. Verified after the build: `MacRISC MacRISC2 MacRISC3 MacRISC4` is
intact, all three `macrisc` checks are present, and line 104 still reads `clear`, not `abort`.

### `MacOSROM.albook-cb1.hqx`, built and falsified

```
round trip of the UNTOUCHED base   exact size, 79 differing bytes   (TiBook 88, MDD 80, same offsets)
recursive diff after patching      ONLY Parcelfile, ti1210-1.0d1.pef, and the recompiled Parcels blob
Parcelfile                         one line: a=pci104c,ac50 -> a=cardbus-bridge
ti1210-1.0d1.pef                   one byte at 13184: 0x1E -> 0x56
SysEnabler 185240, resource fork byte-identical, vers (2) intact, no vers (1)
```

md5 `0c80dd5a7eafd7b29efea0f538a8ef9e`, staged.

⚠ **It is the same transformation that P2 and P3 proved on hardware**, applied to a base whose only
difference from the one we tested is a boot gate we verified we did not disturb. That is the strongest
position this could be in without an `ac56` machine in the room.

⚠ **Still unproven, and unprovable here:** `ti1210` on PCI1510 silicon, and the interrupt question.
⇒ **So it ships together with CardBusCompat 2.0, in one round trip**: probe before installing, probe
after. A before/after pair on the same machine answers far more than either run alone, and if the
socket binds but nothing happens, the interrupt dump says why instead of leaving us guessing.

## 3o. ★★ CardBusCompat 2.0 BASELINE ON THE TiBOOK (cb1 ROM, SIIG in), 2026-09-09

The instrument works, and the reading immediately splits the interrupt question into two halves that
need different answers.

```
--- INTERRUPTS ---
  driver-ist         = 0x00169a00 0x00000013 0x00000000 0x00000000 0x00000000 0x00000000
  AAPL,interrupts    = 0x00000025
  interrupts         = 0x00000001
  interrupt-parent   = (ABSENT)
  assigned-addresses = 0x8100d044 0 0x00009010 0 0x00000004
                       0x8100d098 0 0x00009000 0 0x00000010
                       0x8200d010 0 0xa0000000 0 0x00001000
  AAPL,zoomed-video  = (EMPTY)
```

### ★ `driver-ist` is almost certainly the DRIVER'S OWN, and that resolves the 3e ambiguity

Its first cell is **`0x00169a00`, which is a RAM address**, not a device-tree value. Combined with
`ti1210-1.0d1.pef` importing `RegistryPropertyCreate` and containing the string `driver-ist`, the
reading is that **the socket driver creates this property when it initialises.**

⇒ **So `driver-ist` being ABSENT on an AlBook would be a CONSEQUENCE of gate 1, not a cause.** It
proves the driver never ran, which we already know. It is not evidence of an obstacle.

### ⇒ THE REAL DISCRIMINATOR IS `AAPL,interrupts` AND `interrupts`

Those two are Open Firmware device-tree properties, published when the Name Registry is built and
before any driver matching happens. `interrupts = 1` is the PCI interrupt pin (INTA);
`AAPL,interrupts = 0x25` is the resolved interrupt number, 37 decimal.

| what the AlBook log shows | what it means |
|---|---|
| `AAPL,interrupts` and `interrupts` **present** | ⇒ the interrupt path exists, the driver can install a handler, and this obstacle is closed |
| either **absent** | ⇒ a real obstacle, and the patch could bind a driver that never hears from the socket |
| only `driver-ist` absent | ⇒ expected and harmless, see above |

That is a sharper question than "are the interrupt properties there", and it is answerable from one
log.

### TI vendor registers, working PCI1410 with the socket driver bound

```
  0x80 system control  0x0064f062       0x8c MFUNC routing  0x00000072
  0x90 retry status 0xc0   0x91 card control 0x03   0x92 device control 0x40   0x93 diagnostic 0x61
  0x94 socket DMA 0    0x00000000       0x98 socket DMA 1   0x00009000
```

⚠⚠ **AND THIS BASELINE IS CONFOUNDED, WHICH MUST BE SAID BEFORE ANYONE COMPARES IT.** These were read
on a machine where Apple's socket driver **had already bound and initialised**, and that driver
writes configuration during init. So this is "after Apple's driver set it up". An AlBook reading
would be "as Open Firmware left it". **Those are not the same state**, and a difference between them
would not by itself mean the silicon or the firmware differs.

⇒ **A clean control is available and cheap, now that the ROM pipeline works: build a TiBook ROM with
the cardbus parcels REMOVED**, so the socket driver never binds, and read the same registers. That
gives the Open-Firmware-only state on silicon we know is good, which is the correct thing to compare
an AlBook against.
⇒ Not worth building until the AlBook log exists. If its registers look ordinary the confound never
mattered; it only needs resolving if they differ.

## 3p. ✅ 2.0 VALIDATED: stock and cb1 are BYTE-IDENTICAL under the wider instrument

2026-09-09. The same run repeated on the stock 9.3f1 ROM. **Byte-identical to the cb1 run**, including
both new sections.

⇒ **A stronger no-regression result than 1.9 could give.** 1.9 compared the socket binding, the
oracle and the card enumeration. 2.0 additionally compares the eight TI vendor registers and six
interrupt properties, and every one of them is unchanged by the patch. The interrupt numbers, the
MFUNC routing, the socket DMA registers and the assigned addresses are all exactly as the stock ROM
leaves them.

⇒ ★ **CardBusCompat 2.0 is fit to hand to a stranger.** It runs, it produces the new data correctly
on real hardware, and it has a validated baseline on a machine where CardBus works, which is what an
AlBook log needs to be read against.

⚠ It also removes half of the confound recorded in 3o: the TI registers do not depend on which ROM is
installed. They still depend on the socket driver having *run*, which is what the parcel-removal
control would settle, and that is still only worth building if the AlBook's registers differ.

## 3q. ★★★ WHAT ROUTE A ACTUALLY DELIVERS TO LarsG5, AND IT IS MORE THAN EXPECTED

Worth stating plainly, because it changes what the ROM is worth to him.

Once Card Services runs on his machine, his NEC card's fn0 and fn1 get **published as OHCI nodes in
the Name Registry**, exactly as the SIIG's do on the TiBook. And `bootmain.c`'s trigger is *"two or
more NEC OHCI nodes published"*, which that satisfies through the ordinary path.

⇒ **The already-shipped `cbrel` extension should work on his machine unmodified.** No sweep, no
Route B changes, no new build. The ROM restores the published nodes that the extension was always
written against.

⇒ So for LarsG5, patched ROM + existing `cbrel` = **genuine USB 2.0**, and every line of the Route B
sweep work becomes unnecessary for him. Route B stays as the fallback for a machine where the ROM
route fails, which is what section 3 said it was before the AlBook logs made it look like the
leading candidate.

⚠ **`vectrex` is a different case and his expectations must be set separately.** His card is Adaptec
SCSI. Mac OS 9 ships PC Card drivers for serial, SRAM and ATA, and **nothing for a CardBus SCSI
adapter**, so a working ROM gives him a live socket and a published, driverless card. That is the
whole of gate 1 and gate 2 proven, and it is a large result, but it is not a working SCSI disk. Say
so before he installs anything, not after.

## 3r. ★★★ FINAL REVIEW PASS BEFORE SHIPPING, 2026-09-09. It found something real.

Deliberately adversarial, aimed only at things not already checked. Two of the six turned up
material that changes what we know.

### ⚠⚠ 1. THE BOOTSCRIPT VERIFIES AN adler32 OF THE WHOLE IMAGE, AND STOCK ROMs `abort` ON FAILURE

Not noticed until now. Every Mac OS ROM's Forth boot script ends with:

```forth
1 load-base load-size 14 - adler32   load-base load-size + 12 - 12 ['] eval catch if
  2drop ." , bad checksum value" -1
 then
<> if
 ." , checksum error"
 abort                      \ <- STOCK.  darthnVader's modified ROM has `clear` here instead.
 then
```

It adler32s the image except the last 14 bytes, `eval`s the last 12 (` h# XXXXXXXX`, which tbxi
emits as a Forth comment) and compares. **A patched ROM with a stale checksum does not boot on a
stock script.** This was never a known hazard on this project and every ROM shipped so far passed it
by luck or by tbxi being correct. It is the latter:

| ROM | computed | stored | |
|---|---|---|---|
| stock 10.2f1 (MDD) | `0x198bf23f` | `0x198bf23f` | MATCH |
| stock 9.3f1 (TiBook) | `0xd46ad936` | `0xd46ad936` | MATCH |
| **`cb1`, ours** | `0x1704f410` | `0x1704f410` | **MATCH** |
| **iMic modified, the AlBook base** | `0x8b921979` | `0x198bf23f` | ⚠ **MISMATCH** |
| **`albook-cb1`, ours** | `0xb1a430e8` | `0xb1a430e8` | **MATCH** |

⇒ **tbxi recomputes it correctly, and Open Firmware itself proved that**: `cb1` booted the TiBook,
whose stock script `abort`s on a mismatch. That is verification by the machine, not by us.

⇒ ★ **And darthnVader's ROM carries STOCK 10.2f1's checksum, unchanged.** He edited the Bootscript
and never updated it, which is exactly why he also changed `abort` to `clear`. His ROM boots while
failing its own integrity check.
⇒ **So `albook-cb1` is MORE correct than the base it came from.** It restores the checksum his build
had lost, and it keeps his `clear`, so it passes the check and would boot either way.

### 2. The parcel CRC32 is recomputed over the PATCHED bytes

`ndrv flags=0x00016` has bit `0x04` set, which tbxi documents as "checksum enabled (crc32)". Had it
copied a stale value the ROM would carry a driver failing its own parcel checksum.
`parcels_build.py:165` computes `crc32` over `accum[child.ptr : child.ptr+child.packedlen]`, which is
the patched, recompressed data, and the deduplicated second reference points at the same bytes and
gets the same value. Correct.

### 3. The round-trip delta is now EXPLAINED, not merely observed

Of 79 differing bytes, **64 are `0x99`**, which `parcels_build.py:147` calls out as the only place
tbxi pads. Padding sits *between* children and the CRC covers only `packedlen`, so it is outside
every checksum. The remaining 15 are the two adler32 comment strings above. Nothing else differs.
That retires "an artefact at the same offsets, empirically benign" as a standing hand-wave.

### 4. Gate 2 disassembled, rather than argued from a previous session's notes

```
0x335c  li r3,0xdc92         -> 0xFFFFDC92 = -9070, the failure return, set before any test
0x3360  cmpwi r4,4172        -> 0x104C, Texas Instruments
0x3368  lhz r9,0x3a(r1)      -> r9 = the device ID
0x336c  li r4,0xac1a ; addis r4,r4,1 -> 0x0000AC1A ; cmpw r9,r4 ; beq +0x24 -> 0x339c
0x337c  li r4,0xac56 ; addis r4,r4,1 -> 0x0000AC56 ; cmpw r9,r4 ; beq +0x14 -> 0x339c   <== PATCH
0x338c  li r4,0xac50 ; addis r4,r4,1 -> 0x0000AC50 ; cmpw r9,r4 ; bne +0x08
0x339c  li r3,0              -> success
```

Confirms every claim section 3 made from an earlier disassembly: the pure predicate, the -9070, and
that the `li`/`addis` idiom materialises `0xAC56` correctly because bit 15 is set in both the old and
new immediates. **All three branch displacements are unchanged** and the new match lands on the
success path.

### 5 and 6. Two smaller ones, both clean

- **No other parcel references `ti1210-1.0d1.pef` or `PCCard.pef`.** Only the two cardbus parcels.
- **The `0x00010` "use only once" flag is NOT set**, so the generic parcel can match more than one
  cardbus node. A machine with two slots is handled.

### ⚠ THE ONE RISK THIS PASS CANNOT CLOSE

**Whether the testers run this exact iMic variant.** Machine-tailored modified ROMs exist and all
report `10.2f1`, so no log can identify which one either of them has. Managed, not eliminated: the
post tells them to back up first, the failure is a non-boot rather than damage, and OS X is
unaffected because it never reads this file.

## 3s. ★★★★★ `vectrex` RAN `albook-cb1`. IT BOOTS, AND GATE 1 OPENED ON REAL PCI1510 SILICON

2026-09-10. Before and after, same machine, CardBusCompat 2.0 both times. The one line the whole
investigation was aimed at:

```
  OLD ROM:  driver,AAPL,MacOS,PowerPC = ABSENT    SOCKET: NOT BOUND
  NEW ROM:  driver,AAPL,MacOS,PowerPC = PRESENT   SOCKET: BOUND
```

### What is now proven, on the target machine rather than by analogy

1. ⭐⭐ **The patched community ROM BOOTS a real PowerBook5,1.** Boot-critical artefact, remote
   tester, a base we could not boot ourselves, and it worked first time. That validates the whole
   pipeline at once: fork preservation, the recomputed adler32, and the claim that our patch does not
   disturb darthnVader's MacRISC gate.
2. ⭐⭐ **Gate 1 opened on `ac56`.** A parcel keyed on the generic `cardbus-bridge` name matched a TI
   PCI1510. That was the central claim and it is now measured where it matters.
3. ✅ **Zero regression.** Every other field in the log is identical before and after.
4. ✅ **The interrupt specification EXISTS**: `AAPL,interrupts = 0x1e`, `interrupts = 0x01`. The
   obstacle 2.0 was built to hunt is simply not there. That question is closed.

### ⚠ A CORRECTION: my `driver-ist` reading in 3o was WRONG, and the pair falsified it

I inferred from the TiBook that the socket driver creates `driver-ist`, because its first cell looked
like a RAM address. **vectrex's OLD log carries `driver-ist = 0x0010f4b0 ...` with NO driver bound at
all.** So Open Firmware creates it, and the value changing between boots is just where it landed.

⇒ The inference was single-sample and it was wrong. The before/after pair is what caught it, which is
the entire argument for asking for pairs.

### ★ MFUNC GENUINELY DIFFERS, AND THE CONFOUND IN 3o IS NOW RESOLVED

3o recorded that the TiBook's TI registers were read after Apple's driver had initialised, so they
could not be fairly compared against an untouched machine. **vectrex's TI registers are byte-identical
before and after the patch**, which means the socket driver does not write them at all. Both readings
are Open Firmware's, and the comparison is valid:

| | TiBook, works | AlBook |
|---|---|---|
| `0x80` system control | `0x0064f062` | `0x0844b060` |
| **`0x8c` MFUNC routing** | **`0x00000072`** | **`0x00001000`** |
| `0x91` card control | `0x03` | `0x00` |
| `0x92` device control | `0x40` | `0x66` |
| `0x93` diagnostic | `0x61` | `0x60` |

MFUNC is exactly the register named in 3g as the specific worry, and it differs. ⚠ Not decoded here,
deliberately, and a difference between a PCI1410 and a PCI1510 is not by itself a fault.

### ⛔ WHAT THIS DOES **NOT** PROVE, AND THE PROBE CANNOT SETTLE IT

**Gate 2 is still unproven, in either direction.** `driver,AAPL,MacOS,PowerPC` is created by the
**parcel** when it matches, which is gate 1. The driver's own vendor and device whitelist runs later,
when the Driver Loader initialises it, and a driver that loads and returns -9070 would leave this log
looking **exactly the same**.

⚠ **That is the same design fault as 3k, in a new place.** I named `PRESENT` as the discriminator
twice now, and twice it has been satisfied by the null hypothesis. A pass and a failure must not look
alike, and I did not check that before shipping 2.0.

**One signal leans negative, and it is not conclusive.** `bus-range`:

| | with a card | empty | after the patch |
|---|---|---|---|
| TiBook | present, 1..5 | **present, 1..5** | present |
| AlBook | absent | absent | **still absent** |

It is card-independent on the TiBook, and the `ti1210` driver both imports `RegistryPropertyCreate`
and contains the string `bus-range`. If the driver creates it, its continued absence means the driver
never got that far. ⚠ **But 3e's ambiguity is still open**: Open Firmware may simply not publish that
property on this machine, which would make its absence meaningless. Nothing here decides it.

**⛔ AND MY REASSURANCE THAT `PRESENT but UNPUBLISHED` IS HARMLESS WAS WRONG. THE PRECEDENT IS VOID.**

I wrote that the TiBook gave the same verdict with the unsupported Stor card while Card Services was
demonstrably running, so zero published nodes proves nothing. **Every Stor log is from probe 1.2,
1.4 or 1.5**, and those versions counted **only OHCI-class** nodes. That is precisely the defect
recorded as `OUTSTANDING.md` item 5a and fixed in 1.6:

> The CARD verdict inferred "Mac OS 9 published nothing" from finding no OHCI-class node under the
> bridge, so a card published as any other class was reported as unpublished.

⇒ **The 1.5 probe could not have seen a node for the Stor even if one existed.** "PRESENT but
UNPUBLISHED" there was a probe limitation, not a measurement, and I cited it as evidence against a
defect I had already documented and fixed myself.

**2.0 counts every descendant node of any class** (`nPublished`, before the separate OHCI search),
and on vectrex's machine it found **zero**. On the TiBook it finds five.

⚠ **So the honest lean is now the other way.** The TiBook's node is named `pccard-pci1033,35`, which
is literally `pccard-pci` plus the card's own vendor and device IDs. That naming needs no knowledge
of what the card is, which suggests the enabler publishes a node for **any** CardBus card it
enumerates, driver or no driver. If so, zero nodes means the socket was never enumerated.

⇒ **Two independent signals now point at gate 2 having rejected the PCI1510**: no published nodes of
any class, and `bus-range` still absent. Neither is conclusive alone and they share a common cause if
either is right, but they no longer point in different directions.

⚠ Still not proof. What is genuinely unmeasured is whether OS 9's enabler really does publish a node
for a driverless card. That is an inference from a naming convention, and this project has just been
bitten twice by inferences that felt this solid.

### ⛔ CORRECTION TO 3f AND 3i: THE INTR BIT IS **NOT** A CARD SERVICES FINGERPRINT

3f recorded the TiBook's bridge control as `0x04c0` empty against `0x0400` with a card, and 3i built
on it: *"Card Services additionally sets INTR (0x80) when empty; that bit is the only difference
between the two machines' behaviour."* I was about to turn that into a gate-2 discriminator that
needs no special card. **Reading the logs instead of the note killed it.**

| log | `0x3c` | slot |
|---|---|---|
| TiBook **1.8** empty | **`0x04c001ff`** | empty |
| TiBook **1.9** empty | **`0x044001ff`** | empty |
| TiBook 1.9 / 2.0, card in | `0x040001ff` | card in |
| LarsG5 1.9 empty | `0x044001ff` | empty |
| LarsG5 1.9, card in | `0x040001ff` | card in |

**The same register, the same machine, the same empty slot, read differently by 1.8 and 1.9**, and
the probe's code for that register did not change between those versions. So bit 0x80 varies between
boots, probably with whether a card was inserted and removed earlier in that session.

⇒ Two consequences, and both matter:
1. **INTR is not a stable signature of anything**, so it cannot discriminate gate 2.
2. **3i's claim was an artefact of comparing across probe versions** — a 1.8 TiBook reading against a
   1.9 LarsG5 reading. With 1.9 on both, the two machines are **identical**: `0x0440` empty, `0x0400`
   with a card, driver or no driver. That is the bridge hardware doing card detect and reset on its
   own, exactly as 3i concluded for LarsG5, and it turns out the TiBook is no different.

⚠ **The general lesson, and it has now cost two false leads in two days:** a number quoted in these
notes is worth less than the log it came from. Re-read the log.

### ⇒ THE DECISIVE TEST IS NOW LarsG5's, AND IT IS ALREADY IN FLIGHT

Only a card Mac OS 9 has a driver for can separate the two live hypotheses:

| hypothesis | what LarsG5's NEC card would show |
|---|---|
| gate 2 PASSED, and vectrex simply has no SCSI driver | the NEC card publishes as OHCI, and `cbrel` then gives USB 2.0 |
| gate 2 REJECTED the PCI1510 | nothing publishes there either |

His Mac CardBus SCSI card would answer it too, and needs none of our code. Both are already asked for.

⚠ **Do not tell `vectrex` this worked until that lands.** What he has is a booting ROM, gate 1 open,
and a slot whose driver may or may not have accepted the silicon.

## 3t. ★★★★★ MEASURED: CARD SERVICES PUBLISHES A CARD IT CANNOT DRIVE. GATE 2 REJECTED THE 1510.

2026-09-10. The Stor card in the TiBook, CardBusCompat **2.0** — the first version able to see a
non-USB node, and therefore the first run of this card that means anything.

```
  name = pccard-pci1106,3038 |     class-code 0x000c0320
  name = pci1106,3038 |            class-code 0x000c0300   USB 1.1 (UHCI)
  name = pciffff,3038 |            class-code 0x000c0300   USB 1.1 (UHCI)
  nodes Mac OS 9 published under the bridge 0x00000003
```

**Three nodes, for a card Mac OS 9 has no driver for whatsoever.** The first is named
`pccard-pci1106,3038`, which is `pccard-pci` plus the card's own vendor and device IDs.

⇒ **The inference in 3s is now a measurement.** Card Services publishes a node for any card it
enumerates, driver or no driver.

⇒ ⛔ **Therefore vectrex's ZERO published nodes means the socket was never enumerated at all, and
gate 2 rejected the PCI1510.** The parcel attached the driver, the Driver Loader opened it, and the
driver refused the silicon. Two independent signals agree: no nodes of any class, and `bus-range`
still absent.

⇒ ★ **And it closes the "maybe his card is simply not Mac compatible" escape route.** The Stor is not
Mac-drivable either, and it still published. Whatever vectrex's Adaptec is, if the socket had
enumerated, nodes would have appeared. **The question we were about to ask him is unnecessary**, and
one boot on hardware in the room answered what a remote round trip could not.

### ⚠ AND 3b IS WRONG ABOUT THE STOR. TWO CLAIMS FALSIFIED.

3b recorded, from a **1.5** run: *"four functions, every one of them class `0c0300`... There is no
`0c0320` function on it at all."* The 2.0 sweep:

```
  fn0  0x30381106  0x000c0300  UHCI
  fn1  0x30381106  0x000c0300  UHCI
  fn2  0x31041106  0x000c0320  EHCI      <-- a DIFFERENT device id, and it IS EHCI
  functions that answered in total 3
```

**Three functions, not four, and fn2 is `1106:3104` at class `0c0320`: the Stor has a real EHCI
function.** So the derived claim in 3b, that *"it is also USB 1.1 throughout, so our own driver could
never have helped it either"*, is false. Our driver ignores it because it gates on NEC vendor
`0x1033`, not because the card lacks USB 2.0.

⚠ That is the third note in three days that did not survive being checked against a log. The pattern
is consistent: **every one came from a pre-1.6 or pre-1.8 probe run whose defects are documented in
this very file.** Old readings from a known-defective instrument are not evidence, and this file
quotes several as though they were.

⇒ ✅ One good thing: 2.0's node listing, added for `OUTSTANDING` item 5a, worked exactly as designed
on its first real exercise with an unsupported card, and correctly said so rather than calling it a
fault.

## 3u. ⏭ WHERE GATE 2 ACTUALLY FAILS: `bus-range` IS THE LEAD, AND IT IS A HYPOTHESIS

The patch itself is not in doubt. The gate-2 site was disassembled instruction by instruction in 3r:
the immediate materialises as exactly `0x0000AC56`, the branch lands on the success path, and the
bridge really is `ac56`. So the whitelist comparison should match.

⇒ **Something after the whitelist refuses.** The strongest candidate is a measured difference
between the working and failing machines:

| | TiBook, works | AlBook |
|---|---|---|
| `bus-range` | present, `1 .. 5`, with or without a card | **ABSENT, before and after the patch** |

And `ti1210-1.0d1.pef`'s string table lists `bus-range` among the node properties it reads. If the
driver requires it and Open Firmware does not publish it on this machine, the driver would bail
immediately after accepting the ID, which is exactly the observed behaviour.

⚠⚠ **This is a hypothesis and it must not be built on.** It is the same shape as the three claims
falsified above: plausible, fits everything, unmeasured.

⇒ **Test it by reading, not by building.** `pef2elf` and radare2 are set up
(Elliot Nunn's ROM toolchain). Disassemble `ti1210` past `0x339c` and find what it does with
`bus-range` and where its failure returns are. That is free, local, and answers whether this lead is
real before anyone cuts another ROM.

⇒ If it is real, the fix may be cheap: a parcel child can create a device-tree property, so the same
parcel that attaches the driver could also supply `bus-range`. ⚠ No parcel in this ROM creates an
integer-array property, so the child OSType for one is unknown and would have to be established
rather than guessed.

## 3v. ⭐ THE DISASSEMBLY: `bus-range` IS DEAD, THE WHITELIST IS FULLY OPEN, AND NO CHECK FAILS

2026-09-10. `pef2elf` + radare2 on `ti1210-1.0d1.pef`, `.text` at `0x80000000` with named imports.
Three results, and the third is the uncomfortable one.

### 1. ✅ `bus-range` absence is EXPLICITLY HANDLED. Hypothesis falsified.

```
0x80000144  addi r4, r2, 0x19c ; +0xd     -> "bus-range"
0x80000154  bl RegistryPropertyGetSize
0x80000160  cmpwi cr2, r30, 0
0x80000164  bne cr2, 0x80000174           ; GetSize FAILED -> fall in
0x80000168  lwz r4, 0x40(r1)
0x8000016c  cmplwi r4, 0
0x80000170  bgt  0x80000188               ; size > 0 -> skip the fallback
0x80000174  addi r3, r31, 0x38
0x80000178  li   r30, 0                   ; <-- CLEARS the error
0x8000017c  bl   fcn.800039ac             ; <-- a FALLBACK path
0x80000184  cmpw cr2, r0, r0              ; <-- forces EQ
0x80000188  bne cr2, 0x80000204           ; <-- therefore NOT taken
```

⇒ **A missing `bus-range` costs nothing.** The driver zeroes the error, calls a fallback, and forces
the bail-out branch not to be taken. 3u's lead is dead, killed by reading, for free, before anyone
cut a ROM. That is exactly what the read-first rule is for.

### 2. ✅ The whitelist is a pure predicate with NO other checks, and our patch fully opens it

The whole function, `fcn.80003288`:

```
  ExpMgrConfigReadWord(node, 0x00, &vendor)   ; error -> return it
  ExpMgrConfigReadWord(node, 0x02, &device)   ; error -> return it
  li r3, -0x236e                              ; -9070, set BEFORE any test
  cmpwi vendor, 0x104c ; bne -> return -9070
  li r4,-0x53e6 ; addis r4,r4,1 -> 0x0000AC1A ; cmpw ; beq ok
  li r4,-0x53e2 ; addis r4,r4,1 -> 0x0000AC1E ; cmpw ; beq ok   <-- OUR PATCH SITE
  li r4,-0x53b0 ; addis r4,r4,1 -> 0x0000AC50 ; cmpw ; bne -> return -9070
  ok: li r3, 0 ; blr
```

Nothing else. No second condition, no state, no side effect. Patched to `0x0000AC56`, an `ac56`
bridge takes the middle `beq` to `ok`. **Gate 2, as a whitelist, is fully open on his silicon.**

### 3. ⚠⚠ AND I CAN FIND NO CHECK IN THE INIT PATH THAT HIS MACHINE FAILS

Every fatal test between entry and `0x80000190`, with what his log actually reports:

| check | needs | vectrex has |
|---|---|---|
| `RegistryEntryIDCopy` | the node | ✅ |
| `fcn.80003288` whitelist | vendor `104c`, device in the list | ✅ `104c:ac56`, patched in |
| `ExpMgrConfigWriteWord(cmd, 0x0007)` | config write | ✅ command reads `0x...0007` |
| `fcn.80003ef4` | **`AAPL,address`** and **`assigned-addresses`**, and a 20-byte entry with space byte `0x82` and register byte `0x10` | ✅ `0xf2009010`, and `0x82009810 ... 0xa0003000 ... 0x1000` |
| `bus-range` | optional, see above | absent, and that is fine |
| `AAPL,zoomed-video` | present | ✅ `(EMPTY)`, same as the TiBook |

★ His `assigned-addresses` is **structurally identical** to the TiBook's: same three entries, same
space bytes `81/81/82`, same register bytes `44/98/10`. Only the bus and device bits differ, exactly
as they should for a bridge at device 19 rather than 26.

⇒ **On the traced evidence the driver should have initialised.** That undercuts 3t's conclusion:
gate 2 as a whitelist is not rejecting, and nothing in the early init rejects either.

### ⇒ WHAT IS LEFT, HONESTLY

1. **The failure is later than `0x80000190`.** The init continues past what was traced.
2. **The socket driver is fine and CARD SERVICES is not.** `PCCard.pef` is a separate `nlib` on the
   same parcel; the driver only imports `CSReportStatusChange` from it. A registered but
   non-functional Card Services gives exactly the observed picture.
3. **The driver was attached but never LOADED.** The parcel creates the property; something else has
   to open it. Nothing measured says the Driver Loader ever ran it.

⚠ **All three are open, and 3t overstated its case.** "Gate 2 rejected the PCI1510" should read: the
socket was not enumerated, and the reason is not the whitelist.

⇒ **The cheap discriminator is a probe change, not a ROM change: have CardBusCompat report whether
Card Services is actually alive**, by looking for the `PCCard` shared library or a Card Services
Gestalt rather than inferring from published nodes. That separates hypothesis 2 from 1 and 3 in one
run, and it travels.

⇒ And **LarsG5's run may answer it for free first.** If his NEC card publishes, the whole stack works
and vectrex's card is simply unsupported.

## 3w. ✅ 2.2 VALIDATED, AND THE 1.8-vs-1.9 MYSTERY IS EXPLAINED

2026-09-10. TiBook, empty and with the SIIG.

**The known-good Card Services signature, and the new classification branch firing correctly:**

```
  Gestalt 'pccd' response 0x0000000e
    Card Services present (2.0, 68K API):      no
    PC Card Family present (3.x, PowerPC API): YES
    power control supported:                   YES
    CARDBUS SUPPORTED:                         YES
  => THIS MACHINE MATCHES THE KNOWN-GOOD READING EXACTLY.
```

The SIIG run is **identical to 2.1 outside the Card Services block**, and the dud CFM lines are gone
from both. 2.2 is fit to travel.

### ★ But the EMPTY run differs from 2.1 in six registers, and they move TOGETHER

Not a probe defect: the SIIG run is byte-identical, so the code did not change behaviour. This is the
hardware in two different states across two empty-slot boots.

| register | 2.1 empty | 2.2 empty |
|---|---|---|
| `0x18` bus numbers | `0x20040100` (subordinate **2**) | `0x40040100` (subordinate **4**) |
| `0x1c/0x20` memory window | `0` .. `0` (**none**) | `0x90000000` .. `0x90002000` |
| `0x3c` bridge control | `0x0440` (**INTR clear**) | `0x04c0` (**INTR set**) |
| `0x80` system control | `0x0064d062` | `0x0064f062` |
| `0x91` card control | `0x00` | `0x02` |

⇒ **These are not six independent wobbles, they are one state.** INTR set travels with a memory
window assigned, a higher subordinate bus, and card-control bit 1. That is a socket Card Services
has **configured and armed**, against one it has not.

⇒ ★ **This explains 3s's mystery.** 1.8 empty read `0x04c0`, 1.9 empty read `0x0440`, and I concluded
the INTR bit "varies between boots, so it signifies nothing." It is not noise: it tracks whether the
socket is configured, which plausibly depends on whether a card was inserted and removed earlier in
that session. ⚠ That cause is inferred and **not measured**; what is measured is that the six move
as a set.

### ⚠⚠ AND THIS QUALIFIES THE TI-REGISTER COMPARISON IN 3s

3s compared the TiBook's TI vendor registers against the AlBook's and treated differences as
meaningful. Now we know **`0x80`, `0x90` and `0x91` vary between sessions on the TiBook alone**, so
a difference in those across machines proves nothing without controlling for socket state.

⇒ **Of the TI registers, only `0x8c` MFUNC is proven stable across TiBook sessions** (it read
`0x00000072` in every run). So the one genuinely comparable difference survives:

| | TiBook, works | AlBook |
|---|---|---|
| `0x8c` MFUNC routing, **stable** | `0x00000072` | `0x00001000` |
| `0x80`, `0x90`, `0x91` | ⚠ **session-dependent, not comparable** | |

That is the fourth note in this file corrected by re-reading a log, and the first one where the
correction came from a routine regression diff rather than from chasing a specific doubt.

## 3x. ★★★★★ THE INIT PATH IS FULLY MAPPED, AND THE DRIVER LEFT A SIGNATURE IT DID NOT WRITE

2026-09-10. The rest of `section..text`, `0x8000018c` to `0x800002d4`.

### The complete list of fatal calls, in order

| # | at | call | needs | vectrex |
|---|---|---|---|---|
| 1 | `0x800000c0` | `RegistryEntryIDCopy` | the node | ✅ |
| 2 | `0x800000d8` | `fcn.80003288` whitelist | `104c` + a listed device | ✅ patched |
| 3 | `0x800000f8` | `ExpMgrConfigWriteWord(cmd, 0x0007)` | a config write | ✅ reads back `0007` |
| 4 | `0x80000120` | `fcn.80003ef4` | `AAPL,address`, `assigned-addresses`, a `0x82`/`0x10` entry | ✅ all present |
| - | `0x80000154` | `bus-range` | optional, has a fallback | absent, fine |
| - | `0x8000019c` | `AAPL,zoomed-video` | optional, only sets a flag at `0x54(r31)` | `(EMPTY)`, fine |
| 5 | `0x800001c8` | **`fcn.80003aa0`** | reads and writes **TI config `0x80`** | ⛔ **never ran, see below** |
| 6 | `0x800001e4` | `fcn.80003cd8` | reads **`driver-ist`**, builds the interrupt set | not reached |

### ⭐⭐ `fcn.80003aa0` LEAVES A FINGERPRINT, AND IT IS ABSENT ON HIS MACHINE

```
0x80003abc  li r4, 0x80
0x80003ac0  ExpMgrConfigReadLong(node, 0x80, &v)
0x80003ad8  oris r5, r5, 0x20            \  sets 0x00200000
0x80003ae0  ori  r5, r5, 0x4002          /  and 0x00004002
0x80003ae8  ExpMgrConfigWriteLong(node, 0x80, r5)
```

So a driver that reaches this point **permanently sets `0x00204002` in TI config `0x80`**, and that
register is in every log we have:

| machine | `0x80` | masked with `0x00204002` | |
|---|---|---|---|
| TiBook, 2.1 empty | `0x0064d062` | `0x00204002` | **ALL SET** |
| TiBook, 2.2 empty | `0x0064f062` | `0x00204002` | **ALL SET** |
| vectrex, before patch | `0x0844b060` | `0x00000000` | none |
| vectrex, **after patch** | `0x0844b060` | `0x00000000` | **none** |

⇒ ⛔ **The socket driver never executed `fcn.80003aa0` on his machine.** It stopped before call 5, or
it never ran at all. That is measured, from a register nobody had a reason to look at twice.

### ⚠⚠ AND IT CORRECTS 3s FOR THE SECOND TIME, IN THE OPPOSITE DIRECTION

3s said: *"vectrex's TI registers are byte-identical before and after the patch, which means the
socket driver does not write them at all."* **Wrong.** The driver absolutely writes `0x80`. The
reason his are identical is that **it never got far enough to do so** — the same observation, the
opposite conclusion, and the more interesting one.

⇒ So `0x80` is not "session-dependent and incomparable" as 3w had it. It is **the single best
progress marker in the whole log**, and the TiBook's two readings differ only in bit 13, which is
outside the driver's mask.

### ⭐ THE INTR BIT IS ALSO THE DRIVER'S, WHICH GIVES A FREE EMPTY-SLOT TEST

```
0x8000023c  ExpMgrConfigReadByte(node, 0x3e, &b)   ; bridge control
0x80000250  cmpwi r0, 0x80 ; beq skip              ; already set?
0x80000258  ori r5, r9, 0x80                       ; else SET INTR
0x8000026c  ExpMgrConfigWriteByte(node, 0x3e, r5)
```

I said twice that INTR "varies between boots so it signifies nothing". It is written by the driver,
deliberately. The observed states now all fit: `0x04c0` empty is a driver that initialised and never
saw a card, `0x0440` empty is one where a card came and went, `0x0400` is a card currently in.

⇒ **A clean test that needs no special card: boot with the slot EMPTY, insert nothing, run the
probe.** INTR set means the driver completed; clear means it did not.

### ⇒ WHERE THIS LEAVES THE THREE HYPOTHESES

Calls 1 to 4 all have their inputs satisfied on his machine, and his `assigned-addresses` is
structurally identical to the TiBook's. So nothing between the whitelist and `fcn.80003aa0` has a
reason to fail.

⇒ **Hypothesis 3 is now the leading candidate: the driver was attached by the parcel and never
loaded at all.** That fits every observation at once, including why not one of its writes appears
anywhere.

⇒ **And it is directly testable, read-only, with no new card:** walk the Device Manager unit table
(`LMGetUTableBase`) for an open driver on that node. That is probe 2.3.

## 3y. ★★★★★ THE PROPERTY ENUMERATOR PAYS OFF IMMEDIATELY. 47 PROPERTIES, AND THREE ARE THE ANSWER.

2026-09-10. TiBook, empty slot, CardBusCompat 2.3. The bridge node carries **47 properties**, and the
fixed list every earlier version printed was showing **six of them**.

The ones a socket driver and Card Services create, which no version before 2.3 could have seen:

```
  #windows(4)  #sockets(4)  #socket(4)  release-level(4)  cardcode(4)
  status-change-int-caps(4)  status-change-report-caps(4)  cntl-ind-caps(4)
  interrupt-routing(4)  adapter-caps(4)  vcc-levels(20)  reserved-segment(4)
  AAPL,reserved-memory-space(12)  AAPL,reserved-io-space(12)  bus-range(8)
  driver-descriptor(128)  driver-ptr(4)  SocketNumber(4)  driver-ref(2)
```

⭐⭐ **Three of those are exactly the tests I was going to build unsafely:**

| property | what its presence proves |
|---|---|
| **`driver-ref(2)`** | a **Device Manager driver reference number**. The driver was not merely attached, it was **OPENED**. This is the unit-table answer, obtained by plain registry work with no DCE dereferencing and no struct-layout guesswork |
| **`SocketNumber(4)`** | Socket Services assigned this adapter a socket number, so it **registered with the PC Card stack** |
| **`#sockets`, `#windows`, `adapter-caps`, `vcc-levels`** | Socket Services adapter capabilities, written when the socket driver reports itself |

⇒ **vectrex's node will now say exactly how far the stack got**, in one run: no `driver-ref` means never
opened; `driver-ref` but no `SocketNumber` means opened but never registered; both present means the
socket is live and the fault is past it. That is the three-way discrimination this has needed for
days, and it needs no particular card.

### ⛔ AND INTR IS DEAD FOR THE THIRD TIME. 2.4 DEMOTES IT IN THE LOG.

3x predicted that an empty-slot INTR reading would show the bit SET whenever the driver had
initialised. Measured, three empty-slot runs on the TiBook:

| run | `0x18` | window | INTR | `0x80` fingerprint |
|---|---|---|---|---|
| 2.1 empty | `0x20040100` | none | clear | **YES** |
| 2.2 empty | `0x40040100` | `0x90000000` | **set** | **YES** |
| **2.3 empty** | `0x20040100` | none | clear | **YES** |

2.3 is **byte-identical to 2.1** across all four. So the bridge settles into one of two whole states,
the driver demonstrably ran in every one of them, and INTR still disagrees with itself.

⇒ **INTR is state, not a completion test.** What selects between the two states is not established
and I am not guessing again: three wrong calls on one bit is enough. **2.4 relabels it as state and
points at the `0x80` fingerprint**, which is written once and never rewritten, and which read `YES`
on all three TiBook runs and `no` on both of vectrex's.

⚠ Had 2.3 shipped as written, vectrex would have been handed a line telling him an empty-slot INTR
reading meant something, on the strength of a prediction the control run falsified.

## 3z. ★★★★★★ THE ANSWER: THE ROM IS ONLY HALF THE STACK, AND THE OTHER HALF IS MISSING

2026-09-10. vectrex, 2.4, patched ROM, SeriTek/1SM2 inserted. This log settles it.

### The driver WAS loaded and opened. Hypothesis 3 is dead.

The property enumerator, diffed against the TiBook. **43 properties against 47, and exactly four are
missing:**

```
  AAPL,reserved-memory-space(12)      AAPL,reserved-io-space(12)
  SocketNumber(4)                      bus-range(8)
```

| marker | TiBook | vectrex | |
|---|---|---|---|
| `driver-ptr` | yes | **yes** | the driver was loaded |
| **`driver-ref`** | yes | **yes** | ⭐ **the Device Manager OPENED it** |
| **`SocketNumber`** | yes | **NO** | ⛔ it never registered with Socket Services |

⇒ **The parcel attached the driver, the loader loaded it, and the Device Manager opened it.** All
three of the earlier hypotheses assumed one of those had failed. None had.

### ⭐⭐⭐ AND THE REASON IS MACHINE-WIDE, NOT ABOUT THE SOCKET AT ALL

```
  Gestalt 'pccd' returned an error 0x0000ea51
```

`0xea51` as a signed 16-bit value is **-5551 = `gestaltUndefSelectorErr`**. The selector does not
exist. **The PC Card Manager is not installed on that machine at all.**

⇒ So the socket driver had nothing to register a socket *with*. Its failure to reach
`fcn.80003aa0`, the absent `SocketNumber`, the absent `bus-range`, the two absent reserved-space
properties and the unpublished card are **one consequence with one cause**, and the cause is above
the driver rather than inside it.

### ⚠⚠ AND SECTION 2 OF THIS FILE RECORDED THE REASON ON DAY ONE

From the Mac OS 9.2.2 install image, written up here before any of the diagnosis began:

> The Mac OS 9.2.2 universal install image contains a `cfrg` listing these fragments in **one
> extension file**: `pccard-serial0`, `pccard-sram`, `pccard-ata`, `ti1130`,
> **`DefaultPCCardEnabler`**.

I found that, called it *"the precedent that a socket driver can live in a file"*, used it as an
argument about **delivery**, and never once asked whether the machine being diagnosed actually had
that file. **The enabler and the PC Card Manager are System Folder software.** The ROM parcel
supplies the socket driver and the `PCCard` library; it does not supply the Manager that publishes
the `'pccd'` Gestalt and drives enumeration.

⇒ ★ **A MacOS9Lives install built for machines whose CardBus slot has never worked has every reason
to omit the PC Card extensions.** They would be dead weight on such a machine.

⇒ ⭐⭐ **So the ROM patch may be complete and correct, and vectrex may simply be missing the software
half of the stack.** That is the most hopeful reading available and it is cheap to test.

### ⇒ THE NEXT ACTION, AND IT NEEDS NO BUILD FROM US

1. **Look in the TiBook's Extensions folder** for the PC Card items and note their exact names. That
   is the known-good list, and it is on hardware in the room.
2. **Ask vectrex whether those files exist in his System Folder.** If they do not, that is the answer.

⚠ Do not ship him anything yet. Apple's PC Card extensions are part of a normal OS 9 install, so if
they are missing the fix is for him to install them from his own media, not for us to redistribute
them.

### ★ A BONUS FINDING THAT BELONGS TO A DIFFERENT PROJECT

His SeriTek/1SM2 sweeps as **`1095:3512`**, class `0x00018000`. That is a **Silicon Image SiI3512**,
the exact chip of the LaCie 130823 in `project_esata_sil3512`.

⚠ And it contradicts that project's `FINDINGS.md`, which says *"only the SiI3112 is OS-9-proven, and
only via FirmTek's SeriTek ROM"* and that SeriTek's firmware *"gates on PCI device ID 0x3112"*. Here
is a FirmTek SeriTek product built on a **3512**. Either the CardBus model uses different firmware or
that gating claim is wrong, and both matter to a project whose whole premise is routing around it.

⚠ The eight identical functions are almost certainly function-number aliasing: the sweep reads fn 0
to 7 without checking the multi-function bit in the header type, and a card that does not decode
function numbers answers all eight. Treat it as one function. That is a real, if minor, probe defect.

## 3aa. ⛔ THE MISSING-EXTENSIONS HYPOTHESIS IS DEAD, AND THE REAL ANSWER IS NARROWER

2026-09-10. The owner copied the TiBook's entire Extensions folder to the Pi. 179 items.

**There is no PC Card Manager extension on it.** Searching every resource fork:

| searched for | found in |
|---|---|
| `DefaultPCCardEnabler`, `pccard-ata`, `ti1130` | **nothing** |
| `PCCard` | `AirPort PC Card`, `FireWire Support`, `USB Device Extension` (all *importers*) |
| literal `pccd` | `AirPort PC Card`, `Open Transport`, `USB Device Extension` (all *consumers* of the Gestalt) |

⇒ **3z's hypothesis was wrong.** CardBus works on the TiBook with no PC Card software in the System
Folder at all, so the entire stack comes from the ROM and there is nothing for vectrex to be missing.
Killed in two local checks before it reached him, which is the whole point of checking the known-good
machine first.

⚠ Section 2's `ti1130` extension is for the **older PCI1130** parts. Apple moved socket services into
the ROM for the PCI12xx and 14xx generation, which section 2 itself says. I read that sentence, used
the first half as a delivery precedent, and then built a diagnosis on it that the second half rules
out.

### ★★ FOLLOWING THE TRAIL INSTEAD GIVES A MUCH TIGHTER ANSWER

From the ROM's own binaries:

```
PCCard.pef   contains the literal 'pccd' twice, and imports NewGestalt and Gestalt
             => PCCard.pef IS what registers the 'pccd' selector

ti1210 imported libraries:  PCCard  DriverServicesLib  NameRegistryLib  PCILib  InterfaceLib
             => ti1210 CANNOT be prepared unless PCCard is prepared first

PCCard appears in the ROM on the two cardbus parcels and NOWHERE ELSE
```

Now chain it against what his log measures:

1. `driver-ref` is **present** ⇒ the Device Manager **opened** ti1210
2. opening it required CFM to **prepare** it
3. preparing it required preparing **PCCard**, because ti1210 imports it
4. ⇒ **PCCard WAS prepared on his machine**
5. yet `Gestalt('pccd')` returns `gestaltUndefSelectorErr`

⇒ ⭐⭐ **Card Services was loaded and its initialisation did not complete.** The failure is inside
`PCCard.pef`'s own init, on that machine, after CFM prepared it and before it registers its Gestalt.

That is a far tighter target than anything before it, and it explains every symptom at once: no
Gestalt, no socket registered, no `SocketNumber`, no `bus-range`, ti1210 unable to get past its own
early init because the Card Services it talks to is not running, and therefore no `0x80` fingerprint
and nothing published for any card.

### ⇒ NEXT: DISASSEMBLE `PCCard.pef`'s INITIALISATION

Same technique that killed the `bus-range` lead and found the `0x80` fingerprint, and it is local and
free. `PCCard.pef` is 102,420 bytes against ti1210's 18,584, so it is a bigger read, but the CFM
initialisation routine is named in the PEF loader section and that is where to start.

⚠ One import on its list is worth noticing early: **`ATAManager`**, alongside `MPLibrary` and
`StdCLib`. Card Services pulls in the ATA Manager because `pccard-ata` rides with it. Whether all of
those resolve on a PowerBook5,1 running a community ROM is not established, and a failed import in a
*dependency* would stop PCCard initialising while still leaving everything we have measured true.
⚠ That is a hypothesis. It is the same shape as the two that just died, and it gets tested by
reading, not by building.

## 3bb. ★★★★★★ FOUND IT. CARD SERVICES SWITCHES ITSELF OFF ON A PER-MACHINE CAPABILITY BIT.

2026-09-10. `PCCard.pef` through `pef2elf` and radare2. Its CFM initialisation routine is a TVector
at `.data+0x3e8` resolving to **`0x80000738`**, and the **first nine instructions are the answer**:

```
0x80000738  lwz    r3, 0xdd8(0)          ; low memory 0x0DD8
0x8000073c  lwz    r4, 0x28(r3)          ; -> [that pointer] + 0x28
0x80000740  rlwinm r4, r4, 0, 0xe, 0xe   ; isolate PowerPC bit 14 = 0x00020000
0x80000744  cmplwi r4, 0
0x80000748  bne    0x80000758            ; bit SET   -> do the real initialisation
0x8000074c  lwz    r3, 0xdd8(0)
0x80000750  li     r3, 0                 ; bit CLEAR -> return NOERR
0x80000754  blr                          ;              having done absolutely nothing
```

### What those two numbers are, from the reverse-engineered ROM sources on this disk

```
boot3/Internal/Asm/InternalOnlyEqu.a:616
    UnivInfoPtr  EQU  $0DD8   ; (long) Pointer to configuration information for universal ROM
boot3/Internal/C/UniversalEqu.h:29
    UnivInfoPtr = 0x0DD8      ; points to the machine's ProductInfo record
```

And `ProductInfo + 0x28`, counted off the record in `UniversalEqu.a`:

```
  0x00 decoderInfoPtr  0x04 ramInfoPtr  0x08 videoInfoPtr  0x0C nubusInfoPtr
  0x10 hwCfgWord  0x12 productKind  0x13 decoderKind  0x14 rom85Word
  0x16 defaultRSRCs  0x17 productInfoVers
  0x18 basesValid  0x1C basesValid1  0x20 basesValid2
  0x24 extValid    0x28 extValid1     <-- "valid flags for external features 32-63"
```

⇒ ⭐⭐⭐ **Card Services reads the machine's ProductInfo record, tests one capability bit in
`extValid1`, and if it is clear it returns success and initialises nothing.** No Gestalt, no sockets,
no enumeration, and no error anywhere for anyone to notice.

**That is not a bug and not a chip problem. It is a per-model switch**, and on a PowerBook5,1 running
a community ROM it is off.

### Everything now follows from that one bit

| symptom | why |
|---|---|
| `Gestalt('pccd')` undefined | `PCCard.pef` registers it, and it returned before getting there |
| `driver-ref` present | ti1210 imports `PCCard`, CFM prepared and opened it normally: preparing is not initialising |
| no `0x80` fingerprint | ti1210 bails early because the Card Services it talks to is inert |
| no `SocketNumber`, no `bus-range`, no reserved-space properties | Socket Services never ran |
| nothing published for any card | nothing was ever enumerated |
| ROM patch works, slot still dead | ⭐ **gate 1 and gate 2 were never the last gate** |

⚠ **I cannot name the bit from these sources.** `boot3`/`supermario` are a 1994 snapshot and define
`extValid1` only up to bit 37; PC Card support is a later addition. But the name does not matter:
**the code's own behaviour defines it.** Whatever Apple called it, Card Services requires it.

### ⇒ TWO THINGS FOLLOW, AND BOTH ARE CHEAP

1. **It is READABLE from an application.** Low memory `0x0DD8`, dereference, `+0x28`. An OS 9 app runs
   user-mode but low memory and ordinary RAM are readable (the note that OS 9 apps run user-mode).
   ⇒ **Probe 2.5 can print `extValid1` and that bit on any machine**, which confirms the whole
   diagnosis on hardware and hands us the exact before-and-after value.
2. **It may be PATCHABLE.** `ProductInfo` records live in the ROM's universal tables. If the community
   ROM carries an entry this machine matches, setting one bit in it is the same class of change as
   the two-byte patches already shipped, and the pipeline for it is built and proven.

⚠ Step 2 is a hypothesis about where the table lives and whether it is reachable. **Step 1 first**:
it is read-only, it costs one run on each machine, and a patch aimed at the wrong record would be
worse than useless.

## 3cc. ✅ 2.5 PASSES ITS FALSIFICATION TEST, AND THE RECORD TURNS OUT TO LIVE IN RAM

2026-09-10. TiBook, empty and with the SIIG. Identical both ways, as machine-wide state should be.

```
  UnivInfoPtr (low memory 0x0DD8) holds     0x00084cc0
  productKind                               0x7f
  decoderKind                               0x1a
  ProductInfo record version                2
  hwCfgWord                                 0x4d80
  extValid   (external features 0 to 31)    0xc003bf1c
  extValid1  (external features 32 to 63)   0x1dc680ef
  extValid2  (external features 64 to 95)   0x00000000
  ** THE CARD SERVICES GATE, extValid1 bit 0x00020000:  YES
```

⇒ ✅ **The gate is SET on a machine where CardBus works.** `0x1dc680ef & 0x00020000` is non-zero.
This was a real falsification test rather than a confirmation: had it read clear here, the decode
would have been wrong and the whole diagnosis would have needed redoing before anything travelled.

⇒ **These are now the reference values.** If vectrex's `extValid1` differs from `0x1dc680ef` only in
that one bit, the fix is a single bit. If it differs wholesale, his machine is matching a different
ProductInfo record entirely, which is itself the answer.

### ⚠⚠ THE RECORD IS IN RAM, WHICH CHANGES WHAT A PATCH WOULD HAVE TO TARGET

`UnivInfoPtr` holds **`0x00084cc0`**, which is low RAM, not ROM space.

⇒ **The ProductInfo record is copied or built into RAM during boot.** So 3bb's "it may be patchable"
cannot mean patching the record the machine reads, because that record does not exist until boot
builds it. A ROM patch would have to target **the source table the boot process copies FROM**, and
nothing yet establishes where that is or how the matching record is selected.

⚠ `productKind = 0x7f` is the id that selects it, per `UniversalEqu.a` ("unique id of this product,
boxFlag value"). That is the handle for finding the source table in a ROM image, and vectrex's own
`productKind` is what would say which record his machine picks.

⇒ So the patch route is still open but is a bigger piece of work than the two-byte changes so far,
and it stays a hypothesis until his log arrives. ⛔ **Do not start building it.** The one thing worth
having is his reading, and it decides whether any of this is right.

## 3dd. ⛔ THE RECORD IS NOT IN THE ROM AT ALL, SO THE CHEAP FIX DOES NOT EXIST

2026-09-11. Asked directly whether a clear gate bit would mean we know how to fix it. The biggest
unknown in that answer is testable locally with no field log, because the TiBook's record contents
are now known exactly: `extValid = 0xc003bf1c`, `extValid1 = 0x1dc680ef`, adjacent.

Searched for those eight bytes, and for `extValid1` alone:

| searched | result |
|---|---|
| TiBook 9.3f1 raw ROM, MDD 10.2f1, AlBook iMic | **0 hits** |
| every **decompressed** component of the TiBook dump (Parcels, PEFs, MacOS.elf, Bootscript, SysEnabler) | **0 hits** |
| all three **resource forks**, 593 KB to 616 KB each | **0 hits** |

⇒ **The ProductInfo record does not exist as literal bytes anywhere in the Mac OS ROM file.** It is
**synthesised at boot**, which is consistent with `UnivInfoPtr` pointing into low RAM at
`0x00084cc0`, and most plausibly built from what Open Firmware reports about the machine.

### ⇒ WHAT THAT DOES TO THE FIX

**The technique that opened gates 1 and 2 does not apply here.** Those were two-byte edits to data
that sits in the ROM. This bit is not in the ROM. There is no table to patch.

What is left, and neither is mapped:

1. **Patch the CODE that builds the record.** That code *is* in the Mac OS ROM somewhere, so it is
   findable in principle by the same disassembly work that has answered four questions this week.
   ⚠ But we do not know where it is, how it decides the bit, or what else depends on the decision.
2. **Set the bit in RAM at runtime, before Card Services initialises.** ⚠ Card Services is prepared
   during device-tree construction, which is almost certainly before any extension loads, so the
   window probably does not exist. Cheap to test, likely to fail.

⇒ ⛔ **So the honest answer to "will you know how to fix it" is NO.** A clear bit would give a
complete specification of the target and no route to it. That is a research project of a different
size from everything done so far, and section 3h's argument applies with full force: it needs a
machine in the room, not a forum.

⚠ **And this does not weaken the diagnosis.** The bit still explains every symptom, and the TiBook
control still passed. Knowing precisely what is wrong and not yet how to fix it is a normal and
useful place to be. It is simply not the same as being nearly done.

## 3ee. ★★ WHERE THE RECORD COMES FROM, AND A ROUTE THAT DOES EXIST AFTER ALL

2026-09-11, local disassembly, no field log needed.

### UnivInfoPtr is written exactly twice, both in the 68K ROM

Scanning every decompressed component for stores to absolute `0x0DD8`: the only PowerPC store is an
adjacent `lwz`/`stw` pair in `PrivateInterfaceLib`, which is the `LMGet`/`LMSet` accessor, not a
builder. The two real writes are 68K:

```
  0x000144  lea   0x2800,%a1              ; A1 = the record's address
  0x000166  movel %a1,0xdd8               ; <-- first write: UnivInfoPtr = 0x2800

  0x001d08  moveal 0xdd8,%a2              ; A2 = the CURRENT record
  0x001d12  _BlockMove  (A0=A2, A1=A4, D0=536)   ; copy 536 bytes to new RAM
  0x001d16  subal %a4,%a3                 ; A3 = delta
            ... jsr 0x1ca0 on offsets 4,8,0xc,0x38,0x3c,0x40,0x44,0x48,0x4c,0x50,0x5c,0x64
  0x001d90  movel %a4,0xdd8               ; <-- second write: the relocated copy
```

⇒ **The 68K ROM does not CREATE the record. It BlockMoves an existing one and relocates its pointer
fields.** `extValid1` at `+0x28` is copied verbatim and never touched.

### ⛔ And the original does not come from the Mac OS ROM at all

- `0x2800` is an address in the 68K space, and the bytes at file offset `0x2800` are 68K code, not a
  record. So the record is at **RAM `0x2800`**, deposited before the 68K ROM starts.
- **Nothing in `MacOS.elf` or the `Bootscript` references `0x2800`**, and neither contains the value.
- **`0x1dc680ef` appears nowhere in the entire ROM**: not the raw file, not any decompressed
  component, not any of the three resource forks.

⇒ **The ProductInfo record arrives from outside the Mac OS ROM**, from the machine's own NewWorld
firmware, before any of the ROM's code runs. So there is no table to patch **and no construction code
to patch** inside the file we can build.

⚠ The scan only caught 4-byte-aligned `lwz`/`stw`/`addi` with `rA=0` and displacement `0x2800`; a
deposit through a computed address would be missed. The format-independent evidence is stronger: the
**value is not in the file in any form**.

### ⭐⭐ BUT THERE IS AN INTERCEPTION POINT, AND IT IS INSIDE CODE WE ALREADY PATCH

The relocation routine at `0x1d08`-`0x1d90` **has the record in hand, in RAM, as `A4`**, and runs in
early 68K startup, long before Card Services is prepared. Setting the bit there needs one instruction:

```
  ori.l #$00020000,0x28(%a4)      ; before  movel %a4,0xdd8
```

⇒ ★ **That is a Mac OS ROM patch, in the 68K ROM, through the pipeline already built and boot-proven.**
It does not need the record to exist in the ROM, because it edits the copy after `_BlockMove`.

⚠ **Three things must be established before this is a plan rather than an idea:**
1. **Space.** The insertion is 8 bytes and there is no visible slack; it may need a branch to a patch
   area, or an unused byte sequence nearby.
2. **A checksum.** Classic 68K ROMs carry one. Whether this `Mac68KROM` blob is verified at boot is
   not established, and if it is, patching it is a different problem.
3. **The `Mac68KROM` is a compressed parcel**, so the edit goes through `tbxi` like everything else,
   which is already proven.

⇒ ⚠⚠ **And it would set the bit on EVERY machine that runs the ROM**, since the relocation code is
not machine-specific. On a Mac where the bit is already set that is a no-op, which is convenient for
testing, but on a machine where Apple deliberately cleared it the consequences are unknown.
⇒ ★ **The TiBook is therefore the perfect first test: the bit is already set there, so a correct
patch must be a provable no-op**, byte-identical probe output and a normal boot.

## 3ff. ★★★★ ALL THREE BLOCKERS ON THE 68K ROUTE ARE RESOLVED, AND ONE WAS A TRAP

2026-09-11. 3ee listed three things to establish before the interception idea became a plan. All
three are now settled, and the investigation turned up a fourth that would have cost a hardware cycle.

### 1. The checksum: present, valid, and tbxi recomputes it

The classic 68K ROM checksum is the sum of every 16-bit word from offset 4, stored at offset 0:

| ROM | stored | computed | |
|---|---|---|---|
| TiBook 9.3f1 | `0xecd3453f` | `0xecd3453f` | valid |
| MDD 10.2f1 | `0xecb73ad5` | `0xecb73ad5` | valid |
| AlBook iMic | `0xecb73ad5` | `0xecb73ad5` | valid |

★ The AlBook's is **identical to the MDD's**, confirming darthnVader never touched the 68K ROM.

`supermario_build.py:153` recomputes it, and that was proven **end to end** rather than read: a byte
flipped in the source, rebuilt, dumped back, and the checksum moved from `0xecd3453f` to
`0xecd3f2ec` and was self-consistent. ⇒ **Resolved.**

### 2. ⛔⛔ THE TRAP: EDITING `Mac68KROM` IS SILENTLY DISCARDED

The first attempt flipped a byte in `Parcels.src/MacROM.src/**Mac68KROM**`, the 3 MB blob. After a
build and re-dump the byte was **back to its original value** and the checksum unchanged.

tbxi's dispatcher prefers `p + '.src'`, so the blob is **rebuilt from `Mac68KROM.src/`** and any edit
to the blob is thrown away. `supermario` even prints during the build, so it looks like it worked.

⇒ ⚠ **A patch written to the blob would have produced a ROM that boots perfectly and does nothing**,
and the only way to discover it would have been a hardware cycle and a confused tester.

⇒ ★ **The patch target is `Mac68KROM.src/MainCode`** (696,896 bytes). Verified: an edit there
survives the round trip, and `MainCode` is mapped 1:1 with the ROM start, so the relocation routine
is at the same `0x1d08` and the publish at the same `0x1d90` in both.

### 3. Space: exactly enough, with nothing to spare

```
  1d90  21 cc 0d d8  4f ef 00 60  4c ee 1c e0  ff e0 4e 5e
  1da0  4e 75 | 00 00 00 00 00 00 00 00 00 00 00 00 00 00
              ^--------------- 14 bytes of zero padding ---------------^
```

The complete patch, and it fits to the byte:

```
  at 0x1d90   replace  21cc 0dd8              movel %a4,0xdd8
              with     6100 0010              bsr.w  0x1da2

  at 0x1da2   stub, 14 bytes:
              00ac 0002 0000 0028             ori.l  #$00020000,0x28(%a4)   ; 8
              21cc 0dd8                       movel  %a4,0xdd8             ; 4
              4e75                            rts                          ; 2
```

`bsr.w` is PC-relative from `0x1d92`, so the displacement is `0x1da2 - 0x1d92 = 0x10`. The `rts`
returns to `0x1d94`, which is the original next instruction. The stub runs with the record in `A4`,
already copied to its permanent RAM home, immediately before it is published to `UnivInfoPtr`.

⇒ **All three of 3ee's concerns are resolved.** Space, checksum and compressed-parcel handling.

### ⚠ WHAT IS STILL NOT ESTABLISHED

1. **That the padding is truly dead.** It is zeros between an `rts` and the next function, which
   reads as alignment padding, but nothing proves nothing branches there.
2. **That this is the right record.** The routine relocates whatever `UnivInfoPtr` points at, and
   this is the last store to `0xdd8` in the ROM, so it should be the final one. Should.
3. ⚠⚠ **It sets the bit on EVERY machine that runs the ROM.** The relocation code is not
   machine-specific. On a Mac where Apple deliberately cleared the bit, the consequences are unknown.
4. **Nothing has been built or booted.** This is a verified design, not a tested patch.

⇒ ★ **The TiBook remains the right first test and it is a strong one**: the bit is already set there,
so a correct patch must be a **provable no-op**, giving a normal boot and byte-identical probe
output. That tests the insertion, the branch, the stub and the checksum without the bit's effect
being in play at all.

⛔ **Still gated on vectrex's 2.5 log.** If his bit reads set, this whole route is aimed at the wrong
thing and should not be built.

## 3gg. ✅✅ THE NO-OP TEST PASSES. THE 68K PATCH MECHANISM WORKS ON REAL HARDWARE.

2026-09-11. `MacOSROM.tibook-pi1.hqx` on the TiBook, SIIG inserted.

**It booted**, which by itself proves a great deal: the patched code is on the critical boot path,
since the machine cannot start without publishing `UnivInfoPtr`. So the `bsr.w` was taken, the stub
ran, the `ori.l` executed and the `rts` returned correctly. Not "survived despite the patch", but
"the patch ran".

**Everything that had to hold, held:**

```
  Gestalt 'pccd' response                   0x0000000e     unchanged
  UnivInfoPtr                               0x00084cc0     unchanged
  extValid1                                 0x1dc680ef     unchanged
  ** THE CARD SERVICES GATE, bit 0x00020000:  YES          unchanged
  driver fingerprint 0x00204002                YES          unchanged
  CardBus, SIIG enumerated, USB 2.0 function found          unchanged
```

### The single differing line, and why it is not the patch

```
  stock:  driver-ist = 0x00169a00 ...
  pi1:    driver-ist = 0x00169d50 ...
```

⚠ That is **not** boot-to-boot noise, and it would have been lazy to call it that: `0x00169a00`
appears in **eleven consecutive TiBook logs** across probe versions 2.0 to 2.5, empty and with cards,
including the cb1 ROM swap. It is rock stable, and it moved only when this ROM was installed.

The cause is a size change:

| | data fork | `Parcels` blob |
|---|---|---|
| stock 9.3f1 | 2,782,478 | 2,483,136 |
| **cb1** (parcel-table patch) | **2,782,478** | 2,483,136 |
| **pi1** (MainCode patch) | **2,782,494** | **2,483,152** |

`MainCode`, `Mac68KROM` and `SysEnabler` are all unchanged in size. But the `MacROM` parcel is
**LZSS-compressed**, and the altered bytes compress 16 bytes worse, so the ROM grew by 16 bytes and
a downstream allocation landed 0x350 later.

⇒ ★ **And that explains why cb1 never moved it**: cb1's ROM is byte-for-byte the same *size* as
stock, so nothing downstream shifted. It also matches vectrex's machine, where `driver-ist` moved
from `0x0010f4b0` to `0x0012cdf0` when cb1 was installed and then stayed put across two runs.

⚠ **Worth remembering as a general fact: an edit inside a compressed parcel changes the ROM's size,
and a changed ROM size moves runtime allocations.** Harmless, but it will show up in any future
before-and-after diff and should not be mistaken for a symptom.

### ⇒ WHAT IS NOW PROVEN, AND WHAT IS NOT

✅ **Proven on hardware:** the insertion point, the `bsr.w` displacement, the hand-assembled `ori.l`
encoding, the stub's return, tbxi's `MainCode` rebuild path, and the automatic 68K checksum
recomputation. The whole mechanism.

⛔ **Not tested:** the bit's *effect*. It was already set on this machine, which is exactly what made
the test safe and exactly what it cannot tell us. The first machine where this patch changes
anything will be an aluminium PowerBook.

⛔ **And still gated on vectrex's 2.5 reading.** If his gate bit is already set, this ROM is aimed at
the wrong thing and must not be sent.

## 3hh. ⚠ IF HARDWARE IS EVER BOUGHT, IT MUST BE A 17-INCH. THE OTHER TWO ARE NOT OPTIONS.

Owner's correction, 2026-09-11, and it materially raises the cost of the hardware route:

| model | why it cannot serve |
|---|---|
| **12-inch AlBook** | ⛔ **has no CardBus slot at all** — the footprint could not fit one |
| **15-inch AlBook** | ⛔ its graphics hardware is **not OS 9 compatible**, so it cannot run the OS under test |
| **17-inch AlBook** | ✅ the only model with both a CardBus slot and OS-9-capable graphics |

⇒ I had suggested a 12-inch as the cheap way in. That is wrong twice over. **The 17-inch is the
rarest and most expensive of the three**, so "buy a machine" is a materially bigger commitment than
I implied when weighing it.

⇒ **This sharpens the decision rather than changing the logic.** The hardware route still matters
most in the branch where vectrex's gate bit reads SET, because that is the branch with no lead at
all. But the price of entry is a 17-inch AlBook, not any aluminium PowerBook.

## 3ii. ✅ cb2 COMPOSES ON THE TiBOOK, AND TWO OF MY EXPLANATIONS WERE WRONG

2026-09-11. `MacOSROM.tibook-cb2.hqx`, all three patches on the TiBook's own 9.3f1, SIIG inserted.

**It booted and CardBus is fully functional**: gate bit YES, driver fingerprint YES, `SOCKET: BOUND`,
`MACHINE: YES`, `CARD: YES`, NEC USB 2.0 function found at function 2. The three patches compose.

Only two lines differ from the pi1 run, and both are worth more than the pass itself.

### ⚠ 1. `slot-names` GROWS FROM 4 TO 8 BYTES, AND GATE 1 DOES IT

| run | patches | `slot-names` |
|---|---|---|
| TiBook 2.3, 2.4, 2.5 empty, 2.5 nec | none | **4** |
| TiBook **pi1** | capability bit only | **4** |
| TiBook **cb2** | gate 1 + gate 2 + bit | **8** |
| vectrex 2.4, 2.5 | gate 1 + gate 2 (cb1) | **8** |

⇒ **Gate 1 changes a device-tree property**, on both machines, and nobody had seen it.

⚠⚠ **Which corrects 3k.** I wrote that cb1 produced a log *"byte-identical to the stock-ROM
baseline"* and called it *"zero regression, to the byte"*. That was measured with **probe 1.9**,
which printed a fixed list of six properties and could not enumerate. The claim was true of what 1.9
could see and **I stated it more broadly than the instrument supported** — the same error as citing
the Stor precedent from a probe that could not see non-USB nodes.

⚠ The mechanism is unknown and I am not guessing at it. What is measured: the value grows by four
bytes when the generic parcel is used instead of the chip-specific one, on two different machines.

✅ **And it appears harmless.** The TiBook with cb2 has fully working CardBus, and vectrex has run
with `slot-names(8)` since cb1 with no ill effect attributable to it.

### ⚠ 2. MY `driver-ist` EXPLANATION DOES NOT HOLD

3gg said the 16-byte ROM growth explained `driver-ist` moving from `0x00169a00` to `0x00169d50`.

```
  stock 9.3f1    2,782,478    driver-ist 0x00169a00
  cb1            2,782,478    driver-ist 0x00169a00
  pi1            2,782,494    driver-ist 0x00169d50
  cb2            2,782,494    driver-ist 0x00169a00   <- SAME SIZE as pi1, different address
```

⇒ **Same ROM size, different allocation.** So size does not explain it, and neither does
"boot-to-boot noise", which eleven identical readings had already ruled out.

⇒ **Honest position: unexplained.** It is benign, since every other value in the log is correct on
every run, and it is not worth a hardware cycle to chase. Recorded so that nobody builds on the size
story, which was mine and was wrong.

⇒ ★ **Both corrections come from the property enumerator**, which is the instrument that has now
earned itself three times: it found `driver-ref` and `SocketNumber`, it exposed `slot-names`, and it
falsified a claim I had made with a weaker tool.

## 3jj. ⛔⛔ VOID. EVERY CLAIM BELOW IS FALSE. SEE 3kk. Kept only as the record of the error.

> ⛔⛔ **DO NOT READ THIS SECTION AS FINDINGS.** It was written from a **stale log** that I never
> validated. The measurement it reports never happened. The opposite is true and is measured in 3kk:
> **the patch propagates, the 68K block runs, and `cb2` is viable.** Nothing below is safe to cite.

2026-09-11. `MacOSROM.tibook-bit63.hqx`: stock 9.3f1 with `ori.l #$80000000,0x28(%a4)` in place of the
gate bit, chosen because that bit is CLEAR on the TiBook so its effect would be visible.

```
  extValid1  (external features 32 to 63) 0x1dc680ef     <- I READ THIS OFF A STALE FILE.
                                                            The real bit63 run reads 0x9dc680ef.
```

⇒ ⛔ ~~The `ori` does not reach the record that userland, and therefore Card Services, reads.
`albook-cb2` would have booted on vectrex's machine and changed nothing whatsoever.~~ **FALSE.**

⇒ ★ **This is exactly what the test existed for.** Every prior test ran where the gate bit was
already set, so the patch was a no-op by design: they proved the code runs and could not prove its
effect lands. One boot on a machine we own has stopped a dead ROM reaching a tester, and stopped the
"it booted and nothing changed" round trip that would have followed.

### ⚠ THE LEADING EXPLANATION, AND IT IS AN ERROR I MADE EARLIER

When I searched for what writes `UnivInfoPtr` (3ee), I found two 68K stores and one PowerPC
`lwz`/`stw` pair in `PrivateInterfaceLib`, and **dismissed the PowerPC pair as "the LMGet/LMSet
accessor, not a builder"**.

⇒ ⚠⚠ **On a NewWorld Mac the accessor is very likely how it actually gets set.** The 68K startup
code at `0x100`-`0x1d90` is classic-Mac boot sequence, and much of it is bypassed on these machines
because the PowerPC boot path does the equivalent. The record already exists in RAM before the 68K
ROM starts, which 3ee established; if the 68K relocation routine is legacy code NewWorld never
executes, then our stub never runs, the machine boots exactly as before, and the bit never moves.

**That fits every observation**: the boot is normal, nothing is disturbed, and nothing changes.

⚠ It is a hypothesis. I dismissed the accessor once already on a wrong reading, and I am not
compounding that by treating its opposite as established.

### ⇒ THE NEXT TEST, AND IT IS ONE BOOT

**Does the stub run at all?** Make it store a recognisable sentinel into an unused low-memory
location as well as doing the OR, and have the probe read that location back.

| sentinel | meaning |
|---|---|
| **present** | the stub runs, and something REPLACES the record afterwards |
| **absent** | ⭐ the stub never runs, the 68K relocation is dead code on NewWorld, and the whole 68K route is wrong |

Those need completely different follow-ups, and nothing else distinguishes them.

⇒ ★ **This test was built and run, as 2.6, and it is what caught the error.** The sentinel is
PRESENT. See 3kk.

⛔ ~~Do not send vectrex anything until this is answered. `albook-cb2` is staged but must not go
out: it is now known not to work.~~ **FALSE, and reversed in 3kk: `albook-cb2` is cleared to send.**

## 3kk. ⛔⛔ RETRACTION: 3jj IS WRONG. I ANALYSED A STALE LOG. THE PATCH DOES PROPAGATE.

2026-09-11. 2.6 on the TiBook, with the bit63 ROM still installed:

```
  extValid1  (external features 32 to 63) 0x9dc680ef      <- 0x1dc680ef WITH bit 0x80000000 SET
```

⇒ ★★★ **The `ori` reaches the record. The mechanism works end to end. `cb2` is not dead.**

### ⭐ And the banked logs make it a controlled experiment, with two controls

Three ROMs, same machine, same probe family, `extValid1` read back each time:

| ROM installed | what it patches | `extValid1` | |
|---|---|---|---|
| `pi1` | nothing (no-op `nop` stub) | `0x1dc680ef` | control |
| `cb2` | gates 1 + 2 only, no ProductInfo patch | `0x1dc680ef` | control |
| **`bit63`** | **`ori.l #$80000000,0x28(%a4)`** | **`0x9dc680ef`** | **treatment** |

⇒ The difference is `0x80000000` **exactly**, it appears **only** under the ROM that ORs it, and the
two controls agree with each other to the bit. There is no reading of that table other than "our
instruction executed and its result landed in the record".

⇒ ⭐ **This also retroactively validates `pi1` and `cb2` as controls.** They were run to prove a ROM
boots; they turn out to be the baseline that makes this one measurement conclusive.

⇒ ⚠ **Currently installed on the TiBook: `bit63`.** It must be swapped back before the TiBook is
used for anything else, since it is a test ROM carrying a meaningless sentinel bit.

### What went wrong

The file I read as "the bit63 run" was **byte-identical to the cb2 log banked an hour earlier**.
It was a stale copy on the share, and I analysed it without checking.

⚠⚠ **CLAUDE.md says, in as many words: "Validate the run before analysing it... A stale appended log
and a wrong app version each cost a cycle."** The version banner said 2.5, which was correct for that
test, so the version check alone would not have caught it. **The check that would have caught it is
the one I ran only afterwards: compare against the previous log.** One `cmp` would have done it.

⇒ On that stale reading I declared a false negative, told the owner `cb2` would do nothing, wrote
3jj, and came within one instruction of abandoning a working approach. **The correction came from a
build I had designed to answer a different question.**

### And the fresh data explains everything, in the right direction

```
  UnivROMFlags   0x0DD4  0xc003bf1c   == record extValid     MATCH
  UnivROMFlags1  0x2408  0x1dc680ef   != record extValid1 (0x9dc680ef)
  UnivROMFlags2  0x240C  0x00000000   == record extValid2    MATCH
```

The low-memory copies are written at `0x16a`-`0x176`, **long before** the relocation at
`0x1d08`-`0x1d90` where our stub sits. So they hold the pre-patch values and the record holds the
post-patch one, and `extValid1` is the only one that differs because it is the only one we touch.

⇒ **That is exactly the expected signature**, and it confirms four things at once:

1. **The 68K startup block runs** on a NewWorld Mac. My 3jj hypothesis that it was dead legacy code
   is wrong too.
2. **Our patch site is live code.**
3. **The OR reaches the record that `UnivInfoPtr` points at.**
4. **That is the record Card Services reads**, since its init dereferences `UnivInfoPtr`.

### ⭐ And `albook-cb2` re-verified from the SHIPPING ARTIFACT, not from the build name

`tbxi dump` on the staged `.hqx` itself, because "never hand a tester an unverified build" means
verifying the bytes that will actually boot, not the ones I believe I built:

| gate | what it must contain | staged `albook-cb2` |
|---|---|---|
| 1, parcel | `prop flags=0x0000c a=cardbus-bridge b=cardbus` | ✓ present |
| 2, whitelist | `li r4,0xac56` in `ti1210-1.0d1.pef` | ✓ present, and **zero** occurrences of stock `ac1e` |
| 3, ProductInfo | `ori.l #$00020000,0x28(%a4)` at `0x1DA2` | ✓ `00ac 0002 0000 0028` |

⇒ ★★★ **And the diff against the boot-proven `tibook-bit63` is ONE CONSTANT.**

```
  tibook-bit63 (booted, effect measured)   00ac 8000 0000 0028   ori.l #$80000000,0x28(%a4)
  albook-cb2   (to send)                   00ac 0002 0000 0028   ori.l #$00020000,0x28(%a4)
```

Same branch at `0x1D90` (`6100 0010`), same displaced `21cc 0dd8`, same `4e75`. **The mechanism is
not similar to the proven one, it is the proven one with a different immediate.**

⇒ ⭐ **`MacOSROM.albook-cb2.hqx` is cleared to send.** Everything testable without an `ac56` machine
now passes.

⚠ The one thing still untested remains what it always was: whether Card Services, once past the
gate, actually works on that hardware. Unchanged by any of this.

★ And 2.6 was not wasted on a question that turned out to be moot. Its low-memory reading is what
caught the error, and it independently establishes the ordering between the two writes.

## 3ll. ★★★★★★ LarsG5's THREE LOGS. ONE BIT IN NINETY-SIX, AND IT IS OURS.

2026-09-14. LarsG5, a **second** PowerBook5,1, probe 2.5, three runs: stock ROM with his NEC USB
card, cb1 with the same card, and cb1 with a Linksys WPC54G. All three banked under
`logs/field/larsg5-2.5-*.log`, all three md5-checked against the banked set before being read.

### ⇒ THE RESULT: the working machine and the dead one differ by EXACTLY ONE BIT

| capability word | TiBook (CardBus works) | AlBook (dead, both testers) | XOR |
|---|---|---|---|
| `extValid`  bits 0-31 | `0xc003bf1c` | `0xc003bf1c` | `0x00000000` |
| `extValid1` bits 32-63 | `0x1dc680ef` | `0x1dc480ef` | **`0x00020000`** |
| `extValid2` bits 64-95 | `0x00000000` | `0x00000000` | `0x00000000` |

⇒ ★★★★★★ **Across all ninety-six capability bits, exactly one differs, and it is precisely the bit
we identified by disassembling `PCCard.pef`'s CFM init.** That bit was found by reading code, before
any of these three logs existed. This is the prediction landing.

⇒ ⭐ **And our patch makes the AlBook's record byte-identical to the TiBook's.** Not similar. Equal.

### ⇒ INDEPENDENT REPLICATION: n was 1, and it is now 2

`vectrex` and `LarsG5` are different people, different machines, different cards:

```
  vectrex extValid1 0x1dc480ef
  LarsG5  extValid1 0x1dc480ef      XOR 0x00000000
```

Also identical on both: `productKind 0x7f`, `decoderKind 0x1a`, `hwCfgWord 0x4d80`, record version 2.
Only `UnivInfoPtr` differs (`0x00044e40` vs `0x000c4b40`), which is just where the record landed in
RAM and is expected to vary.

⇒ ★ **The clear gate bit is a property of the MODEL, not of one machine or one person's ROM state.**
Everything before this rested on a single log from a single tester. `albook-cb2` is now known to be
the right ROM for **both** of them.

### ⇒ GATE 1 PROVEN AGAIN, AND THIS TIME WITH A PROPER BEFORE AND AFTER

LarsG5 ran stock and cb1 on the same machine with the same card in the slot. One variable:

| ROM | `driver,AAPL,MacOS,PowerPC` | properties on the node |
|---|---|---|
| stock | **ABSENT** | 39 |
| cb1 | **PRESENT** | 43 |

The four that appear are `driver,AAPL,MacOS,PowerPC`, `driver-descriptor`, `driver-ptr`,
`driver-ref`. ⇒ ⭐ **This is a cleaner demonstration of gate 1 than anything vectrex sent**, because
vectrex only ever ran the patched ROM. The generic `cardbus-bridge` parcel attaches a socket driver
to real `ac56` silicon, measured as a controlled pair.

### ⚠⚠ CORRECTION: THE "DECISIVE NEC TEST" IS VOID, AND I SHOULD RETIRE IT

3s and 3v set up LarsG5's NEC card as the test that would separate two hypotheses:

| hypothesis | what the NEC card would show |
|---|---|
| gate 2 passed, vectrex simply has no SCSI driver | the NEC publishes as OHCI |
| gate 2 rejected the PCI1510 | nothing publishes |

**Nothing published. That table says gate 2 rejected the chip. The table is wrong.**

⇒ It was written on 2026-09-10, **before 3bb found gate 3**. Card Services never initialises on this
machine at all, so *no* card could publish whatever gate 2 did. **The test cannot discriminate its
two hypotheses any more, and reading it as though it could would have sent us back to re-open a gate
that is already correctly patched.**

⚠ This is the second time a conclusion designed before a later discovery nearly got applied after it.
the rule that a retracted claim is untested, not closed covers retracted claims; this is the mirror image, a
**still-standing claim whose premise expired**. A test's discriminating power is only valid against
the hypothesis set that existed when it was designed.

### ⇒ AND THE GESTALT ERROR CONFIRMS THE GATE-3 MECHANISM INDEPENDENTLY

All three runs: `Gestalt 'pccd' returned an error 0x0000ea51`. That is **-5551,
`gestaltUndefSelectorErr`**: the selector is not registered at all.

⇒ ★ Not "registered but reporting no CardBus". **Absent.** That is exactly what the disassembly
predicted: `PCCard.pef`'s init tests the bit, finds it clear, and returns `noErr` having registered
nothing. The TiBook returns `0x0000000e` from the same call. ⇒ **The mechanism is confirmed from the
outside, on hardware, without a debugger.**

### ⇒ THREE CARD CLASSES NOW, ALL UNPUBLISHED, ALL WITH THE STACK ABSENT

| tester | card | raw sweep sees | published |
|---|---|---|---|
| vectrex | SeriTek/1SM2 (SATA) | 8 functions, `0x35121095` | nothing |
| LarsG5 | NEC USB (`0x00351033` x2 OHCI, **`0x00e01033` EHCI**) | 3 functions | nothing |
| LarsG5 | Linksys WPC54G (Broadcom `0x431814e4`) | 1 function | nothing |

⇒ The blocker is upstream of anything card-specific, which is what gate 3 predicts.

⇒ ⭐ **LarsG5's card really does expose a USB 2.0 EHCI function** (`0x00e01033`, class `0x0c0320`).
That is the function `cbrel` would bind to, so the USB 2.0 payoff in 3q is confirmed to be physically
present on his hardware.

⚠ **The Linksys will never work as a network card.** OS 9 has no BCM4318 driver, so it cannot,
even with a perfect CardBus stack. Worth saying to him plainly so a later "the wifi card still does
nothing" is not read as our failure.

### ⭐ BUT "A PROBE, NOT A TARGET" UNDERSOLD IT, AND THE OWNER CAUGHT THAT

I first wrote the Linksys off as merely telling us "whether the slot sees a card at all". ⛔ **That is
wrong twice over.** The owner asked the obvious question: if the slot is alive, should the log not
still detect it?

**Yes, and 3t already measured exactly that.** The Stor card in the TiBook, which OS 9 cannot drive
at all, still produced **three published nodes**. Card Services publishes what it enumerates, driver
or no driver. And the raw sweep already sees the card regardless, on a dead stack too, so "sees a
card at all" was never what this test contributes.

⇒ ★★ **The Linksys is therefore the CLEANEST discriminator we have for unknown 3**, because nothing
downstream can confuse the reading:

| cb2 result with the Linksys in | meaning |
|---|---|
| a `pccard-pci14e4,4318` node appears | ⭐ the socket enumerated. Gate 3 was the last blocker, and the stack works on `ac56` silicon |
| stack alive, **nothing** published | ⛔ the 3t signature: the driver refused the silicon, and gate 2 is a real problem after all |

With the NEC, a non-result is ambiguous between those and a driver-binding failure. With the Linksys
there is no driver to bind, so the published node is the whole expected result.

⇒ ⚠ **I had it backwards: the card OS 9 cannot drive is the better instrument, precisely because it
cannot be driven.** The post has been corrected to ask him to test it deliberately rather than as an
afterthought.

## 3mm. ⭐ THE PATCHED CODE IS THE SAME CODE IN BOTH ROMs, AND ONE CHEAP TEST REMAINS

2026-09-14, asked "how confident are you". Decomposing it exposed one weak link, and one measurement
that strengthens it.

### The weak link

`bit63` proved the stub runs **on a PowerBook3,4 running a 9.3f1 ROM**. cb2 must run on a
**PowerBook5,1 running 10.2f1**. Different machine generation, different ROM build. 3jj's hypothesis
that the 68K relocation might be legacy code some machines never execute was discredited *for the
TiBook*, not for the AlBook. ⇒ **"It ran there" is not "it runs here."**

### The measurement, comparing the two UNPATCHED bases

| region | bytes | differ |
|---|---|---|
| relocation + publish `0x1D00-0x1DB0`, where our stub lives | 176 | **0, byte-identical** |
| low-memory writes `0x160-0x180` | 32 | **0, byte-identical** |
| wider startup block `0x100-0x1DB0` | 7344 | 60, all outside both windows |

⇒ ⭐ **The exact code we patch is the same code in both ROMs, at the same offsets.** So the question
is no longer "is the AlBook's version of this routine different" but only "is this routine reached on
MacRISC3". That is a strictly smaller doubt.

### ⇒ AND IT IS ANSWERABLE BEFORE ANYONE SWAPS A ROM

2.6 dumps `UnivROMFlags`/`UnivROMFlags1` at `0x0DD4`/`0x2408`. Those are written by the identical
`0x160-0x180` block, **long before** our patch site. So running **2.6 on their CURRENT cb1 ROM**,
with no ROM swap at all, answers it:

| 2.6 on cb1 shows | meaning |
|---|---|
| globals populated (`0xc003bf1c` / `0x1dc480ef`) | ⭐ the 68K startup block demonstrably runs on a PowerBook5,1, and the last real doubt about cb2 is gone |
| globals empty or garbage | ⛔ that block does not run here, **cb2 would be a no-op**, and we learn it without a ROM swap |

⇒ ★ **This costs one app launch and no reboot.** It is the cheapest remaining measurement in the
project and it de-risks the main uncertainty either way.

### Honest confidence, decomposed rather than as one number

| step | confidence | basis |
|---|---|---|
| cb2 boots on the AlBook | ~97% | cb1 booted on both machines; patch site verified identical; tbxi recomputes both checksums, proven four times |
| the stub executes there | ~88% | identical code at identical offsets, but MacRISC3 never measured. **The test above settles this** |
| the bit un-gates Card Services | ~88% | disassembly of the init; `gestaltUndefSelectorErr` is the predicted signature; one bit in 96 separates working from dead |
| **⇒ Card Services comes alive** | **~75%** | compound of the above |
| a card then actually works | lower again | unknown 3, untouched by any of this |

⚠ These are judgements, not measurements. The point of the decomposition is that **the weakest link
is the one thing we can still cheaply test.**

## 3nn. ★★★★★★★ SOLVED. CARD SERVICES IS RUNNING ON AN ALUMINIUM POWERBOOK.

2026-09-15. vectrex, `cb2`, four runs of 2.6: stock empty, cb2 empty, cb2 + Adaptec SCSI, cb2 +
SeriTek. All four md5-checked as fresh before reading. Banked as `logs/field/vectrex-2.6-*.log`.

### ⇒ STOCK vs cb2, EMPTY SLOT, ONE MACHINE, ONE VARIABLE. EVERY LINE FLIPPED.

| reading | stock ROM | **cb2** |
|---|---|---|
| `Gestalt 'pccd'` | error `0xea51` (selector absent) | **`0x0000000e`** |
| `extValid1` | `0x1dc480ef` | **`0x1dc680ef`** |
| the gate bit | no | **YES** |
| `driver,AAPL,MacOS,PowerPC` | ABSENT | **PRESENT** |
| `bus-range` | ABSENT | **first 1, last 5** |
| **driver fingerprint `0x00204002`** | no | **YES** |
| `0x8c` MFUNC routing | `0x00001000` | **`0x00001072`** |
| `0x80` system control | `0x08449060` | **`0x0864d062`** |
| subordinate bus | `0x01` | **`0x04`** |

⇒ ★★★★★★★ **`0x0000000e` is byte-for-byte the known-good TiBook value.** Card Services is up, with
`CARDBUS SUPPORTED: YES`, on a machine Apple never shipped OS 9 for.

### ⇒ AND UNKNOWN 3 IS ANSWERED: THE ti1210 DRIVER **DOES** DRIVE PCI1510A SILICON

This was the last item in section 4 that could kill the project, and the one I said only hardware
could settle. It is settled, and the answer is yes. Four independent signals, all in the same run:

1. **The driver fingerprint at `0x80` reads YES.** It never did before, on any machine, in any run.
2. **MFUNC routing at `0x8c` changed, `0x1000` to `0x1072`.** ⇒ ⭐ **The driver actively programmed
   the interrupt routing.** That was the exact worry in unknown 3: that OF would leave the pins routed
   the OS X way and a PCI1210-era driver would never touch `0x8c`. **It touched it.**
3. **`bus-range` appeared**, along with a new `SocketNumber` property.
4. **Subordinate bus went 1 to 4**, so it allocated bus numbers for a card behind the bridge.

### ⇒ CARDS ENUMERATE AND PUBLISH

| card | published nodes |
|---|---|
| Adaptec SCSI | `pccard12f,cb01` + `pci9004,6075`, class SCSI, **2 nodes** |
| SeriTek/1SM2 | `pccard-pci1095,3512` + `pci1095,3512`, class mass storage, **2 nodes** |

⇒ And vectrex reports the SeriTek **appeared on the desktop** as an unnamed grey card icon. ⇒ The
stack is not merely initialising, it is enumerating real hardware and surfacing it to the Finder.

### ⇒ ⭐ AND THE STOCK RUN RETROACTIVELY SETTLES 3mm's WEAK LINK

3mm called "does the 68K startup block run on MacRISC3" the one real remaining doubt and put it at
~88%. The **stock** log answers it outright, because nothing patches the record there and all three
globals therefore match it:

```
  UnivROMFlags  matches the record's extValid  : YES
  UnivROMFlags1 matches the record's extValid1 : YES
  UnivROMFlags2 matches the record's extValid2 : YES
  => THE 68K STARTUP BLOCK RAN.
```

⇒ ★ **The instrument built for a question answered it on the control run, before the treatment was
even read.** 3mm's proposed pre-test turned out to be unnecessary only because vectrex ran the
control anyway. The confidence decomposition was right about where the risk was.

### ⚠ THE NEW PROBLEM, AND IT IS A MUCH BETTER ONE

vectrex: *"prior to installing driver, it showed up on the desktop as a grey card, no name attached.
I installed the driver, it disappeared."*

⇒ The card enumerates and publishes **without** the vendor driver. Installing the SeriTek driver
makes it vanish. That is a **driver matching and claiming** problem, several layers above anything
this investigation has been about, and it is the ordinary kind of problem with ordinary ways to
attack it.

⚠ **Do not assume the driver is at fault.** Equally consistent: the driver claims the node, replaces
the generic one, and then fails or does not publish a volume. The next probe run with the driver
installed would say which, since the node listing would show what replaced what.

### ⚠ CORRECTING vectrex's READING OF HIS OWN SCREENSHOTS

He notes *"Screenshots indicate the cards appear with the same vendor ID"*. Both shots show
`Card vendor ID: 104C`, `Card model: TXN,PCIXXXX-00`.

⇒ **`104C` is Texas Instruments: that is the BRIDGE, not the card.** Apple System Profiler is showing
the CardBus controller sitting in the PCI slot and is not descending to the secondary bus. The cards
themselves have distinct IDs and the log has them: `9004:6075` and `1095:3512`. ⇒ Nothing is wrong
with card identification, and ASP showing the same thing twice is expected.

## 3oo. ⚠ THE MFUNC LEAD DECODED, AND IT FALSIFIES MY OWN HYPOTHESIS

2026-09-15. The owner reports the SeriTek driver is **known good**, used on a TiBook without issue.
⇒ Card fine, driver fine, so the difference is the machine. That justified decoding the TI registers
against real definitions rather than guessing.

**Prior art, per the standing rule to read prior art before disassembling:** Linux `drivers/pcmcia/ti113x.h` and
`yenta_socket.c`. Nothing relevant was on disk; these are the authority for the bit meanings.

### The decode, all three states

| | `0x8c` MFUNC | `0x92` IMODE | `0x93` diagnostic | `0x91` card control |
|---|---|---|---|---|
| **TiBook, WORKS** | MFUNC0=INTA, MFUNC3=0 | **PCI_ONLY** | PCI_IREQ PCI_CSC **ASYNC_CSC** | SPKROUTEN **IFG** |
| **AlBook cb2** | MFUNC0=INTA, **MFUNC3=IRQSER** | **PCI_ONLY** | PCI_IREQ PCI_CSC | SPKROUTEN |
| AlBook stock | MFUNC0=0, MFUNC3=IRQSER | ALL_SERIAL | PCI_IREQ PCI_CSC | (none) |

### ⭐ WHAT THE DRIVER DID, AND IT IS EXACTLY RIGHT

Stock to cb2, the driver moved the chip from **ALL_SERIAL** to **PCI_ONLY** and routed **INTA onto
MFUNC0**. ⇒ **That is precisely Linux's parallel-interrupt fallback path**, arrived at independently
by a driver written years earlier. Apple's ti1210 is doing the correct thing on 1510 silicon.

### ⛔ AND MY "INTERRUPTS GO TO A NONEXISTENT ISA BUS" IDEA IS DEAD

I formed it on the MFUNC bit alone and it was wrong. `TI1250_DIAG_PCI_IREQ` (0x40) governs
PCI-versus-ISA for CardBus interrupts, and it is **SET on both machines**, as is `PCI_CSC`. ⇒ CardBus
interrupts are routed to PCI on the AlBook, exactly as on the TiBook. ⚠ **Checking before reporting
is the only reason this did not become another retracted claim.**

### ⚠ AND MFUNC3 IS PROBABLY A RED HERRING TOO

`TI122X_MFUNC3_IRQSER = 0x00001000` is a real named constant and it is the one MFUNC bit that
differs. But two things argue it is inert here:

1. **IMODE is `PCI_ONLY` on both**, so the part signals on INTA. A pin still muxed to IRQSER is not
   the signalling path.
2. ⇒ ⭐ **Linux would leave it set too.** Its parallel fallback does only
   `mfunc = (mfunc & ~TI122X_MFUNC0_MASK) | TI122X_MFUNC0_INTA`. It never clears MFUNC3. So the state
   our ROM leaves the chip in is a state Linux itself considers correct.

### ⇒ WHAT ACTUALLY REMAINS, AND NONE OF IT IS OBVIOUSLY CAUSAL

| difference | TiBook | AlBook | note |
|---|---|---|---|
| MFUNC3 | 0 | IRQSER | inert under PCI_ONLY, and Linux leaves it too |
| `0x80` bit `0x08000000` | clear | set | undefined in `ti113x.h`; set on the AlBook in **stock too**, so the driver never touches it |
| `0x93` ASYNC_CSC | set | clear | card-status-change timing, not the data path |
| `0x91` IFG | set (card in) | clear (card in) | ⏭ the one worth a second look |

⇒ **The evidence does not support "the interrupt path is broken."** Every bit Linux treats as
decisive matches the working machine.

### ⇒ ⭐ SO THE CHEAPEST NEXT QUESTION IS NOT A REGISTER QUESTION

⚠ **Was a drive actually attached to the SeriTek?** If not, then "generic card icon disappears once
the driver loads" is **correct behaviour, not a fault**: the unclaimed-card icon goes away precisely
because a driver claimed the card, and no volume appears because there is no drive to mount.

⇒ That costs one question and would close the whole line of enquiry. **Ask it before any more
register work.** The pending run with the driver installed will also show whether the driver's node
replaced the generic one, which separates "claimed and idle" from "claimed and failed".

## 3pp. ★★★★ THE SeriTek IS AN OS 9 CARD, IT IS DOCUMENTED TO NEED SCSIProbe, AND IT IS **OUR** SILICON

2026-09-15. ⚠ **First, a premise correction.** 3oo opened with "the driver is known good on a TiBook".
The owner has retracted that: it was a conflation with LarsG5's report about **his NEC USB card**.
**vectrex never confirmed the SeriTek works under OS 9 anywhere.** ⇒ 3oo's register decode stands,
because it rests on log data, but its framing ("card fine, driver fine, so it is the machine") was
unsupported and is withdrawn.

### ⇒ 1. IT IS AN OS 9 CARD. THE WORRY THAT IT IS OS X ONLY IS WRONG.

FirmTek's own product page: *"Supports Mac OS 9, Mac OS X, Windows, and Linux"*. Their compatibility
matrix for the 1SM2:

| OS | machines | bootable |
|---|---|---|
| `10.5.x, 10.4.x, OS 9` | **Cardbus Compliant PowerBook G4** | yes, on compatible machines |

⚠ Note what "Cardbus Compliant PowerBook G4" meant in their era: **the Titanium**. The AlBook was
never an OS 9 machine, so it could not have been on anyone's compatibility list. That is a statement
about OS 9 availability, not about the card.

### ⇒ 2. ⭐⭐ AND UNDER OS 9 IT IS **NOT** PLUG AND PLAY. IT NEEDS SCSIProbe.

Multiple independent reports agree: under OS 9 the 1SM2 **registers as a SCSI device**, unlike other
SeriTek and Sonnet SATA products, and **SCSIProbe is used to mount the drives**.

⇒ ★★★ **That may explain vectrex's symptom completely, with no fault anywhere.**

| what he saw | reading |
|---|---|
| grey unnamed card icon before the driver | Card Services enumerated an **unclaimed** card. Expected. |
| icon **disappears** when the driver loads | ⭐ the driver **claimed** it. The card stops being a generic PC Card and becomes a SCSI bus. **Expected.** |
| nothing then appears | ⇒ the documented next step is **SCSIProbe**, which he has not run |

⇒ ⚠ **"It disappeared" may be the success signal, not the failure.** The missing step is mounting.

⇒ And the question from 3oo stands and is now sharper: **was a drive even attached?** A claimed card
with no drive, or with an unmounted drive, produces exactly this.

### ⇒ 3. ★★★★ THE CHIP IS SiI3512. THAT IS OUR OWN eSATA PROJECT'S SILICON.

The log says `pci1095,3512`. our LaCie eSATA SiI3512 project is an OS 9 driver for the **LaCie 130823**,
whose chipset is **Silicon Image SiI3512, PCI `0x1095,0x3512`**. ⇒ **Identical part.**

⇒ ⭐ So if FirmTek's driver turns out not to serve him, **we already have a driver for that exact
silicon** (`v201safe`, the best-rated build).

⚠ **Untested and not a plan yet.** Ours targets a PCI card in a G4 MDD, and a CardBus card in a
PowerBook differs in how it is found and in its config-space path, even though CardBus is
electrically PCI. Worth knowing it exists; not worth claiming it would work.

### ⚠ CORRECTION TO 2, AND A BETTER SOURCE THAN THE ONE I USED

⛔ **It is NOT a SCSI card. It is a SATA card**, and I let the shorthand stand. Our own log says so:

| card | PCI class code | |
|---|---|---|
| SeriTek `pci1095,3512` | `0x00018000` | mass storage, **other** |
| his Adaptec `pci9004,6075` | `0x00010000` | **SCSI** bus controller |

⚠ And my evidence for "presents as SCSI" was a **search-engine paraphrase of a forum post I could not
fetch**, stated far too confidently. ⇒ **The real evidence was already ours**, in
our LaCie eSATA SiI3512 project, on this exact silicon:

> `FEASIBILITY.md` — *Driver family: **SCSI Manager 4.3 HBA/SIM**, not an ATA Interface Module.
> FirmTek's cards "function as SCSI buses in vintage Macs".*
>
> `FINDINGS.md` — *Every SiI3112 card that mounts reliably under OS 9 is one the OS **claims as a
> SCSI bus** via a SIM (a special NDRV) in the card's **declaration ROM**, working through SCSI
> Manager 4.3, not an ATA path.*

⇒ ⚠⚠ **the standing rule to read prior art before disassembling again.** I went to a search engine for a fact this
project had already established, on the same chip, and got a weaker version of it.

### ⇒ ⭐ AND THE BETTER SOURCE CHANGES THE QUESTION

The mechanism is **a SIM in the card's own declaration ROM**, not a drag-and-drop extension. The
1SM2 has the flash for it: our LaCie eSATA SiI3512 project records **SeriTek full ROM = 512K**.

⇒ ★ **So the sharpest free question is one I had not thought to ask: was the card inserted BEFORE
he booted?** Open Firmware scans PCI declaration ROMs at boot. A card hot-inserted afterwards takes a
different path to its ROM driver, if it takes one at all. If the ROM SIM is how this card becomes a
SCSI bus, boot-time presence may be the whole difference.

⚠ Marked as reasoning, not measurement. But it costs one question.

### ⇒ AND THE PROBE CANNOT CURRENTLY ANSWER THE OBVIOUS FOLLOW-UP

`dump_all_props` runs on the **bridge** node only. For the published **card** nodes we print vendor,
device and class and nothing else. ⇒ We cannot tell whether anything **claimed** the card, because we
never look for `driver,AAPL,MacOS,PowerPC`, `driver-ref` or `driver-ptr` on those nodes.

⏭ **That is the single highest-value probe change available**, and it is small: run the existing
property dump on each published card node. It would separate "nothing claimed it" from "the ROM SIM
claimed it" from "the installed driver claimed it" in one run.

### ⇒ ⚠ VERIFICATION PASS ON "IS IT OS 9 COMPATIBLE", PROMPTED BY A CONTRARY CLAIM

The owner reports Gemini says the 1SM2 is **not** OS 9 compatible. Re-checked across independent
sources rather than re-reading the vendor page.

| source | independence | says |
|---|---|---|
| FirmTek product page | vendor | *"Supports Mac OS 9, Mac OS X, Windows, and Linux"* |
| FirmTek compat matrix | vendor | OS 9 listed. ⚠ my weakest source, a small-model extraction |
| **OWC / MacSales listing** | **independent retailer** | verbatim OS list includes **`"Mac OS 9.xx"`** |
| Macintosh Repository | independent archive | ships a **`SATA Enabler Extension 5.1.4`**, and 1SM2 is in its product list |
| our LaCie eSATA SiI3512 project | **ours** | FirmTek cards *"function as SCSI buses in vintage Macs"* via a ROM SIM |
| user reports | independent | OS 9 support *"limited"* but present; registers as SCSI; SCSIProbe mounts |

### ⇒ ⭐ AND I FOUND WHAT GEMINI IS ALMOST CERTAINLY KEYING ON

**FirmTek's current download page offers exactly one driver for the 1SM2: version 5.3.2, for
`"Mac OS X 10.4 and 10.5"`. There is no OS 9 driver download.**

⇒ ⚠ **But that is not evidence against OS 9 support, and it cuts the other way.** Two readings, both
consistent with the card working:

1. ⭐ **The OS 9 path does not need a per-card download**, because the SIM is in the card's own 512K
   ROM, exactly as our LaCie eSATA SiI3512 project found for this silicon. What OS 9 needs alongside it is
   the generic **SATA Enabler extension**, which is what the archive holds.
2. FirmTek pruned legacy downloads over two decades; the page now serves the 10.4/10.5 era.

⇒ ⛔ **"No OS 9 driver on the vendor's current download page" is a fact. "Not OS 9 compatible" is an
inference from it, and it is contradicted by the vendor's own spec, an independent retailer's spec,
an archived classic-Mac extension, and user reports of it working.**

### ⇒ ★★★ WHICH MAKES ONE QUESTION FAR MORE IMPORTANT THAN THE OTHERS

**What, exactly, did vectrex install, and where did he get it?**

⇒ If he went to FirmTek's download page, **the only thing there is an OS X driver**. Installing an
OS X driver package while running OS 9 would at best do nothing and at worst drop something
inappropriate into the System Folder.

⇒ ⭐ **"I installed the driver, it disappeared" fits that exactly.** The remedy would be the
**`SATA Enabler Extension 5.1.4`** from the Macintosh Repository archive instead.

⚠ Hypothesis, not measurement. But it is cheap, specific, and has a named fix.

### ⚠ AND THE HONEST ANSWER TO "100%"

⛔ **No, and I should not have implied certainty earlier.** What is supportable:

- ✅ **Officially specified as OS 9 compatible** by the vendor and an independent retailer.
- ⚠ **Reported as working but "limited"**, and explicitly **not** plug and play.
- ⛔ **The correct OS 9 software is not on FirmTek's current download page**, which is a real
  practical obstacle and probably the root of the contrary claim.
- ❓ **Never verified by us on any machine**, and never verified by vectrex on a TiBook either.

### ⇒ WHAT TO ASK vectrex, IN ORDER, BEFORE ANY REGISTER WORK

1. **Is a drive actually connected to the SeriTek, and is it formatted?**
2. **Has he run SCSIProbe** (or anything else) to mount after installing the driver?
3. Does a **SCSI bus** appear in Apple System Profiler once the driver is in?

⇒ All three cost nothing and any one of them could close this out.

## 3qq. ✅ 2.8 VERIFIED ON THE KNOWN-GOOD MACHINE, AND 2.7 HAD TWO WRONG VERDICTS

2026-09-15. 2.7 added a per-card claim test. Run first on the TiBook with the NEC card on the STOCK
ROM, where the card demonstrably works, per the standing rule to prove it before asking testers. ⇒ **It found
two defects that would each have misinformed a tester**, and neither was visible from the code.

### ⛔ 1. `driver-ref` IS ABSENT ON A CARD THAT WORKS

```
  driver,AAPL,MacOS,PowerPC YES   driver-descriptor YES   driver-ptr YES   driver-ref no
```

USB devices enumerate and a hub is published, so that card is plainly working. 2.7 called it
**"MATCHED BUT NOT OPEN, the interesting middle case"**.

⇒ ⚠ **My three-state model came from watching the BRIDGE node**, which does carry `driver-ref`
(`driver-ref(2)`), and it does not transfer to card nodes. They are claimed by a different path.
⇒ 2.8 reads an attached driver as **CLAIMED** and prints the measured reference inline, so a missing
`driver-ref` cannot be misread as a fault.

### ⛔ 2. IT WAS CALLING USB DEVICES "CARDS"

The iteration walks **all** descendants of the bridge, so the card's own root hub came through and
2.7 announced a **USB root hub was an unclaimed card**. `PCCardNodeType` marks a real PC Card node,
`AAPL,USBNodeType` a USB device behind one. This machine: **3 card nodes, 2 USB nodes**.

### ⇒ 2.8, SAME MACHINE, SAME CARD

| verdict | 2.7 | 2.8 |
|---|---|---|
| `CLAIMED` | 0 | **3** |
| `UNCLAIMED` | 2 | 0 |
| `not a card, test does not apply` | 0 | **2** |
| **`MATCHED BUT NOT OPEN` (wrong)** | **3** | **0** |

⇒ ✅ Five nodes, all correctly classified, **zero wrong verdicts**. And every reading outside the
card section is byte-identical to 2.7, so nothing else moved.

### ⭐ THE KNOWN-GOOD SIGNATURE WE NOW OWN

| node | driver | descriptor | ptr | ref |
|---|---|---|---|---|
| `pccard-pci1033,35`, the card itself | YES, **2,668 bytes** | YES | YES | no |
| `usb` function nodes | YES, **64,756 bytes** | YES | YES | no |

⇒ A small PC Card driver on the card node, the real OHCI driver on the function nodes. ⇒ **This is
the baseline vectrex's SeriTek gets compared against**, and we had nothing like it before.

⚠ Minor wart, not worth a cycle: the storage-mounting advice prints on every claimed node, including
USB ones. The text is conditional (*"If this is a storage card"*) so it misleads no one.

## 3rr. ★★★★★★ LarsG5's ALBOOK IS NOW NODE-FOR-NODE IDENTICAL TO A WORKING TiBOOK

2026-09-15. LarsG5 ran all four combinations, 2.6 and 2.8 each. Six logs, all md5-checked fresh,
banked as `logs/field/larsg5-2.{6,8}-*`.

### ⇒ cb2 REPRODUCES ON A SECOND ALBOOK, AND THE CARD FULLY ENUMERATES

| | TiBook, NEC card, WORKS | LarsG5 AlBook, cb2, NEC card |
|---|---|---|
| `Gestalt 'pccd'` | `0x0000000e` | **`0x0000000e`** |
| published nodes | `pccard-pci1033,35`, `usb`, `hub`, `usb`, `hub` | **identical, node for node** |
| USB 1.1 functions | 2, both NEC | **2, both NEC** |
| every card node | CLAIMED | **CLAIMED** |
| card-node driver size | 2,668 | **2,668** |
| function-node driver size | 64,756 | **64,756** |
| `bus-range` / subordinate | 1..5 / 4 | **1..5 / 4** |
| `0x91` / `0x92` / fingerprint | `0x03` / `0x40` / YES | **`0x03` / `0x40` / YES** |

⇒ ★★★ **Two `hub` nodes exist, so the OHCI driver initialised and enumerated its root hubs.** The
USB 1.1 stack came up. This is not an enumeration failure.

### ⇒ AND ONLY FOUR THINGS DIFFER, TWO OF THEM TRIVIALLY

| | TiBook | AlBook | reading |
|---|---|---|---|
| `driver-ist` cell 2 | `0x13` | `0x0e` | just a different interrupt number |
| `AAPL,interrupts` | `0x25` | `0x1e` | same |
| MFUNC3 | 0 | **IRQSER** | config difference |
| `0x93` ASYNC_CSC | **set** | clear | config difference |

### ⚠ BUT THE CARD DOES NOT WORK, AND THE SYMPTOM IS VERY SPECIFIC

LarsG5: *"Mouse was working on a boot screen just fine, but as soon as OS 9 finished booting, it
became dead."* and the thumb drive gave *"a message as if I yanked it out of the slot"*.

⇒ ⭐ **It works DURING boot and dies AT THE END of boot.** That timing is the whole clue.

### ⇒ H1, AND IT MUST BE RULED OUT FIRST BECAUSE IT IS FREE: OUR OWN EXTENSION

⚠⚠ **LarsG5 is the CardBus tester for the OS 9 USB 2.0 project.** If our CardBus EHCI
extension is in his System Folder, it binds the EHCI function **when extensions load, which is
exactly when OS 9 finishes booting**.

⇒ On an NEC chip the **EHCI controller owns the ports** unless it routes them to the OHCI
companions. An EHCI driver that initialises the controller and does not hand the ports back would
kill USB 1.1 devices at precisely that moment, and a mass-storage device would report as removed.

⇒ ★★★★★ **This fits the timing better than anything else, costs one reboot to test, and if true the
CardBus work is COMPLETE and the defect is ours.** ⚠ The probe is standalone and never reports
whether our extension is loaded, so this cannot be read out of the logs. It has to be asked.

### ⇒ H2: INTERRUPTS NOT REACHING THE CPU

Open Firmware **polls** USB at the boot screen; OS 9's USB stack is **interrupt driven**. That maps
onto "fine at the boot screen, dead in OS 9" exactly, and a mass-storage driver that never gets its
completion interrupt reports the device as having vanished.

⇒ MFUNC3 = IRQSER is the one interrupt-path config difference against the working machine. ⚠ 3oo
argued it was inert, on the grounds that IMODE is `PCI_ONLY` on both and Linux never clears MFUNC3
either. **That argument is weaker than I made it sound**: Linux leaves it because it is harmless on
the machines Linux runs on, which is not evidence about this one.

### ⇒ H3: ASYNC_CSC, AND IT TURNS ON ONE WORD OF HIS REPORT

If the message named the **card**, that is a card-status-change event and `0x93` bit `0x01` is
directly implicated. If it named the **disk**, it is a USB-level timeout and points at H1 or H2.

### ⇒ THREE QUESTIONS, IN ORDER

1. ⭐ **Is our CardBus USB 2.0 extension installed? If so, disable it and retest.** Free, and the
   highest-value question by a distance.
2. **What did the message actually say** - did it name the card or the disk?
3. **Does a mouse work if plugged in AFTER the desktop appears?** ⇒ If yes, enumeration is fine and
   something at boot-completion is the disruptor, which points hard at H1.

### ⇒ ⭐ AND THE FRAMING HAS CHANGED

**This is no longer a CardBus problem.** The slot works, Card Services runs, the card enumerates,
its drivers load and claim, and its root hubs come up, all identically to a machine where USB cards
work. What remains is a USB problem on a working CardBus slot.

## 3ss. ★★★★★★★ THE SeriTek DOES REAL I/O ON THE ALBOOK. THE DRIVE IS MS-DOS FORMATTED.

2026-09-15. vectrex, cb2, with and without the extension, plus four screenshots.

⚠ **The five logs did not reach this machine**, only the screenshots. Everything below is read from
those and from his own report, and the per-card claim output has NOT been seen. ⇒ Ask for the logs.

### ⇒ WHAT THE SCREENSHOTS ESTABLISH

**1. The card appears on the desktop as a first-class PC Card.** Get Info reads
`Kind: PC Card`, `Where: Lower PC Card slot`.

**2. Silverlining Pro sees it as a SCSI bus**, exactly as our LaCie eSATA SiI3512 project predicted for
FirmTek silicon, with the attached drive under it:

```
  Bus 0: Internal SCSI bus
      DISK 0: ATA M4-CT256M4SSD2
      CPU 7: Power Macintosh
```

**3. ★★★★★★ And it reads the drive's real identity and geometry:**

```
  DISK 0: ATA M4-CT256M4SSD2 (MS-DOS)
  Manufacturer: ATA      Model: M4-CT256M4SSD2      Version: 000F//
  Supports the SCSI 2 standard
  Total capacity = 260 GB (256,060,513,792 Bytes)
  Total sectors  = 500,118,191        Bytes per sector = 512
```

⇒ ★★★★★★★ **That is not enumeration. That is INQUIRY and READ CAPACITY answered by a real drive
over the CardBus link.** Command and response traffic, through the slot, on a 17-inch aluminium
PowerBook. **The data path works.**

### ⇒ ⭐⭐ AND THE REASON NOTHING MOUNTS IS IN THE SAME SCREENSHOT

```
  DISK 0: ATA M4-CT256M4SSD2 (MS-DOS)
                             ^^^^^^^^
```

⇒ **The drive is MS-DOS formatted.** There is no HFS volume to mount, which is why Drive Setup
offered to initialise it and why Silverlining's Mount did nothing. vectrex reached the same
conclusion independently and is retesting with a Mac-formatted drive.

⇒ ⛔ **This was never a CardBus fault, a ROM fault, or a driver fault.** Nothing was broken.

### ⇒ AND HE CONFIRMS THE MANUAL-MOUNT BEHAVIOUR IS NORMAL FOR THIS CARD

*"Having to manually mount a drive via silverlining or scsiprobe is typical behavior for this seritek
card as it behaves like a SCSI disk via the E-Sata connection (as tested on my TiBook)."*

⇒ ★ **He has run this card on his TiBook**, so the SCSI-presentation and manual-mount model is
confirmed by the person holding the hardware, not inferred from a forum paraphrase. 3pp's reasoning
was right and is now first-hand.

### ⇒ ⚠ WHAT THIS DOES AND DOES NOT SAY ABOUT LarsG5's USB CARD

⇒ A working SeriTek data path is **evidence against H2 (interrupts never arriving)** in 3rr, since
SCSI command traffic on the same slot would suffer the same fault.

⚠ **But not conclusive**: Silverlining may be polling rather than using interrupts, and that has not
been measured. ⇒ It shifts weight toward **H1, our own EHCI extension**, without settling it.

### ⇒ ⭐ THE HEADLINE

**CardBus on the 17-inch aluminium PowerBook is functionally complete for this card.** Slot, Card
Services, claim, SCSI presentation and real drive I/O all work. The remaining step is a
Mac-formatted drive.

## 3tt. ★★★★★★ THE LOGS ARRIVED, AND THE A/B CONTROL SETTLES THE SeriTek COMPLETELY

2026-09-15. All five logs validated fresh, distinct, 2.8, PowerBook5,1. Banked as
`logs/field/vectrex-2.8-cb2-*`.

### ⇒ THE EXTENSION IS DEMONSTRABLY WORKING, AND THE CONTROL PROVES IT

Function node `pci1095,3512`, with the SeriTek extension on and off:

| property | ext ON | ext OFF |
|---|---|---|
| **`48-bit LBA`** | **present** | absent |
| **`Channel-0-PATA_Master`** | **present** | absent |
| `rgy,cardpointer` | present | absent |
| `compatible` | present | absent |
| `AAPL,bus-id` | absent | present |

⇒ ★★★★★★ **Those are the driver's own findings written back onto the node.**
`Channel-0-PATA_Master` is classic ATA channel-and-master naming and `48-bit LBA` is the large-address
capability flag. ⇒ **The extension loads, finds the card, probes the attached drive, and records what
it found.** That is a driver completing its job.

⇒ ⭐ And it **corroborates the screenshot independently**: Silverlining reported **500,118,191
sectors**, which is far past the 28-bit limit and therefore *requires* 48-bit LBA. Two different
instruments, same conclusion, neither aware of the other.

### ⇒ SO THE SeriTek QUESTION IS CLOSED

| layer | state |
|---|---|
| slot, Card Services, claim | ✅ working |
| card published, SCSI presentation | ✅ working |
| vendor extension loads and probes | ✅ **working, proven by the A/B** |
| drive identity and geometry read | ✅ working, real command traffic |
| volume mounts | ⛔ **drive is MS-DOS formatted. Nothing to mount.** |

⇒ **No fault at any layer.** vectrex is retesting with a Mac-formatted drive.

### ⛔ AND A THIRD DEFECT IN MY CLAIM TEST, VISIBLE ONLY ON A STORAGE CARD

2.8 calls `pci1095,3512` **UNCLAIMED** - *"nothing has taken it over"* - on the very node carrying
`48-bit LBA` and `Channel-0-PATA_Master` that the SeriTek driver just wrote.

⇒ ⚠⚠ **The test looks for NDRV-style binding via `driver,AAPL,MacOS,PowerPC` and misses SIM-style
claiming entirely.** our LaCie eSATA SiI3512 project established that FirmTek cards work through a **SCSI
Manager 4.3 SIM**, which is not an NDRV bound to the node. ⇒ **It claims by doing, not by binding**,
and my test cannot see that.

⇒ ⏭ **2.9 should treat driver-written marker properties as evidence of a claim**, not just the
binding property. The two SeriTek runs are the oracle for that fix, since the same card reads
"claimed" one way and "unclaimed" the other with only the extension changing.

⚠ Three defects now, all found by running against known answers rather than by reading the code.

### ⇒ AND THE NO-CARD CONTROL IS CLEAN

```
  Gestalt 'pccd' response 0x0000000e
  THE CARD SERVICES GATE: YES
  Mac OS 9 published NOTHING under the bridge.
```

⇒ Card Services up on an empty slot, nothing invented. Exactly right.

## 3uu. ★★★★★★★ SOLVED, COMPLETELY. TWO CARD CLASSES DOING REAL WORK AT FULL SPEED.

2026-09-15. vectrex, cb2, probe 2.9, with a **Mac-formatted** drive this time. Logs validated fresh
and banked as `logs/field/vectrex-2.9-cb2-*`. Forum post `topic=3912.msg60718`.

### ⇒ 1. THE SeriTek MOUNTS, AND IT BENCHMARKS AT NEAR WIRE SPEED

| | |
|---|---|
| **Sustained read** | **98.34 MB/s** |
| **Sustained write** | **95.84 MB/s** |
| Peak read / write | 98.83 / 97.15 MB/s |
| Drive | OWC Mercury Elite Pro, eSATA, 240 GB, 468,762,127 sectors |
| Partition map | `Apple_partition_map`, `Apple_Driver43`, `Apple_Driver_ATA`, `Apple_FWDriver`, **2 x `Apple_HFS`** |

⇒ ★★★★★★ **Both HFS volumes mounted on the desktop**, Drive Setup's self-test, media read-test and
media write-test all **Passed**, and a 530 MB file copy ran to completion.

⇒ ⭐ **3ss called this exactly right.** The previous drive was MS-DOS formatted; there was never a
fault anywhere in the stack. vectrex: *"The Mercury Elite Pro enclosure with single SSD worked
perfectly."*

### ⇒ 2. AND AN RME HAMMERFALL DSP AUDIO INTERFACE WORKS

`pccard-pci10ee,3fc5`, vendor `0x10ee` (Xilinx), class `0x00040100` = **audio**, 8 functions.

⇒ vectrex: *"I am able to load and adjust DSP settings for the interface and playback RME test tones
in Peak via ASIO drivers."* The screenshots show the full 18-channel mixer with **live meters**, and
the settings panel reporting `Hardware State: I/O Box locked`, `System Clock: Master, 44.1 kHz`.

⇒ ★★★★★★★ **That is professional multichannel audio hardware running on a machine whose CardBus
slot was completely dead three weeks ago.**

### ⇒ 3. 2.9's SIM DETECTION FIRES CORRECTLY ON REAL HARDWARE

The SeriTek function node now reports **15 marks**, every one of them a driver's own finding:

```
  rgy,cardpointer  48-bit LBA
  Channel-0-PATA_Master  Channel-0-PATA_Slave  Channel-0-SATA1_Master  Channel-0-SATA2_Master
  Channel-0-SATA1_Slave  Channel-0-SATA2_Slave  Channel-1-PATA_Master  Channel-1-PATA_Slave
  Channel-1-SATA1_Master Channel-1-SATA2_Master Channel-1-SATA1_Slave  Channel-1-SATA2_Slave
  AAPL,boot-cookie
```

⇒ ⭐ **`AAPL,boot-cookie` is present**, which is how a device advertises itself as bootable. Untested,
but it means booting OS 9 from a CardBus drive is not obviously out of reach.

### ⛔⛔ 4. AND A FOURTH DEFECT IN THE CLAIM TEST, EXPOSED BY THE RME

The RME function node:

```
  driver,AAPL,MacOS,PowerPC : no       driver-descriptor : no
  driver-ptr                : no       driver-ref        : YES
  marks                     : 0
  => UNCLAIMED
```

⇒ ⛔ **It says UNCLAIMED about a card that is playing audio.**

⚠⚠ **The cause is a plain logic omission: `ref` is computed, printed, and then never used in the
verdict.** `claimed = drv || marks` should be `claimed = drv || marks || ref`.

⇒ ⭐ So there are **three** claiming patterns, all now measured on hardware:

| pattern | evidence | seen on |
|---|---|---|
| NDRV bound | driver + descriptor + ptr, **ref absent** | TiBook USB, both card nodes |
| SIM marks | vendor properties written, no driver, no ref | SeriTek function node |
| **driver-ref only** | **ref alone, nothing else** | **RME function node** |

⚠ Four defects in this probe now, and **every one was found by running against a known answer.** Each
new card class has exposed another way for a driver to claim a node. ⇒ 3.0 should treat `ref` as
claim evidence.

### ⇒ 5. TWO CAVEATS FROM HIM, BOTH WORTH RECORDING

1. ⚠ **The drive must stay on the same SeriTek port.** Moving it makes Silverlining warn about
   corruption, though it still mounts. *"if i initialize the drive on the same port and always make
   the connections to that port, everything is gravy."*
2. ⚠ **A RAID configuration caused lockups.** Single SSD is what works.

⇒ ★ And an unexpected bonus: he reports **FireWire on the PowerBook now works** after installing
Silverlining, which had not been working under OS 9 before. Unrelated to our ROM, worth knowing.

### ⇒ STILL UNTESTED

**Sleep and wake with a card inserted**, and **booting from a CardBus drive**. He mentions neither.
⇒ Those are the last two things standing between cb2 and calling it final.

## 4. What is verified, and what is still a guess

**Verified from primary artefacts on this disk:** the parcel tables of three ROMs; the driver's
whitelist, its call site, its purity and its byte offsets; that `ac1e` is bound by nothing; that the
driver binary is unchanged across ROM generations; that OS 9 ships no file-based `ti1210` but does
ship a file-based `ti1130`.

**Verified from external sources:** 17" AlBook = PCI1510A and 15" Titanium = PCI1410A (Apple
developer notes); PowerBook5,1 is not natively OS 9 bootable (EveryMac); OS 9 boots on it with the
modified iMic ROM and the CardBus slot is dead (macos9lives topic 3912); the Linux override
relationship between the two parts.

⚠ **This list was written before vectrex ran anything. Three of the four are now closed.** Updated
2026-09-14:

1. ✅ **CLOSED, MEASURED.** Does OF on the AlBook publish `device_type = "cardbus"` and a
   `compatible` containing `pci104c,ac56`? **Yes, both.** vectrex's 2.5 log:
   `device_type = cardbus`, `compatible = pci104c,ac56 | cardbus-bridge`. Gate 1's generic parcel
   matches it.
2. ✅ **CLOSED, MEASURED.** Does Intrepid use the UniNorth `+0x800000 / +0xC00000` convention?
   **Yes.** Both candidate bases reproduced `0xac56104c` and the probe's oracle passed.
3. ✅✅ **CLOSED 2026-09-15, MEASURED, AND THE ANSWER IS YES.** Does the ti1210 driver drive PCI1510A
   silicon? It does. MFUNC routing at `0x8C` was the specific worry, and **the driver programmed it**
   (`0x1000` to `0x1072`), along with setting the fingerprint at `0x80`, publishing `bus-range` and
   `SocketNumber`, and allocating subordinate buses. See 3nn.
4. ⛔ **MOOT.** Can `PCCard.pef` be registered from a file? Only mattered for A2-EXT, and Route A was
   chosen over it.

⇒ ★ **The three gates are all closed on the software side.** What is left is whether the hardware
cooperates once the stack is allowed to start.

## 4a. ✅ PRE-RELEASE FALSIFICATION ON `albook-cb2`, RUN 2026-09-14

The gate-3 stub was proven on the **TiBook** ROM (9.3f1). `albook-cb2` is built on darthnVader's
**AlBook** ROM (10.2f1), a different build, so "the offsets are the same" was an assumption, not a
measurement. Two ways that could silently corrupt the boot path, both checked against the unpatched
`albook-cb1` base:

| what could be wrong | check | result |
|---|---|---|
| The stub restores `21cc 0dd8`, but the AlBook had a *different* instruction at `0x1D90` | dump base at `0x1D90` | ✅ `21cc 0dd8` — identical to the TiBook |
| The stub's 14 bytes at `0x1DA2` land on *live code*, not padding | dump base at `0x1DA2` | ✅ 14 zero bytes, then `4e56` at `0x1DB0` |

Both bases are byte-identical across that whole window. The stub is exactly 14 bytes
(`00ac 0002 0000 0028` + `21cc 0dd8` + `4e75`), so it fits the padding exactly and preserves the next
function's `link`.

⇒ ⭐ **Nothing further can be falsified locally.** Every check that does not require `ac56` silicon
now passes.

## 5. First step, and it costs nothing

**Extend `CardBusCompat` to dump the bridge node's `name`, `compatible`, `device_type`, `bus-range`,
`AAPL,address` and whether a `driver,AAPL,MacOS,PowerPC` property exists, then run it on a 17"
AlBook.** The probe already walks the Name Registry, already finds the bridge by class code
`0x00060700`, and is already read-only and safe to hand to a stranger. Those six properties answer
unknowns 1 and 2 outright and confirm gate 1 on the real machine rather than by inference from a
ROM dump.

The node will be there even with no driver bound to it, because the Name Registry is built from the
Open Firmware device tree before any driver matching happens. That is what makes this measurable
from user space on a machine where the feature is completely dead.
