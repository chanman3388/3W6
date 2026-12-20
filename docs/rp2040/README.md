# RP2040 conversion

Moving the controller to the right half (under the trackpad) and the I/O
expander to the left. Target: Dilemma-style 40 mm Cirque on the right half,
inboard of the alpha columns.

## Why this way round

The inter-half link is the constraint. J2/J3 are 12-pin mid-mount USB-C, and
of their conductors only VBUS, GND and **two signals** (A6/B6, A7/B7) are
wired. CC and SBU are free pads but do not survive generic USB-C cables, so
treat the link as two signals — which is why the stock design uses I2C.

That means the trackpad must live on the **same half as the MCU** if you want
SPI, which is the better interface for a Cirque: higher sample rate and no
contention with the matrix expander. So the MCU moves to the trackpad's half.

Side effect worth knowing: **the host USB cable moves to the right half.**

| | stock | after |
| --- | --- | --- |
| Left | ATmega32U4, host USB (J1), J2 | PCA9555, J2 |
| Right | PCA9555, J3, trackball pads | **RP2040, host USB, Cirque (SPI), J3** |

## Architecture

Keep the single-controller design. The RP2040 has 30 GPIO, but the other
half's 9 matrix pins are on the other side of a two-signal cable, so the
expander stays. This is the stock topology with the roles swapped, not a
new one.

```
  RIGHT half                                  LEFT half
  ┌────────────────────────┐                  ┌──────────────┐
  │ RP2040                 │   USB-C cable    │ PCA9555      │
  │  ├─ matrix 4x5 direct  │  VBUS/GND/SDA/SCL│  └─ matrix 4x5│
  │  ├─ Cirque via SPI0    │<================>│              │
  │  └─ I2C1 to expander   │                  └──────────────┘
  │ host USB-C             │
  └────────────────────────┘
```

## Layout (start here)

**One KiCad project for both halves:** `pcb/rp2040/3W6_RP2040.kicad_pro`.

| file | what |
| --- | --- |
| `3W6_RP2040.kicad_sch` | root sheet: two sheet boxes, *Left* and *Right* |
| `Left.kicad_sch`, `Right.kicad_sch` | one sheet per half |
| `3W6_RP2040.kicad_pcb` | both halves on one board at their stock panel positions, each with its own outline, like the stock 3W6 panel |

Each half's nets are kept apart (`/Left/GND`, `/Right/GND`, ...). The halves
only meet through the link cable (J2 to J3), and shared names would make
KiCad try to connect one half to the other.

Rebuild everything (in `nix-shell`):

    python3 tools/make_rp2040_pcbs.py     # placement + nets -> the PCB
    python3 tools/make_rp2040_sch.py      # schematic from the PCB, then links them
    python3 tools/route_rp2040.py         # optional: Freerouting first pass
    python3 tools/show_wiring.py R|L [--ring]   # picture of the wiring still to do

**The schematic is generated from the PCB.** Every part is a standard KiCad
library symbol whose pin numbers are its footprint's pad numbers, and every
pin carries a label with its net. It's a netlist drawn as a schematic, not
a hand-drawn diagram, but it is the real thing: each footprint is linked to
its symbol, so *Update PCB from Schematic* in KiCad matches them exactly.
The script checks itself: it exports the schematic netlist with kicad-cli
and compares it pad for pad with the PCB (currently 328 pads, 0
mismatches), then runs ERC (no errors).

Nets that reached only one pin connect nothing, so they are cleared to plain
no-connects:
- the link connectors' unused CC/SBU pads and the USB shields
- the stock board's spare diodes D40, D43, D44, D50, D52, whose pads go
  nowhere. Consider marking these DNP or deleting them.

The tenting-puck footprints have no symbol and are marked board-only.

Parts are **placed and netted, not routed**. Old tracks are kept where they
still make sense; tracks that would short against a new part, ran to a dead
net, or sat inside the ring are removed. `docs/rp2040/wiring_R.png`,
`wiring_R_ring.png` and `wiring_L.png` show what's left to connect.

![right board](pcb_right.png)

