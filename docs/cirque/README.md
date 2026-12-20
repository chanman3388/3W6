# Cirque trackpad conversion

Notes and measurements for fitting a Cirque GlidePoint circle trackpad to the
3w6 rev2, replacing the Pimoroni trackball option.

All figures below were measured from the KiCad sources in this repo, not
estimated. Coordinates are in the `pcb/3w6/3W6.kicad_pcb` panel frame.

## Current design (start here)

Everything after this section is the history of how we got here; where it
disagrees with this section, this section wins.

**Part:** Cirque TM040040-2024-302 (40 mm, SPI, flat overlay). It keeps its
Molex 78127 connector and is cabled with a 30 mm FFC to a ZIF on the RP2040
board (`docs/rp2040/README.md`, *Cirque cable*). The older hand-wired build
with the connector desoldered is still available with
`CIRQUE_KEEP_CONNECTOR=0`. Dimensions from the rev 1.2 datasheet p7
(flats 39.40 across, notches at 35/60/225 deg CW from top, 5.15 thick). Choc
V1 figures from Kailh CPG135001D01 p1 (flange to PCB 2.20, teeth 1.30, stem
top 7.90 above the PCB).

**Layouts** live in `tools/layouts.py`, selected by `CIRQUE_LAYOUT`:

| layout | pad centre | thumbs | lug angles | status |
|---|---|---|---|---|
| `below` (default) | (240.46, 104.00), under col 3, spans ~cols 2-4 | SW33, SW25; SW17 removed | 60/180/300 | current |
| `inboard` | (171.50, 64.00), left of the index column, Dilemma-style | all three | 16/136/256 | kept for reference |

`below` is 2 mm lower than the highest centre (102.0) at which the ring
clears the bottom-row keycaps by 1 mm; lugs clear every keycap by >= 4.1 mm.

**Mechanics** (two printed parts, no midplate):
- *Plate* (`tools/make_plate_stl.py`): one 2.2 mm part sitting on the PCB.
  Switch cutouts 13.90 above z=1.30, relieved to 15.40 below for the Choc
  teeth. Undersides relieved over top-side components. Stock right-half outline
  with breakaway-tab stubs cut flush; it meets the tower only on the side
  facing the keys (a confined closing), with 0.6 mm clearance and a 3 mm web.
- *Tower* (`tools/make_carrier.py`): a ring at keycap height (9.50 mm, i.e.
  stem top 7.90 + ~1.6 mm cap), 2.0 mm wall. The module drops in from above
  onto a 1.2 mm ledge and is located by three pegs in its notches. Three lugs
  with M3 heat-set inserts opening downward; screws come up through the PCB.
  The module's rim rests on the ledge, so the seat is its 0.99 mm PCB +
  adhesive and the parts hang down into the hollow. This was previously the
  module's full thickness, which left the pad 0.61 mm low (4.16 mm with the
  connector kept). The jumper-wire slot is only cut when the connector is
  desoldered.
- Output: `docs/cirque/mockup/<layout>/` (plate, tower, module mock, 1.5u cap).

**Conventions that have bitten before:**
- KiCad files have +y DOWN. Footprint local->global rotation is **-rot**
  (checked against kicad-cli's SVG export). STLs are written with y flipped,
  otherwise every part comes out mirrored.
- Read dimensions from the datasheets in the user's `/mnt/d/Downloads`, don't
  estimate them.

**Still estimated -- measure before trusting:**
The ~1.6 mm keycap height behind the 9.50 tower (MoErgo POM caps). Also the
module connector's position, scaled from the p7 drawing to +/-1 mm, and the
FFC insertion depths (see `docs/rp2040/README.md`).

**Open work:**
1. ~~One shared outline for plate and PCB~~ Done for the RP2040 boards:
   `tools/make_rp2040_pcbs.py` builds the right PCB from the plate outline,
   the tower footprint and the J1 corner, with M3 holes at the lug centres.
   `make_right_pcb.py` (the ATmega-era board) still has its own older
   outline.
2. ~~U2/C3/R5 under the tower wall~~ Resolved by the RP2040 layout: the
   RP2040 sits inside the ring, the PCA9555 is on the left, and the host USB
   is on the right. See `docs/rp2040/README.md`. **New:** a tenting-puck hole
   at (234.03, 84.56) lands in the tower wall. It needs a decision.
3. `MODULE_TOL` is still the old 0.25 in `make_right_plate.py`,
   `make_right_pcb.py`, `cirque_fit.py` (datasheet: 0.13).

## Summary

Two viable paths:

| | 23 mm (TM023023) | 35 mm (TM035035) |
| --- | --- | --- |
| PCB respin | not needed | required |
| Plate + midlayer | must be remade | must be remade |
| Cirque 5 V mod (R7/R8) | required on ATmega | not needed if moving to RP2040 |
| Plate opening | Ø20.0 mm, +0.31 mm slack | needs the thumb lobe grown ~8 mm |
| Keys lost | none (36 kept) | at least one thumb key |
| Midplate | FR4 or printed — **not** aluminium | same |

The 23 mm fits the stock outline with all 36 keys, but only once the opening is
held to 20 mm; at 21 mm the margin collapses to +0.07 mm and at 22 mm it does
not fit at all. See the fit table below.

Recommendation: build the 23 mm version first to prove the ergonomics, then
decide whether a 35 mm respin is worth it.

Note there is **no 32 mm Cirque**. The circle trackpad line is 16, 23, 35 and
40 mm. The "32 mm" figure in circulation is usually the TM035035's *sensing
area*, which is 31 mm inside a 35 mm module.

## What rev2 already gives you

The `Trackball_Choc_Combi` footprint at SW17
(`pcb/part_library/weteor.pretty/trackball_choc_combi.kicad_mod`) breaks out
five plated through-holes, 2.54 mm pitch, 1 mm drill, at y = +13 mm from the
footprint centre:

```
VCC   SDA   SCL   INT   GND
```

That is exactly the Cirque Pinnacle I2C pinout (VDD / SDA / SCL / DR / GND), so
no connector work is needed to get signals onto a Cirque.

### INT is not connected

`pcb/3w6/3W6.sch` has `NoConn ~ 5950 5950` on the trackball INT pin. There is no
hardware data-ready line.

This is fine — QMK's `cirque_pinnacle_i2c` driver polls the status register when
`POINTING_DEVICE_MOTION_PIN` is undefined. Just do not define it.

### Right half only

The I2C bus is split into two nets that are joined only through the inter-half
USB-C cable:

| net | components |
| --- | --- |
| `I2C_SDA_L` / `I2C_SCL_L` | U1 (ATmega32U4), R3/R4 pull-ups, J2 |
| `I2C_SDA_R` / `I2C_SCL_R` | U2 (PCA9555), **SW17 (trackball pads)**, J3 |

The trackball pads sit on the expander-half bus, so the pad works on the
**right half only**. To mount it on the left instead, bodge two wires bridging
`I2C_SDA_R`↔`I2C_SDA_L` and `I2C_SCL_R`↔`I2C_SCL_L` on that board.

### Addressing

Cirque defaults to 0x2A, the PCA9555 sits at 0x20 (`matrix.c`:
`#define I2C_ADDR (0b0100000 << 1)`). No conflict.

## The 5 V problem

There is **no regulator anywhere on this board**. Checked against
`prod/Rev2/3W6_Pcb_BOM_AU_20221018.csv`: ATmega32U4-AU, PCA9555PW, a 16 MHz
crystal, a 500 mA fuse, and passives. VBUS feeds everything directly.

- R3/R4 (4.7 k) pull SDA/SCL to **+5 V**
- the `VCC` trackball pad **is** the 5 V rail

The Cirque Pinnacle is a 2.5–3.6 V part and **its GPIO is not 5 V tolerant**.
The Pimoroni tolerates 5 V (hence the "5VOK" silk referenced in
`prod/build_instruction_rev2_pimoroni.md`); the Cirque does not.

Two fixes:

1. **Remove R7 and R8 on the Cirque module.** This is the documented mod that
   lets it run from 5 V VDD with 5 V-tolerant I/O. Simplest path on the
   existing board, but it is fiddly rework on a part you cannot easily replace.
2. Add a 3.3 V LDO plus a bidirectional I2C level shifter. In spec, but at that
   point you are adding a daughterboard anyway.

Moving to RP2040 (3.3 V native) removes this problem entirely.

## Fit analysis

The trackball cutout through the PCB is **~18 × 16.5 mm** (Edge.Cuts in the
footprint spans x −9…+9, y −7…+9.5).

Useful consequence: a 23 mm module is *larger* than this hole, so the Cirque
body rests on the PCB around the opening while the hole provides clearance for
its FPC connector and underside components.

Measured from SW17 at (225.759, 94.071):

- nearest board edge: **10.33 mm** — the lower thumb-lobe edge, segment
  (196.6, 107.4) → (236.5, 103.4)
- next edge: 14.11 mm, segment (236.5, 103.4) → (245.7, 90.3)
- nearest neighbouring switch centres: **20.70 mm** and ~21.9 mm

The TM023023 datasheet (document version 1.1) gives the numbers that matter:

| | |
| --- | --- |
| Module diameter | **23.20 mm ±0.25** |
| Sensing area diameter | **21.60 mm** |
| Thickness, PCB | 0.74 mm ±0.070 |
| Thickness, PCB + adhesive | 0.89 mm ±0.120 |
| Thickness, PCB + adhesive + components | **5.04 mm ±0.320** |
| Connector | 12-pin 0.5 mm FFC/FPC, Molex 78127-1128, vertical non-ZIF |
| I2C vs SPI | leave R1 unpopulated for I2C; 470k for SPI |

Note the module is 23.2 mm, not 23.0 mm, and tolerance is ±0.25 — so worst case
it is 23.45 mm. The keycap envelope is 18 × 17 mm, from the `Dwgs.User` outline
in `Plate_Hole.kicad_mod`, so the half-widths are 9.0 and 8.5 mm.

Fit results against the real plate outline (see `tools/cirque_fit.py`, which
flattens the Edge.Cuts beziers and solves for the best centre):

| opening | web | keys | worst-case slack |
| --- | --- | --- | --- |
| 22.0 mm | 1.0 | all 36 kept | −0.18 mm — does not fit |
| 21.0 mm | 1.0 | all 36 kept | +0.07 mm — not buildable |
| **20.0 mm** | **1.0** | **all 36 kept** | **+0.31 mm** |
| 20.0 mm | 1.0 | drop adjacent thumb | +0.63 mm |
| 19.5 mm | 1.0 | all 36 kept | +0.42 mm |

A 20 mm opening loses nothing. The datasheet's *reachable* range is
128 ≤ X ≤ 1920 of 2048 and 64 ≤ Y ≤ 1472 of 1536, so the genuinely usable area
is only **18.9 × 19.8 mm** inside the 21.6 mm sensing circle. Anything above
about 20 mm is exposing dead border. (QMK's `CIRQUE_PINNACLE_{X,Y}_{LOWER,UPPER}`
defaults of 127/1919/63/1471 match this exactly.)

Dropping the adjacent thumb key buys only another 0.3 mm, because the binding
constraint becomes the board edge rather than the keycap. Not worth a key.

## Larger pads — the outline was doing all the limiting

The Ø20 mm figure above assumes the board outline is frozen. It should not be:
the halves do not need to be symmetric, and nothing sits below or outboard of
SW17 — the nearest PCB features (C3, R5 at y≈79.8, U2 at (243.96, 82.12)) are
all *above* it. That direction is free to grow.

Re-solving with the outline allowed to move, against keycap envelopes and
component keep-outs only:

| keys dropped | centre may shift | max pad | outline growth |
| --- | --- | --- | --- |
| none | 0 mm | 19.6 mm | 0.4 mm |
| none | 3 mm | 25.5 mm | 4.6 mm |
| none | 6 mm | 29.3 mm | 7.3 mm |
| none | 12 mm | **36.2 mm** | 6.4 mm |
| + Enter thumb | 0 mm | 25.0 mm | 3.1 mm |
| + Enter thumb | 3 mm | 31.0 mm | 7.3 mm |
| + Enter thumb | 6 mm | **36.6 mm** | 6.6 mm |

So a 35 mm pad is reachable with only ~6-7 mm of outline growth in the thumb
lobe. Since Cirque only makes 16 / 23 / 35 / 40 mm, the real choice is:

| | pad | centre | shift | keycap clearance | cost |
| --- | --- | --- | --- | --- | --- |
| A | 20 mm | (227.71, 92.97) | 2.2 mm | +1.92 mm | none — outline untouched |
| D | 35 mm | (231.56, 104.47) | 11.9 mm | +1.10 mm | pad sits below the thumb arc |
| E | 35 mm | (224.36, 99.87) | 6.0 mm | +1.32 mm | loses the Enter thumb key |

`docs/cirque/pad_size_options.svg` overlays all of these on the real outline.

Dropping the *inner* thumb key changes nothing — it is too far away to be a
constraint.

## 40 mm plate (implemented)

Chosen: **TM040040, Ø40.0 mm, centred at (233.96, 108.67)**, all 35 remaining
keys kept.

`pcb/3w6/3W6_Plate_Right_Cirque.kicad_pcb` is a **standalone right-hand plate**,
generated by `tools/make_right_plate.py`. The stock plate file is a panel -- both
halves held in a frame by breakaway tabs, all one connected piece -- and a 40 mm
pad needs the thumb lobe to grow past where the frame sits, so the right half is
lifted out and emitted on its own. Re-panelise at fab time.

| | |
| --- | --- |
| Module | 40.0 mm ±0.25, 5.61 mm thick with components |
| Window | 36.0 mm, giving a 2.0 mm retaining lip per side |
| Outline radius | 22.0 mm (module worst case 20.25 + 1.75 mm web) |
| Blend | 7 mm morphological closing, confined to the pad neighbourhood |
| **DRC** | **0 violations** (`kicad-cli pcb drc`) |

Render: `docs/cirque/plate_right_40mm.png`.

Two things the geometry needed that were not obvious:

- The blend has to be **local**. A global closing also fills the breakaway-tab
  notches along the top and right edges and scallops them.
- The union leaves **zero-width slivers** where the blend fill shares a boundary
  with the original outline -- the ring walks the same line out and back.
  Shapely calls that valid; KiCad calls it `invalid_outline (self-intersecting)`.
  A 0.02 mm opening plus simplify removes them.

The old Ø20 mm opening in the panel file is superseded but left in place, since
the panel is still the source for the unmodified left plate.

## PCB (implemented)

`pcb/3w6/3W6_Right_Cirque.kicad_pcb`, generated by `tools/make_right_pcb.py`.
Same treatment as the plate: right half lifted out of the panel, 40 mm lobe
unioned on, 36 mm window cut, left-half footprints / tracks / vias dropped.

Pad centre is **(234.00, 108.90)** on both the plate and the PCB -- nudged
0.25 mm from the original solve to clear a `/Col_R2` trace (see below).

### Net 29 was obsolete, not a reroute

Net 29 is `Net-(D17-Pad2)`, and its only two pads are **SW17 and D17** -- it is
the node between SW17's switch contact and its matrix diode. SW17 is becoming
the trackpad, so the whole net goes rather than being routed around the window.
**D17 can be depopulated.** DRC reports its two pads as unconnected, which is
correct and expected.

### Clearance

Four tracks initially sat within 0.5 mm of the window edge: three were net 29
(gone with the net) and one was `/Col_R2` at 0.331 mm. Nudging the pad centre
0.25 mm away cleared it. Now **0 tracks within 0.5 mm of the window edge**.

### DRC

| | violations | unconnected |
| --- | --- | --- |
| Original panel (both halves) | 340 | 9 |
| This right half | 97 | 6 |
| Plate | **0** | **0** |

The original board is already dirty under KiCad 10's default rules -- those are
2026 checks applied to a 2021 design (solder-mask-bridge on 0402 hand-solder
pads, courtyard overlaps). Nothing in the remaining 97 is at the new lobe except
one zone-vs-edge item; `invalid_outline` is gone.

Unconnected: 2 × D17 (the obsolete net, expected) and 6 × J3 shield pads, which
the original has too.

### Plate and PCB outlines agree

Verified by overlay: symmetric difference **85.33 mm²**, hausdorff 6.393 mm.
That sounds large but the **unmodified** halves already differ by 91.76 mm² /
6.388 mm -- the bulk of it is the J3 USB-C connector cutout the plate
deliberately omits. The lobe itself is identical on both.

### Open: the FPC has to reach 28 mm

The I2C pads are still where the Pimoroni needed them, up by U2:

```
VCC (230.15, 80.82)  28.3 mm from the pocket centre
SDA (227.62, 80.96)  28.7
SCL (225.08, 81.09)  29.2
INT (222.54, 81.22)  30.0
GND (220.01, 81.35)  30.9
```

Workable with flying leads, but on a respin the connector should move next to
the pocket.

## Superseded: the window cuts one net


The same lobe is still to be applied to `3W6.kicad_pcb`. Growing the outline is
purely additive and disturbs nothing, but the 36 mm window **does** cut copper:

```
7 segments on net 29 (Net-(D17-Pad2)), all on B.Cu
```

One matrix net, one layer. It needs rerouting around the lobe; nothing else in
the area is affected, and the only footprint within window+8 mm is SW17 itself,
which is being removed anyway.

## Superseded: Ø20 mm opening in the panel file



Applied to `pcb/3w6/3W6_Plate.kicad_pcb` by `tools/cirque_fit.py --apply`:

- removed the `Weteor:Plate_Hole` module at (225.8, 94.15, rot 357)
- added `(gr_circle (center 227.709 92.971) (end 237.709 92.971) (layer Edge.Cuts) (width 0.05))`

That is a **Ø20.0 mm opening centred at (227.709, 92.971)**, 2.24 mm from SW17.
Clearances: 11.31 mm to the board edge (need 11.00) and 12.17 mm to the nearest
keycap envelope (need 11.85 at worst-case module tolerance).

`docs/cirque/plate_opening.svg` is a 1 mm = 1 unit preview — open it in a
browser to sanity-check it against KiCad.

Note the plate's own hole sits at (225.8, 94.15) while the PCB's SW17 is at
(225.759, 94.071). The 0.089 mm difference is rounding in the plate file and is
not significant, but the tool locates the module by proximity rather than by
literal coordinate match because of it.

## Stack-up — verify this with calipers before cutting anything

This is the biggest open risk. The module is **5.04 mm** thick with components,
but the available depth above the main PCB is only:

```
plate      1.2 mm
midplate   1.6-2.0 mm
           --------
           2.8-3.2 mm
```

The main PCB's existing 18 × 16.5 mm trackball hole gives another 1.6 mm of
relief for the components and the FFC connector, which brings the total to
4.4-4.8 mm — still short of 5.04 mm, implying the module would sit slightly
proud underneath.

The 5.04 mm figure is hard to reconcile with a 0.74 mm PCB and a ~1.2 mm
connector, so it may include something not relevant here. **Measure the actual
module before committing to a midplate thickness.**

Intended assembly: the plate's 20 mm opening is the bezel window and retains the
module from above (a 1.6 mm lip per side against the 23.2 mm body); the midplate
pocket locates it; the main PCB supports it from below. The datasheet is explicit
that the trackpad must be **supported from the underside** to stop it flexing
during taps.

## Do not use the aluminium midplate

The datasheet says plainly: **"Avoid using conductive materials in the bezel."**

Rev2's middle plate is specified as an *aluminium* PCB. An aluminium ring
immediately around and under a capacitive sensor is exactly what that warning is
about — expect degraded or dead sensing.

For the Cirque build use the FR4 midplate or the 3D-printed midlayer from
`prod/Rev2/3d Print/`, not the aluminium one.

## Midplate — coordinate frame not yet resolved

`3W6_middle_single_R.kicad_pcb` uses a **different coordinate frame** from the
plate and PCB: its Edge.Cuts bbox is x 17.9…135.9, y 17.0…107.5, versus the
plate's right half at x 160…285. It also contains no footprints to match
against, so there is no reliable anchor to derive the transform automatically.

The midplate pocket has not been cut for this reason. It needs:

- **Ø23.70 mm** (23.2 + 0.25 tolerance + 0.25 clearance)
- concentric with the plate opening

Easiest route is to open both files in KiCad, pick a shared outline feature,
read off the offset, and apply it — rather than have the transform guessed here.

## Which key you lose

SW17 is **LAYOUT index 35, matrix position [7, 2]** — the outermost of the three
right-hand thumb keys (layout x = 8.8). In the stock default keymap that is
`LALT_T(KC_DEL)`.

Good news ergonomically: it is not one of the two primary thumb keys, so the
main thumb layer-taps survive untouched.

The footprint is a *combi* — choc switch **or** trackball, not both — so [7, 2]
becomes unused. Cirque tap-to-click covers the lost click function.

## Firmware

The 3w6 is **not a conventional QMK split**. `keyboards/3w6/rev2/rules.mk` is:

```make
CUSTOM_MATRIX = lite
SRC += matrix.c
I2C_DRIVER_REQUIRED = yes
```

One ATmega32U4 plus a PCA9555 I/O expander on the other half — the right-side
matrix pins in `config.h` are `P10, P11, P12, P05 / P06, P13, P14, P01, P00`,
which are expander ports, not MCU pins.

So **do not** use `SPLIT_POINTING_ENABLE` or `POINTING_DEVICE_RIGHT`. The Cirque
is just another device on the single TWI bus.

`matrix.c` guards `i2c_init()` behind an `i2c_initialized` flag and uses the
standard `i2c_master` driver, so the Cirque driver coexists without changes.

See `firmware/qmk/keymaps/cirque/` in this repo for a working overlay.

Watch flash: the ATmega32U4 has 32 KB and the stock board already carries a
custom matrix. Pointing device plus mouse keys will be tight.

## Inter-half link capacity

Relevant if you respin and want SPI to the trackpad. J2/J3 pin usage:

```
A4/A9/B4/B9    VBUS          A1/A12/B1/B12  GND
A6/B6          SCL           A7/B7          SDA
A5/B5 (CC), A8/B8 (SBU), S1 (shield)   unused
```

The spare pads look usable but CC and SBU are unreliable through generic USB-C
cables — many do not wire SBU at all. Treat the link as **two signal
conductors**, which is why the original design uses I2C.

**Consequence: if you want the Cirque on SPI, it must be on the same half as the
MCU.** SPI is the better interface for a trackpad — higher sample rate, no
contention with the matrix expander — so an RP2040 respin should move the
pointing device to the controller half.

## Toolchain state

The repo is in mixed KiCad format and should be migrated before any respin:

| file | format |
| --- | --- |
| `pcb/3w6/3W6.kicad_pcb` | `version 20211014` (KiCad 6) |
| `pcb/3w6/3W6.sch` | `EESchema Schematic File Version 4` (KiCad 5, with `-cache.lib`) |
| `pcb/3w6/3W6_Plate.kicad_pcb` | `version 20171130` (KiCad 5.1.10) |
| `pcb/3w6/3W6_middle_single_{L,R}.kicad_pcb` | `version 20171130` (KiCad 5.1.10) |

Board outline originates in `dev/Board Shape/Outline.FCStd` (FreeCAD) and is
exported via DXF — outline edits start there, not in pcbnew.

Plate geometry: 36 `Weteor:Plate_Hole` modules plus the trackball opening drawn
directly as Edge.Cuts `gr_line` segments.

## RP2040 notes

Worth doing if you are respinning anyway:

- 3.3 V native, so the whole voltage problem disappears — no R7/R8 mod, no
  level shifter
- retires the 32 KB flash ceiling
- enables SPI for the trackpad (but see the link-capacity note above — put the
  pad on the MCU half)

Cost: adds a 3.3 V LDO, QSPI flash, a 12 MHz crystal and a boot button, versus
the ATmega32U4 which needed a crystal and little else. Still cheap, still
well-trodden, but a bigger BOM jump than it looks from the firmware side.