**Outlines come from the plate**, so plate and PCB share one shape:
- right PCB = plate outline + tower footprint + the J1 corner
- left PCB = the left half-plate

The stock right half is **7.5 mm shorter** at its outer column than the
left (top edge y=38.34 vs 30.84), because it never carried J1. So moving the
host USB over means growing the right board and plate there. That corner,
including J1's 9.4 x 6.55 mm notch, is mirrored from the left about x=163.97,
the midpoint of the two outer edges. The switches mirror about 163.86;
the 0.11 mm difference is real.

### Right: everything under the pad

![ring](pcb_right_ring.png)

Below the module the tower is solid only from r=19.15 (the ledge) out to the
ring and lugs. Inside that is open PCB floor with ~7.9 mm of headroom, so the
whole MCU block sits there. The wall is a no-footprints rule area named
`tower wall` (tracks may pass under it). The M3 holes sit in the lugs.

| ref | part | where |
| --- | --- | --- |
| U3 | RP2040 QFN-56 | ring centre (-1.5, +3.5), rot -90 |
| U4 + C21 | W25Q128JVSIQ, 208-mil SOIC-8 | right of the chip, rot 180 |
| Y2, R12, C22/23 | ABM8-272-T3 12 MHz, 1k, 15p (the guide's recommended crystal and values) | left of the chip |
| U5, C24, C25 | AP2112K-3.3, 1u in, 10u out (0805) | outside the ring at F1, where the host 5 V comes in; +5V then only runs on to J3 |
| C28 | 10u 0805 bulk on 3V3 | beside VREG_IN, since the LDO is ~70 mm away |
| R10/R11 | 27R USB terminations | beside the USB pins (guide: "close to RP2040") |
| U7 | USBLC6-2P6 (SOT-666) USB ESD (D+, D-, VBUS) | directly under J1, 1.8 mm from its data pins. The SOT-23-6 -2SC6 doesn't fit there (SW2's housing) |
| C10-C20 | decoupling | 1u on VREG in/out, 100n per supply pin, **all on the top side**, each 1.2-3.5 mm from its pin (`place_decaps()`) |
| R14/R15 | 4k7 I2C pull-ups to 3V3 | outside the ring beside J3, mirroring where the stock board had R3/R4 beside J2 |
| R13 + JP1 | BOOT: 1k to QSPI_SS, solder jumper to GND | far left |
| J4 | Hirose FH12-12S-0.5SH(55) right-angle ZIF for the Cirque FFC | just above centre, mouth facing down at the module connector |
| TP1-TP3 | SWD test pads (SWCLK, SWDIO, GND), 1.0 mm SMD | beside the chip's SWD pins, ~4 mm away; for a debug probe on first bring-up, with the module lifted out |

**Single-sided assembly.** Every part on both boards is on the top side, so
an assembler needs one setup, not two. The decoupling caps are placed by
search (`place_decaps()` in `make_rp2040_pcbs.py`). Each goes to the free top-side spot nearest
its own pin, outside lanes kept open for the QSPI lines to the flash, the
USB pair, and the SPI lines to J4.

The strip x = +/-3.25 from J4 down to the bottom of the ring is the cable's
path. The cable lies at about 1 mm with some slack, so parts no taller than
an 0402 may sit under it. In front of the ZIF mouth, and where the cable
drops from the module, it stays completely clear.
| J1, F1, R1/R2 | host USB-C, fuse, CC 5k1 | outer top corner, mirrored from the left, raised 4.5 mm: the right half's ring and pinky columns are extended up level with the middle column (top edge y=26.345), so J1 sits in a notch in that straight top edge (`make_right_plate.TOP_Y`, `J1_RAISE`) |
| SW1 | reset | (261.5, 84.0) |
| TW1 | `Weteor:Cirque_Tower` footprint (`tools/make_tower_footprint.py`): the 3 M3 lug holes, the tower-wall footprint keep-out and the tower/ledge outlines on F.Fab, as one board-only part like the tenting puck | pad centre (240.46, 104.0) |

**Reset.** The left's SW1 spot mirrors to (236.9, 95.4), which is inside the
tower. The new spot came from a grid search over free board, ranked by
clearance to the keycap envelopes and the tower. (261.5, 84.0) sits between
the column 4 and 5 bottom keys, outboard of the pad: 1.46 mm to the nearest
keycap, 3.22 mm to the tower. The plate gets a 7 x 4 mm press-through hole
there (`make_plate_stl.py`, `access_holes()`).

**BOOTSEL** is a solder jumper under the module, not a button. You rarely
need it: a blank chip comes up as a bootloader by itself, and QMK's
double-tap reset covers normal flashing. It's only for recovering a bad flash,
and then lifting the pad out to short JP1 is acceptable.

**Cirque cable.** See *Cirque cable* below. The module keeps its
connector and a 30 mm FFC runs across the ring floor to J4. The tower's
jumper-wire slot is gone.

### Left: expander in the ATmega's place

![left board](pcb_left.png)

Removed: U1, Y1, C1/C2/C4-C9, R1-R4, R6-R9, J1, F1, SW1.

U2 (PCA9555PW) sits where U1 was, so the left matrix tracks that ran to U1
still arrive in the right area. It uses the same port wiring as the stock
right-half U2: cols IO0_0-4, rows IO1_0-3, A0-A2 low (0x20). Its own LDO U6
(C26/C27) sits beside it. INT is not wired, because there is no spare
conductor in the link.

## Cirque cable

The module keeps its own connector, a Molex 78127-1128 (12-way, 0.5 mm,
vertical, non-ZIF; datasheet Table 2). A short flat flex cable (FFC) runs
from it to a ZIF on the board. Placement comes from `ffc_zif()` in
`make_rp2040_pcbs.py`. Set `CIRQUE_FFC_LEN` to re-place the ZIF for another
cable length.

![ring](pcb_right_ring.png)

The orange band in the picture is the cable seen from above.

**Where the module connector is.** With the sensor face up and the module
as the datasheet draws it (notches at 35/60 degrees clockwise from 12 o'clock
and 135 degrees counter-clockwise), the connector is at **6 o'clock**, long
side along the bottom edge. That's from you reading the spec; the p9 photo
shows it there too. An earlier pass of mine put it at 9 o'clock from the p7
drawing, which disagrees with the photo. Distance from the centre is scaled
from the drawing: slot about 15.6 mm out, +/-1 mm. Set
`CIRQUE_CONN_CLOCK` to move it.

**Pin 1** (confirmed on the module): seen from the chip side with the
connector at 6 o'clock, pin 1 is on the left. So from the sensor side, as
it sits in the tower, pin 1 is the **right-hand (+x) end**.

**Path.** The tower top is at 9.50 mm. The module rim sits 0.99 mm below
that, and the connector's 4.10 mm mated height puts its mouth **4.41 mm above
the PCB**. The cable drops straight down, makes one 90 degree bend near the
board, and runs straight up the middle of the ring into J4, just above the
centre. Nothing sits under it on the top side.

    free length = L - insertion(top) - insertion(bottom)
                = drop + run - (2 - pi/2) x bend radius
    L = 30: 30 - 3 - 3 = 24 = 3.4 + run - 0.6  ->  run ~ 21, placed at 20.2

I placed it 1 mm short of taut so the spare bows upward into the ~3 mm of
free height under the module. If it came out long instead, it would have
to sag down onto the parts.

**Why 30 mm, and what lengths exist.** Twelve-way, 0.5 mm FFC is stocked in a
handful of fixed lengths:

| length | examples |
| --- | --- |
| 30 mm | Adam Tech CA-DK05-12-30.0-A-44-88 (same side); GCT 05-12-A-0030-… (same side), 05-12-D-0030-… (opposite) |
| 50 / 51 mm | Würth 687612050002 (same side), 687712050002 (reversed); Molex Premo-Flex 15166-0119 (51 mm); RS PRO |
| 76 mm | Molex 15166-0121 |
| 100 / 102 mm | Würth 687612100002; Molex 15166 (102 mm); HCTL HC-FFC05-12P-100-A/-B (LCSC) |
| 127, 152, 178, 203, 254 mm | Molex 15166 series; Würth 6876 (152, 200) |

**Only 30 mm fits flat.** At 50 mm the run would be about 41 mm. That's
longer than the ring floor allows (the drop point is 15.6 mm below centre,
and the far wall is 19 mm above it). Making 50 mm work would mean folding the cable
flat on itself, or cutting a slot in the tower wall to put J4 outside the
ring, where there is no board.

**Contacts: bottom-contact ZIF with a same-side cable.** On the module, the
connector's contacts are on the rim side of its slot (confirmed: from the
chip side, toward the bottom with the connector at 6 o'clock). So at the
module the cable's bare conductors face outward. Follow the cable down and
round the bend toward the centre, and that face ends up pointing **down** at
the board. That needs a bottom-contact ZIF (FH12, not FH12A) and a
same-side cable, the common kind.

**Pin order.** The strip doesn't twist, so conductor 1 stays on the +x
side from end to end. `assign_zif_nets()` wires J4 by pad position, not pad
number. The result is pad 12 = SCK, 11 MISO, 10 CS, 9 DR, 8 MOSI, 2 GND,
1 3V3. Pads 3-7 are the unused BTN/SCL/SDA lines. The FH12's two mounting
pads go to GND.

**Why a ZIF on the board.** The module end has to be a push-in non-ZIF,
because that's the part already on the module. At the board end, a ZIF
means:
- the cable goes in with zero force, 20 mm inside a ring, with the module
  dangling on the other end;
- the flip-lock holds the cable, instead of a friction grip working against
  the small module connector;
- it's 2.0 mm tall and its actuator is reachable through the 40 mm bore
  while the module is out.

**Assembly order.**
1. Screw the tower down.
2. Push the cable into the module's connector, conductors facing the rim.
3. Hold the module above the tower, lay the free end into the open J4 and
   close the flap.
4. Lower the module onto its ledge with the notches on the pegs.

**Still estimated.** The insertion depths (3.0 mm each end) and the FH12
slot height (1.0 mm) are guesses. Check them against the Molex 78127 and
Hirose FH12 drawings before ordering. Each 1 mm of error moves J4 by 1 mm.

## Power

**VBUS capacitance.** USB allows at most 10 uF directly on VBUS at plug-in,
to limit the inrush spike. Here that is only the two regulators' input
caps, C24 and C26, since the left one is fed through the link. They are 1 uF
(the AP2112's minimum), about 2 uF in all. The 10 uF caps sit behind the
regulators and don't count toward that limit.


The link still carries **5 V**, as stock does. Each half has its own 3.3 V
LDO. The PCA9555 has to run at 3.3 V: at 5 V its VIH (0.7 x VDD = 3.5 V) is
above what the RP2040 drives. Sending 3.3 V over the link would save U6, but
then a host cable plugged into J2 by mistake would put 5 V straight onto the
3.3 V rail. With 5 V on the link, that mistake is harmless.

## Pin map

RP2040 QFN-56. Pin numbers are checked against the symbol in the Ultra
Librarian `ul_RP2040.zip`. The footprint is copied into the repo as
`Weteor:RP2040_QFN56`.

This **replaces the earlier pin map** in this file (SPI on GP0-3, I2C on
GP26/27). With the chip placed, the pins were chosen by which side each net
arrives from: the matrix comes in from above-left, J3 is up and to the left,
the Cirque ZIF is to the right, and USB/QSPI are fixed on the top edge.

| function | GPIO | QFN pin | side (chip at rot -90) |
| --- | --- | --- | --- |
| SPI0 RX (Cirque MISO) | GP0 | 2 | up, toward J4 |
| Cirque CS (also SPI0 CSn) | GP1 | 3 | up |
| SPI0 SCK | GP2 | 4 | up |
| SPI0 TX (Cirque MOSI) | GP3 | 5 | up |
| Cirque DR | GP4 | 6 | up |
| Cols R0-R4 | GP5-GP9 | 7, 8, 9, 11, 12 | up |
| I2C1 SDA / SCL (expander) | GP10 / GP11 | 13 / 14 | up, left end (J3 is up-left) |
| Rows R0-R3 | GP12-GP15 | 15-18 | left, top |
| XIN / XOUT | dedicated | 20 / 21 | left (crystal) |
| SWCLK / SWDIO, RUN | dedicated | 24 / 25, 26 | left (test pads, reset) |
| QSPI | dedicated | 51-56 | right (flash) |
| USB DM / DP | dedicated | 46 / 47 | right (27R right beside them) |

The chip sits in the middle of the ring turned -90, so each side faces what
it connects to. The flash is to the right, rotated 180: its SD0/SCLK/SD3
pins (5-7) face the chip's 53/52/51 in the same order. SS/SD1/SD2 go over
its top to the far column, nested, without crossing. GP16-29 (the down side)
are spare.

All valid RP2040 function pins: SPI0 RX on GP0/4/16/20, CSn 1/5/17/21, SCK
2/6/18/22, TX 3/7/19/23; I2C1 SDA GP2/6/10/14/18/26, SCL 3/7/11/15/19/27.

## Diodes: by the switch, or grouped?

Keep them **by the switch**, where they already are.

- A diode is part of its switch's matrix node. Next to the switch, the
  switch-to-diode link is a few mm, and only the shared row and column nets
  travel. Grouped, every switch needs its own trace to the cluster: 17 extra
  traces per half instead of 9 shared nets, all converging on one spot.
- On the right, that spot would be the ring, which is already the densest
  area on the board.
- The stock routing already assumes it. Every row and column survives
  untouched on both halves, so the conversion only reroutes the last few cm
  into the new chip.
- Grouping only pays off when soldering many parts in one place matters
  more than routing, which isn't the case with hand-placed SOD-123s.

Related option, **not taken**: the right half could drop its diodes
altogether by wiring each of the 17 keys straight to a GPIO (23 are free
after SPI, DR and I2C). That removes 17 diodes but adds 17 traces into the
ring instead of 9, and throws away the existing matrix routing. The left
half has no such choice: the PCA9555 has 16 I/O for 18 keys, so it stays a
matrix with diodes.

## What the voltage change fixes

The stock board has **no regulator** — VBUS feeds everything at 5 V, and the
I2C pull-ups go to 5 V. That is why the Cirque needed the R7/R8 mod.

RP2040 is 3.3 V, so the conversion adds an LDO and the whole problem goes:

- no R7/R8 mod on the Cirque module
- no level shifting
- PCA9555 is happy at 3.3 V (2.3–5.5 V)
- pull-ups move to 3.3 V

## BOM delta

Removed (left): ATmega32U4-AU, 16 MHz crystal, its load caps and
decoupling, R8/R9, the 5 V I2C pull-ups R3/R4. J1, F1, the CC resistors and
the reset button move to the right rather than going away.

Added:

| ref | part | note |
| --- | --- | --- |
| U3 | RP2040 (QFN-56) | LCSC C2040 |
| U4 | W25Q128JVSIQ, 208-mil SOIC-8 | any >= 2 MB QSPI part in that package |
| Y2 | 12 MHz 3225 crystal | ABM8-272-T3 or similar; 15p loads, 1k on XOUT |
| U5, U6 | 3.3 V LDO, SOT-23-5, one per half | AP2112K-3.3 or RT9013-33 (same pinout: 1 IN, 2 GND, 3 EN, 5 OUT) |
| C10-C27 | 0402 100n/1u/15p, one 0805 10u | per the RP2040 hardware design guide |
| R10-R15 | 27R x2, 1k x2, 4k7 x2 | USB series, XOUT, BOOT, I2C pull-ups |
| U6, C26, C27 | AP2112K-3.3, 1u in / 10u out, 0805 | left LDO, at J2 where the link's 5 V comes in |
| U7 | USBLC6-2P6, SOT-666 | host USB ESD |
| JP1 | solder jumper | BOOT |
| J4 | Hirose FH12-12S-0.5SH(55), 12-way 0.5 mm right-angle ZIF, bottom contact | Cirque |
| — | 30 mm 12-way 0.5 mm FFC, same-side contacts | e.g. Adam Tech CA-DK05-12-30.0-A-44-88 |
| TP1-3 | 1.0 mm SMD test pads | SWD (nothing fitted) |
| TW1 holes | M3 screws into heat-set inserts in the tower lugs | |

Verify LCSC codes at order time — the repo's own build notes warn the BOM
drifts.

## Trackpad mounting

Superseded by the printed tower in `docs/cirque/README.md` (*Current
design*). Three M3 screws come up through the PCB into heat-set inserts in
the tower lugs, and the module is hand-wired with its connector removed. The
Dilemma's 4-hole pattern and FPC connector are no longer used.

## Firmware

QMK, `keyboards/3w6/` with an RP2040 revision. The board is **not** a QMK
split — one MCU plus an expander — so `SPLIT_KEYBOARD` stays off and the
custom matrix stays.

```make
# rules.mk
MCU = RP2040
BOOTLOADER = rp2040
CUSTOM_MATRIX = lite
SRC += matrix.c
I2C_DRIVER_REQUIRED = yes
SPI_DRIVER_REQUIRED = yes
POINTING_DEVICE_ENABLE = yes
POINTING_DEVICE_DRIVER = cirque_pinnacle_spi
```

```c
/* config.h */
#define CIRQUE_PINNACLE_DIAMETER_MM 40
#define CIRQUE_PINNACLE_SPI_CS_PIN  GP1
#define SPI_DRIVER                  SPID0
#define SPI_SCK_PIN                 GP2
#define SPI_MOSI_PIN                GP3
#define SPI_MISO_PIN                GP0
#define POINTING_DEVICE_MOTION_PIN  GP4    /* DR -- wired this time */
#define I2C_DRIVER                  I2CD1
#define I2C1_SDA_PIN                GP10
#define I2C1_SCL_PIN                GP11
#define RP2040_BOOTLOADER_DOUBLE_TAP_RESET
```

SPI0 and I2C1 have to be switched on in the ChibiOS config:

```c
/* halconf.h */
#define HAL_USE_SPI TRUE
#include_next <halconf.h>

/* mcuconf.h */
#include_next <mcuconf.h>
#undef  RP_SPI_USE_SPI0
#define RP_SPI_USE_SPI0 TRUE
#undef  RP_I2C_USE_I2C1
#define RP_I2C_USE_I2C1 TRUE
```

`matrix.c` needs its I2C pointed at I2C1 on GP10/GP11, and the direct
row/col pins changed from AVR (`B0`, `E6`…) to RP2040: cols GP5-GP9, rows
GP12-GP15. The expander side keeps the stock right-half port order. The PCA9555
address (0x20) and register map are unchanged.

Flash and RAM stop being a constraint — the 32U4's 32 KB was going to be tight
with the pointing device and mouse keys.

## Still open

- **Tenting puck vs tower.** One of the puck's four 4.4 mm holes, at
  (234.03, 84.56), lands in the tower wall: it is 20.5 mm from the pad
  centre, and the wall runs 19.15 to 22.35 mm. KiCad DRC flags it against the
  `tower wall` area. This came in with the `below` pad position, not with the
  RP2040 move. It needs a decision: rotate the puck pattern, drop that hole,
  or relieve the tower.
- **Routing.** USB D+/D- runs about 80 mm from J1 to the ring. That's fine for
  full speed, but keep it a pair. The crystal and QSPI want a human look.
  Rows and columns need joining from where their stubs now end, above the
  ring, to the left side of U3.
- **DRC errors inherited from footprints.** These are also in the stock
  board: J1/J3 pads are 0.175 mm apart against a 0.2 mm rule, J1 pads sit
  close to its notch edge, and the solder mask bridges on fine pitch. The
  0.4 mm QFN adds the same mask bridges. Set the fab's mask-web rule rather
  than chase them.
- No schematic yet. The nets live only in the PCB files.
- The firmware overlay in `firmware/qmk/keymaps/cirque` is still for the
  ATmega/I2C build; the RP2040 build needs a `3w6/rev3`-style keyboard
  definition.
