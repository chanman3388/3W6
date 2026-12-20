#!/usr/bin/env python3
"""Place the RP2040 conversion on both halves, from the plate geometry.

Stock rev2: ATmega32U4, host USB (J1) and reset (SW1) on the LEFT; PCA9555
expander (U2) on the RIGHT; the halves joined by J2/J3 (VBUS, GND, SDA, SCL).

This swaps the roles (see docs/rp2040/README.md for why):

  RIGHT  RP2040 + QSPI flash + crystal + 3.3 V LDO, all inside the Cirque
         tower ring, under the pad. Host USB J1 and its fuse/CC resistors
         moved over to the outer top corner, mirrored from where they were on
         the left. Reset SW1 moved here too. Cirque on SPI0 via a 7-pin
         jumper-wire header, also inside the ring.
  LEFT   PCA9555 in the ATmega's old spot, with its own 3.3 V LDO. J1, SW1,
         the crystal and the ATmega passives removed.

Both board outlines come from the PLATE (tools/make_right_plate.py halves),
so plate and PCB share one outline. The right PCB is the plate outline plus
the tower footprint, plus the J1 corner mirrored from the left half -- the
stock right half is 7.5 mm shorter there because it never carried J1.

What this does NOT do: route. Old tracks are kept where they still make
sense (they are hints, and most of the matrix wiring survives); tracks that
would short against a new part, or ran to a net that no longer exists, are
removed. Expect plenty of ratsnest. Zones are recreated but left unfilled.

Run inside nix-shell (needs pcbnew + shapely):
    nix-shell --run 'python3 tools/make_rp2040_pcbs.py'    # the PCB
    nix-shell --run 'python3 tools/make_rp2040_sch.py'     # schematic + links
"""
import glob, math, os, importlib.util
import pcbnew
from shapely.geometry import Point, Polygon, LineString, box
from shapely.ops import unary_union
from shapely.affinity import translate, scale

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SRC = os.path.join(ROOT, 'pcb/3w6/3W6.kicad_pcb')
# One project, both halves on one board at their stock panel positions (like
# the stock 3W6). Nets are kept per half -- /Left/GND, /Right/GND -- because
# the halves only meet through the link cable; tools/make_rp2040_sch.py writes
# the matching hierarchical schematic (sheets Left and Right).
PROJECT = os.path.join(ROOT, 'pcb/rp2040')
OUT = os.path.join(PROJECT, '3W6_RP2040.kicad_pcb')


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, name + '.py'))
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m


os.environ.setdefault('CIRQUE_PLATE_MODE', 'none')
LAYOUT = _load('layouts').apply()
mp = _load('make_right_plate')
mc = _load('make_carrier')
ps = _load('make_plate_stl')

CX, CY = mp.CENTRE
HALF_X = 165.0

# --- libraries ---------------------------------------------------------------
WETEOR = os.path.join(ROOT, 'pcb/part_library/weteor.pretty')
_std = (os.environ.get('KICAD_FOOTPRINT_DIR')
        or next(iter(sorted(glob.glob('/nix/store/*-kicad-footprints-*/share/kicad/footprints'))), None))
if not _std:
    raise SystemExit('KiCad footprint library not found; set KICAD_FOOTPRINT_DIR')


def lib(nick):
    return WETEOR if nick == 'Weteor' else os.path.join(_std, nick + '.pretty')


# --- tower ring: what the PCB has to keep clear ------------------------------
# From make_carrier.carrier_tower(): below the module the tower is solid from
# the ledge radius (bore - 1.2) out to the ring + lugs. Inside the ledge the
# PCB is open floor with ~7.9 mm of headroom under the module -- that is where
# the RP2040 goes.
R_LEDGE = mc.MODULE_DIA / 2 + mc.POCKET_CLR - 1.2          # 19.15
R_PARTS = R_LEDGE - 0.5                                     # courtyards stay inside this
TOWER = translate(mc.tower_profile(), CX, CY)
LUGS = [(CX + x, CY + y) for x, y in mc.lug_centres()]
# the M3 holes belong in the lugs, so they are cut out of the keep-out
TOWER_WALL = TOWER.difference(Point(CX, CY).buffer(R_LEDGE, quad_segs=96)).difference(
    unary_union([Point(x, y).buffer(3.8, quad_segs=24) for x, y in LUGS]))   # M3 courtyard r 3.45


# --- outlines ----------------------------------------------------------------
def mirror_axis():
    """Plate halves are exact mirrors about this x (outer edges 42.38 / 285.56).

    Note the switches mirror about 163.859, 0.11 mm off -- outline features use
    this axis, switch-relative ones would use that.
    """
    return (mp.left_half_material().bounds[0] + mp.right_half_material().bounds[2]) / 2


# The left J1 corner: the outer column's top edge sits at y=30.84 on the left
# (38.34 on the right) for x in [42.38, 60.38], and J1 sits in a 9.4 x 6.55 mm
# notch in the PCB there (46.46..55.86 x 30.77..37.32 in 3W6.kicad_pcb).
J1_NOTCH_LEFT = box(46.459, 20.0, 55.859, 37.321)
J1_LEFT = (51.159, 30.771)


# --- connector notches -------------------------------------------------------
# Mid-mount USB-C connectors drop into notches in the PCB edge. The outlines
# here come from the PLATE, which has no such notches, so they are put back:
# J1's mirrored from the stock left half, J2's and J3's lifted straight from
# the stock PCB. A router bit can't cut a square inside corner -- it leaves
# its own radius -- so each notch also gets dog-bone reliefs: a round
# overcut at each inside corner for the connector's square corner to sit in.
# Size: 1.0 mm (or 0.8 mm where that's all that fits) -- the fab's outline
# bit must be no bigger; check its minimum internal radius when ordering.
# Placement: the shield slots sit right beside these corners, so each relief
# is placed clear of the connector's copper (see dogbones()).
LINK_CONNECTORS = {'J2': (140.459, 80.621), 'J3': (187.079, 80.815)}
_STOCK_PCB = None


def stock_pcb_material():
    global _STOCK_PCB
    if _STOCK_PCB is None:
        rpcb = _load('make_right_pcb')
        loops = rpcb.read_loops(open(SRC).read())
        polys = [Polygon(L).buffer(0) for L in loops]
        _STOCK_PCB = polys[1].difference(unary_union([q for i, q in enumerate(polys) if i != 1]))
    return _STOCK_PCB


def stock_notch(outline, xy, r=9.0):
    """The part of `outline` near a connector that the stock PCB cuts away."""
    cut = outline.intersection(Point(*xy).buffer(r)).difference(stock_pcb_material())
    parts = [g for g in getattr(cut, 'geoms', [cut]) if g.area > 5.0]
    return unary_union(parts) if parts else None


_STOCK_BOARD = None


def connector_copper(refs, mirror=None, raise_by=0.0):
    """Pad shapes of stock connectors (from 3W6.kicad_pcb), optionally
    mirrored about x=mirror and moved up -- for J1, whose geometry is the
    stock left J1's mirrored (the footprint is symmetric)."""
    global _STOCK_BOARD
    if _STOCK_BOARD is None:
        _STOCK_BOARD = pcbnew.LoadBoard(SRC)
    out = []
    for fp in _STOCK_BOARD.GetFootprints():
        if fp.GetReference() in refs:
            out += [pad_shape(p) for p in fp.Pads()]
    g = unary_union(out)
    if mirror is not None:
        g = scale(g, -1, 1, origin=(mirror, 0))
    return translate(g, 0, -raise_by)


def dogbones(outline, notch, edge, copper=None, sizes=(1.0, 0.8), clear=0.25):
    """Relief overcuts at the notch's inside corners (those not on `edge`,
    the board edge before the notch was cut). Each corner tries, largest
    first, a circle through the corner placed diagonally into the board or
    along either notch wall (a "T-bone"), and takes the first that stays
    `clear` mm from the connector's copper. A corner where none fits is left
    square and reported."""
    keep = copper.buffer(clear) if copper is not None else None
    for poly in getattr(notch, 'geoms', [notch]):
        c = list(poly.simplify(0.05).exterior.coords)[:-1]
        for i, (x, y) in enumerate(c):
            if edge.distance(Point(x, y)) < 0.05:
                continue                      # on the board edge, not inside
            ax, ay = c[i - 1]; bx, by = c[(i + 1) % len(c)]
            e1 = (ax - x, ay - y); e2 = (bx - x, by - y)
            n1, n2 = math.hypot(*e1), math.hypot(*e2)
            e1 = (e1[0] / n1, e1[1] / n1); e2 = (e2[0] / n2, e2[1] / n2)
            if abs(e1[0] * e2[0] + e1[1] * e2[1]) > 0.3:
                continue                      # not a right-angle corner
            bis = (-(e1[0] + e2[0]), -(e1[1] + e2[1]))
            bn = math.hypot(*bis)
            dirs = [('diagonal', (bis[0] / bn, bis[1] / bn)),
                    ('along wall', (-e1[0], -e1[1])), ('along wall', (-e2[0], -e2[1]))]
            done = False
            for d in sizes:
                for kind, (ux, uy) in dirs:
                    circ = Point(x + d / 2 * ux, y + d / 2 * uy).buffer(d / 2, quad_segs=16)
                    if keep is None or not circ.intersects(keep):
                        outline = outline.difference(circ)
                        print(f'    relief at ({x:.2f}, {y:.2f}): {d} mm, {kind}')
                        done = True
                        break
                if done:
                    break
            if not done:
                print(f'    relief at ({x:.2f}, {y:.2f}): NONE fits clear of the connector copper -- left square')
    return outline


def notched(outline, notches):
    for n, copper in notches:
        if n is not None:
            outline = dogbones(outline.difference(n), n, outline.exterior, copper)
    # where a relief meets a not-quite-square stock corner it can leave a
    # sub-0.2 mm sliver that KiCad sees as a self-intersection; an opening
    # then closing of 0.1 mm removes those and nothing real
    outline = outline.buffer(-0.1, quad_segs=8).buffer(0.2, quad_segs=8).buffer(-0.1, quad_segs=8)
    if outline.geom_type == 'MultiPolygon':
        outline = max(outline.geoms, key=lambda p: p.area)
    return Polygon(outline.exterior)


def right_outlines():
    """(plate, pcb) outlines for the right half."""
    ax = mirror_axis()
    if not ps.HOST_USB_RIGHT:
        raise SystemExit('CIRQUE_HOST_USB=left: the RP2040 boards need host USB on the right')
    plate = ps.plate_outline()          # already carries the mirrored J1 corner
    pcb = plate.union(TOWER.buffer(ps.RING_CLR, quad_segs=32))
    pcb = pcb.buffer(0.05, quad_segs=8).buffer(-0.05, quad_segs=8)
    if pcb.geom_type == 'MultiPolygon':
        pcb = max(pcb.geoms, key=lambda p: p.area)
    pcb = Polygon(pcb.exterior)
    j1 = translate(scale(J1_NOTCH_LEFT, -1, 1, origin=(ax, 0)), 0, -mp.J1_RAISE).intersection(pcb)
    print('  connector reliefs, right:')
    return plate, notched(pcb, [
        (j1, connector_copper({'J1'}, mirror=ax, raise_by=mp.J1_RAISE)),
        (stock_notch(pcb, LINK_CONNECTORS['J3']), connector_copper({'J3'}))])


def left_outline():
    o = mp.left_half_material()
    print('  connector reliefs, left:')
    return notched(o, [(stock_notch(o, LINK_CONNECTORS['J2']), connector_copper({'J2'}))])


# --- pcbnew helpers ----------------------------------------------------------
mm, MM = pcbnew.FromMM, pcbnew.ToMM


def V(x, y):
    return pcbnew.VECTOR2I(mm(x), mm(y))


def pos(item):
    p = item.GetPosition()
    return MM(p.x), MM(p.y)


def net(b, name):
    n = b.FindNet(name)
    if n is None:
        n = pcbnew.NETINFO_ITEM(b, name)
        b.Add(n)
    return n


def hull(fp, grow=0.0):
    """Footprint courtyard (front or back) as a shapely polygon."""
    fp.BuildCourtyardCaches()
    for layer in (pcbnew.F_CrtYd, pcbnew.B_CrtYd):
        sps = fp.GetCourtyard(layer)
        if sps.OutlineCount():
            ol = sps.Outline(0)
            pts = [(MM(ol.CPoint(i).x), MM(ol.CPoint(i).y)) for i in range(ol.PointCount())]
            if len(pts) >= 3:
                return Polygon(pts).buffer(grow)
    sps = fp.GetBoundingHull()
    ol = sps.Outline(0)
    return Polygon([(MM(ol.CPoint(i).x), MM(ol.CPoint(i).y))
                    for i in range(ol.PointCount())]).buffer(grow)


def pad_shape(p, grow=0.0):
    bb = p.GetBoundingBox()
    return box(MM(bb.GetLeft()), MM(bb.GetTop()), MM(bb.GetRight()), MM(bb.GetBottom())).buffer(grow)


def edge_cuts(b, poly):
    # shapely leaves sub-micron segments where arcs meet; KiCad rejects those
    # as a malformed outline
    poly = poly.simplify(0.002, preserve_topology=True)
    for ring in [poly.exterior] + list(poly.interiors):
        c = list(ring.coords)
        for (x1, y1), (x2, y2) in zip(c, c[1:]):
            if math.hypot(x2 - x1, y2 - y1) < 1e-6:
                continue        # simplify() has already merged the tiny ones
            s = pcbnew.PCB_SHAPE(b, pcbnew.SHAPE_T_SEGMENT)
            s.SetLayer(pcbnew.Edge_Cuts); s.SetWidth(mm(0.05))
            s.SetStart(V(x1, y1)); s.SetEnd(V(x2, y2))
            b.Add(s)


def outline_on(b, poly, layer, width=0.12):
    c = list(poly.exterior.coords)
    for (x1, y1), (x2, y2) in zip(c, c[1:]):
        s = pcbnew.PCB_SHAPE(b, pcbnew.SHAPE_T_SEGMENT)
        s.SetLayer(layer); s.SetWidth(mm(width))
        s.SetStart(V(x1, y1)); s.SetEnd(V(x2, y2))
        b.Add(s)


def zone(b, poly, layer, netname=None, rule_area=False, name=''):
    z = pcbnew.ZONE(b)
    z.SetLayer(layer)
    ol = z.Outline()
    ol.NewOutline()
    for x, y in list(poly.exterior.coords)[:-1]:
        ol.Append(mm(x), mm(y))
    for ring in poly.interiors:
        ol.NewHole()
        for x, y in list(ring.coords)[:-1]:
            ol.Append(mm(x), mm(y), -1, 0)
    if rule_area:
        z.SetIsRuleArea(True)
        z.SetDoNotAllowFootprints(True)
        z.SetDoNotAllowTracks(False)
        z.SetDoNotAllowVias(False)
        z.SetDoNotAllowPads(False)
        z.SetDoNotAllowZoneFills(False)
        z.SetLayerSet(pcbnew.LSET.AllCuMask())
    else:
        z.SetNet(net(b, netname))
        z.SetMinThickness(mm(0.25))
        z.SetLocalClearance(mm(0.3))
        z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
        z.SetThermalReliefGap(mm(0.3))
        z.SetThermalReliefSpokeWidth(mm(0.4))
    if name:
        z.SetZoneName(name)
    b.Add(z)
    return z


def place(b, ref, nick, name, xy, rot=0.0, value='', nets=None, back=False):
    fp = pcbnew.FootprintLoad(lib(nick), name)
    if fp is None:
        raise SystemExit(f'{ref}: footprint {nick}:{name} not found')
    fp.SetFPID(pcbnew.LIB_ID(nick, name))
    fp.SetReference(ref)
    fp.SetValue(value or name)
    b.Add(fp)
    fp.SetPosition(V(*xy))
    fp.SetOrientationDegrees(rot)
    if back:
        fp.Flip(fp.GetPosition(), pcbnew.FLIP_DIRECTION_LEFT_RIGHT)
    for p in fp.Pads():
        n = (nets or {}).get(p.GetNumber())
        if n:
            p.SetNet(net(b, n))
    return fp


# --- board surgery -----------------------------------------------------------
def base_board():
    """3W6.kicad_pcb with the panel frame, breakaway tabs and zones gone."""
    b = pcbnew.LoadBoard(SRC)
    for fp in list(b.GetFootprints()):
        if 'Breakaway' in fp.GetFPID().GetLibItemName().wx_str():
            b.Delete(fp)
    for z in list(b.Zones()):
        b.Delete(z)
    for d in list(b.GetDrawings()):
        bb = d.GetBoundingBox()
        if d.GetLayer() == pcbnew.Edge_Cuts:
            b.Delete(d)
        elif d.GetLayer() in (pcbnew.Dwgs_User, pcbnew.Cmts_User, pcbnew.F_Fab) and \
                box(MM(bb.GetLeft()), MM(bb.GetTop()), MM(bb.GetRight()), MM(bb.GetBottom())).intersects(TOWER):
            b.Delete(d)         # stock thumb/trackball sketches, superseded by the tower
    return b


def side_of(x):
    return 'Right' if x >= HALF_X else 'Left'


def prefix_nets(b):
    """Give every net its half's sheet path: GND -> /Left/GND, /Row_R0 ->
    /Right/Row_R0. Matches the hierarchical labels in the schematic."""
    def nn(name, x):
        return f'/{side_of(x)}/{name.lstrip("/")}'
    for fp in b.GetFootprints():
        x, _ = pos(fp)
        for p in fp.Pads():
            if p.GetNetCode() > 0:
                p.SetNet(net(b, nn(p.GetNetname(), x)))
    for t in b.GetTracks():
        if t.GetNetCode() > 0:
            x = MM(t.GetPosition().x) if t.GetClass() == 'PCB_VIA' else \
                (MM(t.GetStart().x) + MM(t.GetEnd().x)) / 2
            t.SetNet(net(b, nn(t.GetNetname(), x)))
    for z in b.Zones():
        if not z.GetIsRuleArea() and z.GetNetCode() > 0:
            z.SetNet(net(b, nn(z.GetNetname(), MM(z.GetBoundingBox().GetCenter().x))))


def remove_refs(b, refs):
    gone = []
    for fp in list(b.GetFootprints()):
        if fp.GetReference() in refs:
            gone.append(fp.GetReference())
            b.Delete(fp)
    missing = set(refs) - set(gone)
    if missing:
        raise SystemExit(f'expected to remove {sorted(missing)} but they are not on the board')


def rename_nets(b, mapping):
    for fp in b.GetFootprints():
        for p in fp.Pads():
            if p.GetNetname() in mapping:
                p.SetNet(net(b, mapping[p.GetNetname()]))
    for t in b.GetTracks():
        if t.GetNetname() in mapping:
            t.SetNet(net(b, mapping[t.GetNetname()]))


def clean_tracks(b, new_fps, keepout=None):
    """Drop tracks that would short against new parts, sit in `keepout`, or
    belong to a net that no longer has two pads."""
    pads = {}
    for fp in b.GetFootprints():
        for p in fp.Pads():
            if p.GetNetCode() > 0:
                pads[p.GetNetname()] = pads.get(p.GetNetname(), 0) + 1
    new_pads = [(pad_shape(p, 0.2), p.GetNetname()) for fp in new_fps for p in fp.Pads()]
    # a tenting puck's courtyard is a 41 mm circle; only its holes matter
    new_bodies = unary_union([hull(fp) for fp in new_fps if not fp.GetReference().startswith('REF')]
                             + [pad_shape(p, 0.3) for fp in new_fps
                                if fp.GetReference().startswith('REF') for p in fp.Pads()])
    stats = {'orphan net': 0, 'clash': 0, 'keepout': 0}
    for t in list(b.GetTracks()):
        if t.GetClass() == 'PCB_VIA':
            g = Point(MM(t.GetPosition().x), MM(t.GetPosition().y)).buffer(MM(t.GetWidth(pcbnew.F_Cu)) / 2)
        else:
            g = LineString([(MM(t.GetStart().x), MM(t.GetStart().y)),
                            (MM(t.GetEnd().x), MM(t.GetEnd().y))]).buffer(MM(t.GetWidth()) / 2)
        n = t.GetNetname()
        if pads.get(n, 0) < 2:
            why = 'orphan net'
        elif keepout is not None and g.intersects(keepout):
            why = 'keepout'
        elif g.intersects(new_bodies) or any(g.intersects(s) and pn != n for s, pn in new_pads):
            why = 'clash'
        else:
            continue
        stats[why] += 1
        b.Delete(t)
    return stats


# =============================================================================
# RIGHT: RP2040 under the pad
# =============================================================================
# Pin map (RP2040 QFN-56, checked against the symbol in ul_RP2040.zip).
# The chip sits at rot -90 in the middle of the ring, so its sides face:
#   up    (pins 1-14,  GP0-11)  SPI0 to the Cirque ZIF, matrix cols, I2C to J3
#   right (pins 43-56)          QSPI to the flash, USB out to J1, VREG
#   left  (pins 15-28)          crystal, SWD pads, matrix rows (GP12-15), RUN
#   down  (pins 29-42)          spare GP16-29; IOVDD 33/42 decoupling
RP_NETS = {
    # supplies
    **{n: '+3V3' for n in ('1', '10', '22', '33', '42', '49', '43', '44', '48')},
    '45': '+1V1', '23': '+1V1', '50': '+1V1',
    '57': 'GND', '19': 'GND',                       # EP, TESTEN
    # clock, debug, reset
    '20': 'XIN', '21': 'XOUT', '24': 'SWCLK', '25': 'SWDIO', '26': 'RUN',
    # USB
    '46': 'USB_DM', '47': 'USB_DP',
    # QSPI
    '51': 'QSPI_SD3', '52': 'QSPI_SCLK', '53': 'QSPI_SD0',
    '54': 'QSPI_SD2', '55': 'QSPI_SD1', '56': 'QSPI_SS',
    # SPI0 to the Cirque on the up side, nearest the ZIF: GP0 RX (MISO),
    # GP1 CS (any GPIO; also SPI0 CSn), GP2 SCK, GP3 TX (MOSI), GP4 DR
    '2': 'CIRQUE_MISO', '3': 'CIRQUE_CS', '4': 'CIRQUE_SCK', '5': 'CIRQUE_MOSI',
    '6': 'CIRQUE_DR',
    # matrix: cols on GP5-9 (up side), rows on GP12-15 (top of the left side)
    '7': '/Col_R0', '8': '/Col_R1', '9': '/Col_R2', '11': '/Col_R3', '12': '/Col_R4',
    '15': '/Row_R0', '16': '/Row_R1', '17': '/Row_R2', '18': '/Row_R3',
    # I2C1 to the expander: GP10 SDA, GP11 SCL (up side, left end -> J3)
    '13': 'I2C_SDA', '14': 'I2C_SCL',
}
GPIO_OF_PIN = {'2': 0, '3': 1, '4': 2, '5': 3, '6': 4, '7': 5, '8': 6, '9': 7, '11': 8,
               '12': 9, '13': 10, '14': 11, '15': 12, '16': 13, '17': 14, '18': 15}

C0402 = ('Weteor', 'C_0402_HandSolder')
R0402 = ('Weteor', 'R_0402_HandSolder')


# Ring floor, pad-centre frame, keys at -y. The module's connector is at
# 6 o'clock, so the FFC runs straight up the middle (x within +/-3.25) from
# y=+17 to the ZIF just above centre. It lies at ~1 mm with slack, so parts
# no taller than an 0402 (0.5 mm) may sit under it -- except in front of the
# ZIF mouth and where it drops from the module. MCU block down the left,
# power and SWD on the right.
#
# EVERYTHING IS ON THE TOP SIDE (single-sided assembly is cheaper). The
# decoupling caps are placed by place_decaps(): each goes to the free spot
# nearest its own pin, outside lanes kept open for the QSPI, USB and SPI
# escapes.
CHIP = (-1.5, 3.5)               # top of courtyard clears the ZIF mouth zone
CHIP_ROT = -90
FLASH = (CHIP[0] + 4.06 + 1.8 + 4.65, CHIP[1] - 1.6)   # level with QSPI pins 51-56
XTAL = (CHIP[0] - 4.06 - 1.6 - 2.1, CHIP[1] - 0.4)    # level with XIN/XOUT


def ch(dx, dy):
    """Offset from the RP2040's centre."""
    return (CHIP[0] + dx, CHIP[1] + dy)


def right_parts():
    """(ref, (nick, name), (dx, dy) from the pad centre, rot, value, nets, back)"""
    c = lambda a, b: {'1': a, '2': b}
    zx, zy, _, _ = ffc_zif()
    P = [
        ('U3', ('Weteor', 'RP2040_QFN56'), CHIP, CHIP_ROT, 'RP2040', RP_NETS, False),
        # W25Q128JVSIQ, 208-mil SOIC-8 (W25Q128JV rev I, fig. 1a), right of
        # the chip. At rot 180 its 5-6-7 column (SD0, SCLK, SD3) faces the
        # chip's 53-52-51 in the same top-to-bottom order; SS/SD1/SD2 (56-54)
        # go over the top to the far column, nested, without crossing.
        ('U4', ('Package_SO', 'SOIC-8_5.3x5.3mm_P1.27mm'), FLASH, 180, 'W25Q128JVSIQ',
         {'1': 'QSPI_SS', '2': 'QSPI_SD1', '3': 'QSPI_SD2', '4': 'GND',
          '5': 'QSPI_SD0', '6': 'QSPI_SCLK', '7': 'QSPI_SD3', '8': '+3V3'}, False),
        # 12 MHz ABM8-272-T3 left of the chip, opposite XIN/XOUT (pins 20/21);
        # its 1k and 15p loads are placed by search (RING_EXTRAS)
        ('Y2', ('Crystal', 'Crystal_SMD_3225-4Pin_3.2x2.5mm'), XTAL, 0, 'ABM8-272-T3',
         {'1': 'XIN', '2': 'GND', '3': 'XOUT_R', '4': 'GND'}, False),
        # I2C pull-ups to 3.3 V, out of the ring beside J3 -- the mirror of
        # where the stock board had R3/R4 beside J2 (136.56, 88.92 / 133.66, 86.82)
        ('R14', R0402, (191.159 - 240.46, 88.921 - 104.0), 36, '4k7', c('I2C_SDA', '+3V3'), False),
        ('R15', R0402, (194.059 - 240.46, 86.821 - 104.0), -144, '4k7', c('I2C_SCL', '+3V3'), False),
        # Cirque FFC: the ZIF is placed by ffc_zif(); its nets are assigned
        # by pad position in assign_zif_nets().
        ('J4', ZIF_FP, (zx, zy), ZIF_ROT, 'FH12-12S-0.5SH(55)', {'MP': 'GND'}, False),
    ]
    return P


# Decoupling, placed by search (place_decaps). Each entry: ref, value,
# supply net, the U3 pins it serves. Most constrained first.
DECAPS = [
    ('C14', '100n', '+3V3', ('48', '49')),    # USB_VDD + IOVDD, adjacent pins
    ('C17', '100n', '+1V1', ('50',)),         # DVDD
    ('C20', '1u',   '+1V1', ('45',)),         # VREG_VOUT
    ('C19', '1u',   '+3V3', ('44',)),         # VREG_VIN
    ('C16', '100n', '+3V3', ('43',)),         # ADC_AVDD
    ('C15', '100n', '+3V3', ('42',)),         # IOVDD
    ('C13', '100n', '+3V3', ('33',)),         # IOVDD
    ('C12', '100n', '+3V3', ('22',)),         # IOVDD
    ('C18', '100n', '+1V1', ('23',)),         # DVDD
    ('C11', '100n', '+3V3', ('10',)),         # IOVDD
    ('C10', '100n', '+3V3', ('1',)),          # IOVDD
]
C0805 = ('Capacitor_SMD', 'C_0805_2012Metric_Pad1.18x1.45mm_HandSolder')
# Placed by search after the decoupling, each next to what it serves
# (target footprint ref, then the item). Hardware design with RP2040 sec 2:
# 27R USB terminations "close to RP2040"; the 1k BOOT resistor close to the
# flash; the crystal parts short.
RING_EXTRAS = [
    ('U3', ('R11', R0402, '27R', {'1': 'USB_DP', '2': 'USB_C_DP'}, ('47',))),
    ('U3', ('R10', R0402, '27R', {'1': 'USB_DM', '2': 'USB_C_DM'}, ('46',))),
    ('U3', ('C28', C0805, '10u', {'1': '+3V3', '2': 'GND'}, ('44', '43'))),   # bulk; the LDO is ~70 mm away
    ('U3', ('R12', R0402, '1k', {'1': 'XOUT', '2': 'XOUT_R'}, ('21',))),
    ('Y2', ('C22', C0402, '15p', {'1': 'XIN', '2': 'GND'}, ('1',))),
    ('Y2', ('C23', C0402, '15p', {'1': 'XOUT_R', '2': 'GND'}, ('3',))),
    ('U4', ('C21', C0402, '100n', {'1': '+3V3', '2': 'GND'}, ('8',))),
    ('U4', ('R13', R0402, '1k', {'1': 'QSPI_SS', '2': 'BOOT'}, ('1',))),
    # BOOTSEL: short JP1 with tweezers while tapping reset. Only needed to
    # recover a bad flash -- QMK's double-tap reset covers normal use, and
    # a blank chip enumerates as a bootloader by itself.
    ('R13', ('JP1', ('Jumper', 'SolderJumper-2_P1.3mm_Open_RoundedPad1.0x1.5mm'), 'BOOT',
             {'1': 'BOOT', '2': 'GND'}, ('2',))),
]
CAP_HALF = (1.08, 0.46)          # C_0402_HandSolder courtyard half-sizes
CAP_PAD1 = -0.5675               # pad 1 (supply) local x


def reserved_lanes():
    """Board areas the search must leave free for tracks (pad-centre frame)."""
    cx, cy = CHIP
    fx, fy = FLASH
    top, right, left = cy - 4.06, cx + 4.06, cx - 4.06
    lanes = [
        box(-3.4, -4.6, 3.4, -1.0),               # in front of the ZIF mouth: cable at slot height
        box(-5.0, 11.5, 5.0, 19.0),               # where the cable drops from the module
        box(cx + 0.4, -1.0, cx + 2.4, top),       # SPI0 (GP0-4) straight up...
        box(cx + 0.4, -2.4, fx + 1.0, -1.0),      # ...and right, round the ZIF's end
        box(cx - 2.8, -1.0, cx + 0.4, top),       # matrix cols + I2C up and out
        box(right, cy - 2.9, fx - 4.65, cy - 0.35),   # QSPI 51-56 across to the flash
        box(right - 0.4, fy - 3.0 - 1.1, fx + 4.65 + 1.0, fy - 3.0),   # ...over its top
        box(fx + 4.65, fy - 3.0 - 1.1, fx + 4.65 + 1.0, fy + 3.0),     # ...down its far side
        box(right, cy + 0.75, right + 1.2, cy + 1.65),                 # USB DP/DM out
        box(left - 1.2, cy - 2.9, left, cy - 1.15),   # rows (GP12-15) out of the left side
    ]
    return unary_union([translate(l, CX, CY) for l in lanes])


# SWD: three bare SMD test pads beside the chip's SWD pins, for a debug
# probe during bring-up of the first boards. Pogo pins or three soldered
# wires, with the module lifted out. Placed after everything else.
TP_FP = ('TestPoint', 'TestPoint_Pad_D1.0mm')
SWD_PADS = [
    ('TP1', TP_FP, 'SWCLK', {'1': 'SWCLK'}, ('24',)),
    ('TP2', TP_FP, 'SWDIO', {'1': 'SWDIO'}, ('25',)),
    ('TP3', TP_FP, 'GND', {'1': 'GND'}, ('24', '25')),
]


_KEEP = []


def _shape(nick, name, own='1'):
    """Courtyard bounds and the position of pad `own` of a footprint at the
    origin, for each of the four right-angle rotations."""
    from shapely.affinity import rotate as srot
    # measured off-board: adding it to a throwaway BOARD let Python free
    # that board under the footprint and crash SaveBoard later
    fp = pcbnew.FootprintLoad(lib(nick), name)
    _KEEP.append(fp)
    fp.SetPosition(V(0, 0))
    g = hull(fp)
    p1 = next(p for p in fp.Pads() if p.GetNumber() == own)
    pad = Point(*pos(p1))
    out = {}
    for rot in (0, 90, 180, -90):
        # KiCad local -> global is a rotation by -rot here (y down)
        out[rot] = (srot(g, -rot, origin=(0, 0)).bounds, srot(pad, -rot, origin=(0, 0)).coords[0])
    return out


CHOC_BODY = 7.0 + 0.2           # half of the ~14 mm bottom housing, + margin


def is_choc(fp):
    return 'choc' in fp.GetFPID().GetLibItemName().wx_str().lower()


def body(fp, grow=0.05):
    """What a footprint really occupies on the board. For Choc switches that
    is the bottom housing (~14 x 14 mm, sitting on the PCB under the plate),
    not the courtyard, which is a whole keycap -- the stock board already puts
    J1's parts inside it, between the switches."""
    if is_choc(fp):
        from shapely.affinity import rotate as srot
        x, y = pos(fp)
        sq = srot(box(-CHOC_BODY, -CHOC_BODY, CHOC_BODY, CHOC_BODY),
                  -fp.GetOrientationDegrees(), origin=(0, 0))
        return translate(sq, x, y).union(unary_union([pad_shape(p, 0.3) for p in fp.Pads()]))
    return hull(fp, grow)


def place_near(b, target, items, step=0.15, reach=7.0, floor=None, lanes=None):
    """Put each item at the free top-side spot whose pad 1 is nearest the
    pin(s) of `target` it serves. items: (ref, (nick, name), value, nets,
    pins[, own pad]) -- the optional last field picks which of the item's
    own pads should face the target instead of pad 1. Defaults: inside the
    tower ring, clear of the reserved lanes."""
    from shapely.prepared import prep
    pads = {}
    for p in target.Pads():
        pads.setdefault(p.GetNumber(), []).append(pos(p))
    if floor is None:
        floor = Point(CX, CY).buffer(R_PARTS, quad_segs=64)
        lanes = reserved_lanes() if lanes is None else lanes
    floor = prep(floor)
    taken = unary_union([body(fp) for fp in b.GetFootprints()
                         if not fp.IsFlipped() and not fp.GetReference().startswith('REF')]
                        + [pad_shape(q, 0.5) for fp in b.GetFootprints()      # puck holes etc.
                           if fp.GetReference().startswith('REF') for q in fp.Pads()]
                        + ([lanes] if lanes is not None else []))
    shapes, placed = {}, []
    for item in items:
        ref, fpn, val, nets, pins = item[:5]
        own = item[5] if len(item) > 5 else '1'
        if (fpn, own) not in shapes:
            shapes[(fpn, own)] = _shape(*fpn, own)
        pts = [q for n in pins for q in pads[n]]
        tx = sum(q[0] for q in pts) / len(pts)
        ty = sum(q[1] for q in pts) / len(pts)
        tk = prep(taken)
        best = None
        n = int(reach / step)
        for i in range(-n, n + 1):
            for j in range(-n, n + 1):
                x, y = tx + i * step, ty + j * step
                for rot, ((bx0, by0, bx1, by1), (px, py)) in shapes[(fpn, own)].items():
                    d = math.hypot(x + px - tx, y + py - ty)
                    if best and d >= best[0]:
                        continue
                    r = box(x + bx0 - 0.05, y + by0 - 0.05, x + bx1 + 0.05, y + by1 + 0.05)
                    if floor.contains(r) and not tk.intersects(r):
                        best = (d, x, y, rot)
        if best is None:
            raise SystemExit(f'no room for {ref} near pins {pins}')
        d, x, y, rot = best
        fp = place(b, ref, fpn[0], fpn[1], (x, y), rot, val, nets)
        taken = taken.union(hull(fp, 0.05))
        placed.append(fp)
        print(f'    {ref:4} {val:5} -> pin {"/".join(pins):5} {d:.2f} mm')
    return placed


def place_decaps(b, u3):
    return place_near(b, u3, [(ref, C0402, val, {'1': supply, '2': 'GND'}, pins)
                              for ref, val, supply, pins in DECAPS])


# --- Cirque cable ------------------------------------------------------------
# The module keeps its Molex 78127-1128 (vertical, non-ZIF, one-sided
# contacts). A 30 mm, 12-way, 0.5 mm FFC hangs straight down from it, turns
# 90 deg near the PCB and runs inboard into a right-angle ZIF on the board.
#
#   module connector  make_carrier.CONN_*: 6 o'clock, slot ~15.6 mm from the
#                     pad centre, long side along the bottom edge
#   its mouth         tower top 9.50 - PCB+adhesive 0.99 - mated height 4.10
#                     = 4.41 mm above the PCB
#   board connector   Hirose FH12-12S-0.5SH(55): 2.0 mm tall, flip-lock,
#                     BOTTOM contact, mouth facing the module connector
#
# The cable can only leave the connector straight inward, so the ZIF sits a
# fixed distance toward the centre from wherever the connector is.
#
# Contacts: confirmed on the real module (user) -- the 78127's contacts are
# on the rim side of its slot, so the cable's bare conductors face outward at
# the top. Following the cable round its 90 deg bend toward the centre, that
# face ends up facing DOWN at the board: bottom-contact ZIF (FH12, not FH12A)
# with a same-side ("type A") cable.
#
# Pin order: the strip keeps its conductor order across its width, so
# assign_zif_nets() wires each ZIF pad by its position across the cable, not
# by pad number. Which end is pin 1 is make_carrier.CONN_PIN1_SIGN.
CIRQUE_PINS = ['CIRQUE_SCK', 'CIRQUE_MISO', 'CIRQUE_CS', 'CIRQUE_DR', 'CIRQUE_MOSI',
               None, None, None,          # BTN2, BTN3, BTN1 -- unused
               None, None,                # SCL, SDA -- unused in SPI mode
               'GND', '+3V3']             # datasheet Table 1, pins 1-12
ZIF_FP = ('Connector_FFC-FPC', 'Hirose_FH12-12S-0.5SH_1x12-1MP_P0.50mm_Horizontal')
ZIF_MOUTH_LOCAL_Y = 4.4          # front of the flip-lock, from the KiCad footprint
FFC_LEN = float(os.environ.get('CIRQUE_FFC_LEN', '30'))
FFC_INSERT_TOP = 3.0             # ESTIMATED insertion into the 78127
FFC_INSERT_BOT = 3.0             # ESTIMATED insertion into the FH12
ZIF_SLOT_Z = 1.0                 # ESTIMATED: slot centre of a 2.0 mm tall FH12
FFC_BEND_R = 1.5                 # inside radius of the single 90 deg bend
FFC_SLACK = 1.0                  # deliberately short of taut; the excess bows
                                 # up into the free height under the module
# direction the cable runs: from the connector straight at the pad centre
_r = math.hypot(mc.CONN_X, mc.CONN_Y)
FFC_DIR = (-mc.CONN_X / _r, -mc.CONN_Y / _r)
# KiCad rotation that turns the footprint's mouth (local +y) back toward the
# module connector: local (0, 1) -> (sin t, cos t) in this file's convention
ZIF_ROT = round(math.degrees(math.atan2(-FFC_DIR[0], -FFC_DIR[1])), 6)


def ffc_zif():
    """(dx, dy) of the ZIF footprint origin from the pad centre, the run, and
    the height of the module connector's mouth.

    free length = L - both insertions
               = drop + horizontal run - (2 - pi/2) r     (one 90 deg bend)
    """
    z_mouth = mc.TOWER_H_RING - mc.PCB_ADHESIVE - mc.CONN_MATED_H
    drop = z_mouth - ZIF_SLOT_Z
    run = (FFC_LEN - FFC_INSERT_TOP - FFC_INSERT_BOT - drop
           + (2 - math.pi / 2) * FFC_BEND_R - FFC_SLACK)
    mx, my = mc.CONN_X + run * FFC_DIR[0], mc.CONN_Y + run * FFC_DIR[1]
    # the mouth is at local y = +4.4, i.e. 4.4 mm back toward the connector
    return mx + ZIF_MOUTH_LOCAL_Y * FFC_DIR[0], my + ZIF_MOUTH_LOCAL_Y * FFC_DIR[1], run, z_mouth


def assign_zif_nets(b, fp):
    """Wire ZIF pads 1-12 by where they sit across the cable, not by number."""
    tx, ty = mc.CONN_TANGENT
    cx, cy = CX + mc.CONN_X, CY + mc.CONN_Y
    sig = [p for p in fp.Pads() if p.GetNumber() not in ('MP', '')]
    for p in sig:
        x, y = pos(p)
        s = ((x - cx) * tx + (y - cy) * ty) * mc.CONN_PIN1_SIGN   # + toward pin 1
        k = round((2.75 - s) / 0.5) + 1
        if not 1 <= k <= 12:
            raise SystemExit(f'ZIF pad {p.GetNumber()} at offset {s:.2f} maps to no module pin')
        n = CIRQUE_PINS[k - 1]
        if n:
            p.SetNet(net(b, n))
    return {p.GetNumber(): p.GetNetname() for p in sig}


def host_usb_parts(ax):
    """J1 group mirrored from the left: (ref, lib, abs xy, rot, value, nets).

    Mirrored about the outline axis so J1 sits in its notch; 2-pin parts keep
    their rotation (a mirrored 0402 is the same 0402)."""
    # mirrored, and raised with the corner (make_right_plate.J1_RAISE)
    m = lambda x, y: (2 * ax - x, y - mp.J1_RAISE)
    return [
        ('J1', ('Weteor', 'USB-C-12-Pin-MidMount'), m(*J1_LEFT), 0, 'USB-C',
         {'A1': 'GND', 'A12': 'GND', 'B1': 'GND', 'B12': 'GND',
          'A4': 'VBUS', 'A9': 'VBUS', 'B4': 'VBUS', 'B9': 'VBUS',
          'A5': 'CC1', 'B5': 'CC2', 'A6': 'USB_C_DP', 'B6': 'USB_C_DP',
          'A7': 'USB_C_DM', 'B7': 'USB_C_DM'}),
        ('F1', ('Fuse', 'Fuse_1206_3216Metric'), m(59.934, 37.446), -90, '500mA',
         {'1': 'VBUS', '2': 'VBUS_F'}),        # -> D60 -> +5V (reverse-current block)
        # CC pull-downs. Their positions are mirrored from the left, but J1
        # itself is not mirrored, so its pads keep their sides: B5 (CC2) is
        # left of centre, A5 (CC1) right. Nets follow the pads, not the
        # stock refs, so the two tracks don't cross.
        ('R1', R0402, m(55.359, 39.471), 0, '5k1', {'1': 'CC2', '2': 'GND'}),
        ('R2', R0402, m(46.584, 39.421), 180, '5k1', {'1': 'CC1', '2': 'GND'}),
    ]


# ESD protection on the host USB, at the connector so a zap is clamped before
# it reaches anything: USBLC6-2P6 in SOT-666 (1.6 x 1.6 mm). The SOT-23-6
# -2SC6 is easier to hand-solder, but under J1 there are only ~2.9 mm between
# its pins and SW2's housing (even with the corner raised), and only the
# SOT-666 fits there; the -2SC6 ended up ~10 mm away. Same pinout:
# flow-through I/O1 = pins 1/6, I/O2 = 3/4, 2 GND, 5 VBUS.
# On the connector side of the 27R terminations and of the fuse.
# Directly under J1: its VBUS pin (the middle of one row) is aimed at J1's
# data pads, so that row faces the connector and the data lines flow
# straight through it, connector side to ring side.
USB_ESD = [('U7', ('Package_TO_SOT_SMD', 'SOT-666'), 'USBLC6-2P6',
            {'1': 'USB_C_DP', '6': 'USB_C_DP', '3': 'USB_C_DM', '4': 'USB_C_DM',
             '2': 'GND', '5': 'VBUS'}, ('A6', 'A7', 'B6', 'B7'), '5')]


# Schottky after the fuse: blocks current flowing back out of J1 into the
# host when the board also gets 5 V another way -- a host or charger plugged
# into a USB-C link port (J2/J3) by mistake. ~0.3-0.4 V drop; both AP2112s
# still have ample headroom. SS14 / B5819W, SOD-123 (JLCPCB basic).
# Device:D convention: pad 1 = cathode (+5V side), pad 2 = anode (fuse side).
VBUS_DIODE = [('D60', ('Weteor', 'D_SOD-123'), 'SS14',
               {'1': '+5V', '2': 'VBUS_F'}, ('2',), '2')]      # anode faces F1's output


# 3.3 V LDO (AP2112K-3.3 / RT9013-33 pinout: 1 VIN, 2 GND, 3 EN, 5 VOUT),
# placed by place_near() beside F1's +5V side, with its caps.
RIGHT_LDO = [
    ('U5', ('Package_TO_SOT_SMD', 'SOT-23-5'), 'AP2112K-3.3',
     {'1': '+5V', '2': 'GND', '3': '+5V', '5': '+3V3'}, ('1',)),         # pad 1 = VIN, at D60's cathode
    ('C24', C0805, '1u', {'1': '+5V', '2': 'GND'}, ('1',)),
]
RIGHT_LDO_OUT = [('C25', C0805, '10u', {'1': '+3V3', '2': 'GND'}, ('5',))]


# Reset. The left's SW1 spot mirrors onto (236.9, 95.4), which is inside the
# tower, so it can't simply follow. These came from a grid search over the
# free board (courtyards + 0.25, tower + 0.5, 1 mm in from the edge), ranked
# by clearance to the keycap envelopes (18 x 17; 26.5 x 16.5 for 1.5u) and
# the tower -- a press-through hole has to stay out from under a cap:
#   (261.5, 84.0)  between the col 4/5 bottom keys, outboard of the pad:
#                  1.46 mm to the nearest keycap, 3.22 mm to the tower
#   (218.5, 85.0)  inboard of the pad: 1.36 / 2.72
# First free one wins; the plate gets a hole over it (make_plate_stl.py).
RESET_CANDIDATES = [(261.5, 84.0, 0), (218.5, 85.0, 0)]


def free_spot(b, outline, fp_size=(9.0, 4.0)):
    taken = unary_union([hull(fp, 0.25) for fp in b.GetFootprints()]
                        + [TOWER.buffer(0.5)])
    inner = outline.buffer(-1.0)
    from shapely.affinity import rotate
    for x, y, rot in RESET_CANDIDATES:
        w, h = fp_size
        g = translate(rotate(box(-w / 2, -h / 2, w / 2, h / 2), -rot, origin=(0, 0)), x, y)
        if inner.contains(g) and not g.intersects(taken):
            return x, y, rot
    return None


RIGHT_REMOVE = ['U2', 'C3', 'R5'] + ([] if mp.KEEP_SW17 else ['SW17', 'D17'])


def build_right(b):
    plate, outline = right_outlines()
    # U2/C3/R5: the expander moves left. SW17/D17: the outer thumb gives way
    # to the pad in the 'below' layout. (Removed in build() before either half
    # is built: J1/F1/R1/R2/SW1 leave the left and are re-placed here.)
    rename_nets(b, {'VSS': 'GND', 'VDD': '+5V',
                    '/I2C_SDA_R': 'I2C_SDA', '/I2C_SCL_R': 'I2C_SCL'})
    edge_cuts(b, outline)

    new = []
    for ref, (nick, name), (dx, dy), rot, val, nets, back in right_parts():
        new.append(place(b, ref, nick, name, (CX + dx, CY + dy), rot, val, nets, back))
        if ref == 'J4':
            zif_map = assign_zif_nets(b, new[-1])
    u3 = next(f for f in new if f.GetReference() == 'U3')
    print('  decoupling (all top side):')
    new += place_decaps(b, u3)
    for tgt, item in RING_EXTRAS:
        t = u3 if tgt == 'U3' else next(f for f in b.GetFootprints() if f.GetReference() == tgt)
        new += place_near(b, t, [item])
    print('  SWD test pads:')
    new += place_near(b, u3, SWD_PADS)
    ax = mirror_axis()
    for ref, (nick, name), xy, rot, val, nets in host_usb_parts(ax):
        new.append(place(b, ref, nick, name, xy, rot, val, nets))
    # 3.3 V LDO where the host 5 V comes in, at F1: +5V then only has to go
    # on to J3 for the left half, and the ring gets 3.3 V alone
    fps = {f.GetReference(): f for f in b.GetFootprints()}
    floor = outline.buffer(-0.5).difference(TOWER.buffer(0.5))
    print('  USB ESD, under J1:')
    new += place_near(b, fps['J1'], USB_ESD, floor=floor, reach=12.0)
    print('  reverse-current Schottky, at F1:')
    new += place_near(b, fps['F1'], VBUS_DIODE, floor=floor, reach=12.0)
    print('  right LDO, at the Schottky:')
    new += place_near(b, new[-1], RIGHT_LDO, floor=floor, reach=12.0)
    new += place_near(b, new[-2], RIGHT_LDO_OUT, floor=floor)
    spot = free_spot(b, outline)
    if spot is None:
        raise SystemExit('no reset candidate is free -- add one to RESET_CANDIDATES')
    new.append(place(b, 'SW1', 'Weteor', 'Micro_Push_Button_3x6x2.5mm', spot[:2], spot[2],
                     'RESET', {'1': 'GND', '2': 'RUN'}))
    for x, y in LUGS:
        new.append(place(b, f'H{len([f for f in new if f.GetReference().startswith("H")]) + 1}',
                         'MountingHole', 'MountingHole_3.2mm_M3', (x, y), 0, 'M3'))

    # tower wall: no footprints (tracks are fine under printed plastic)
    zone(b, TOWER_WALL, pcbnew.F_Cu, rule_area=True, name='tower wall')
    outline_on(b, TOWER, pcbnew.Dwgs_User)
    outline_on(b, Point(CX, CY).buffer(R_LEDGE, quad_segs=96), pcbnew.Dwgs_User)

    stats = clean_tracks(b, new, keepout=Point(CX, CY).buffer(R_LEDGE))
    for layer in (pcbnew.F_Cu, pcbnew.B_Cu):
        zone(b, outline, layer, 'GND')
    return outline, new, stats, spot, zif_map


# =============================================================================
# LEFT: PCA9555 + LDO in the ATmega's place
# =============================================================================
LEFT_REMOVE = ['U1', 'Y1', 'C1', 'C2', 'C4', 'C5', 'C6', 'C7', 'C8', 'C9',
               'R1', 'R2', 'R3', 'R4', 'R6', 'R7', 'R8', 'R9', 'J1', 'F1', 'SW1']
U1_AT = (89.659, 83.621)


def left_parts():
    c = lambda a, b: {'1': a, '2': b}
    x, y = U1_AT
    # Same port wiring as the stock right-half U2 (cols IO0_0-4, rows IO1_0-3,
    # A0-A2 low -> 0x20), so matrix.c only changes which side it is on.
    pca = {'1': '', '2': 'GND', '3': 'GND', '21': 'GND', '12': 'GND', '24': '+3V3',
           '22': 'I2C_SCL', '23': 'I2C_SDA',
           '4': '/Col_L0', '5': '/Col_L1', '6': '/Col_L2', '7': '/Col_L3', '8': '/Col_L4',
           '13': '/Row_L0', '14': '/Row_L1', '15': '/Row_L2', '16': '/Row_L3'}
    return [

    ]


# PCA9555 has to run at 3.3 V: at 5 V its VIH (0.7 VDD = 3.5 V) is above
# what the RP2040 drives. The link still carries 5 V (a stray host cable in
# J2 is then harmless) and this LDO drops it locally -- placed right where
# the 5 V arrives, at J2's VBUS pins, so the long run to U2 is 3.3 V.
J2_VBUS = ('A4', 'A9', 'B4', 'B9')
LEFT_LDO = [
    ('U6', ('Package_TO_SOT_SMD', 'SOT-23-5'), 'AP2112K-3.3',
     {'1': '+5V', '2': 'GND', '3': '+5V', '5': '+3V3'}, J2_VBUS),     # pad 1 = VIN
    ('C26', C0805, '1u', {'1': '+5V', '2': 'GND'}, J2_VBUS),
]
LEFT_LDO_OUT = [('C27', C0805, '10u', {'1': '+3V3', '2': 'GND'}, ('5',))]   # at U6 VOUT
# Regulator caps, both halves:
#   input  1u 0805 (25 V) -- the AP2112 needs >= 1 uF. Kept small on purpose:
#          USB allows at most 10 uF directly on VBUS at plug-in (inrush), and
#          both input caps sit on 5 V before a regulator (the left one via
#          the link), so 2 x 10u would be 20 uF. 0805 so derating at 5 V
#          still leaves the regulator its minimum.
#   output 10u 0805 -- behind the regulator, so it doesn't count toward the
#          VBUS limit; holds the 3.3 V rail steady.
# (The RP2040 guide's 10u in/out is for its NCP1117, which needs 10 uF.)


def left_puck(b):
    """Stock left half has a 3-hole tenting puck: the 4th hole was left out
    where the ATmega sat. Restore it -- the 4-hole pattern is symmetric under
    a quarter turn, so the right's footprint at -5.5 deg is its mirror."""
    old = next(f for f in b.GetFootprints() if 'Tenting_Puck_3hole' in f.GetFPID().GetLibItemName().wx_str())
    x, y = pos(old)
    rot = old.GetOrientationDegrees()
    b.Delete(old)
    fp = place(b, 'REF**', 'Weteor', 'Tenting_Puck4Hole', (x, y), rot, 'Tenting_Puck4Hole')
    return fp


def nearest_free(b, item, start, rots=(-55, 35, 125, -145, 0, 90), step=0.25, reach=15.0, floor=None):
    """Place a part at the free spot nearest `start` (any of `rots`)."""
    from shapely.prepared import prep
    ref, fpn, val, nets = item
    taken = prep(unary_union([body(fp) for fp in b.GetFootprints()
                              if not fp.IsFlipped() and not fp.GetReference().startswith('REF')]
                             + [pad_shape(q, 0.5) for fp in b.GetFootprints()
                                if fp.GetReference().startswith('REF') for q in fp.Pads()]))
    fl = prep(floor) if floor is not None else None
    fp = pcbnew.FootprintLoad(lib(fpn[0]), fpn[1]); _KEEP.append(fp)
    from shapely.affinity import rotate as srot
    g0 = hull(fp)
    best = None
    n = int(reach / step)
    for rot in rots:
        g = srot(g0, -rot, origin=(0, 0)).buffer(0.05)
        for i in range(-n, n + 1):
            for j in range(-n, n + 1):
                d = math.hypot(i * step, j * step)
                if best and d >= best[0]:
                    continue
                q = translate(g, start[0] + i * step, start[1] + j * step)
                if (fl is None or fl.contains(q)) and not taken.intersects(q):
                    best = (d, start[0] + i * step, start[1] + j * step, rot)
    if best is None:
        raise SystemExit(f'no room for {ref} near {start}')
    d, x, y, rot = best
    print(f'    {ref:4} {val:9} moved {d:.2f} mm from ({start[0]:.1f}, {start[1]:.1f}), rot {rot}')
    return place(b, ref, fpn[0], fpn[1], (x, y), rot, val, nets)


PCA_NETS = {'1': '', '2': 'GND', '3': 'GND', '21': 'GND', '12': 'GND', '24': '+3V3',
            '22': 'I2C_SCL', '23': 'I2C_SDA',
            '4': '/Col_L0', '5': '/Col_L1', '6': '/Col_L2', '7': '/Col_L3', '8': '/Col_L4',
            '13': '/Row_L0', '14': '/Row_L1', '15': '/Row_L2', '16': '/Row_L3'}


def build_left(b):
    outline = left_outline()
    rename_nets(b, {'/I2C_SDA_L': 'I2C_SDA', '/I2C_SCL_L': 'I2C_SCL'})
    edge_cuts(b, outline)
    new = [place(b, ref, nick, name, xy, rot, val, nets)
           for ref, (nick, name), xy, rot, val, nets in left_parts()]
    floor = outline.buffer(-0.5)
    new.append(left_puck(b))     # its new 4th hole clears old tracks too
    # PCA9555 (same port wiring as the stock right-half U2: cols IO0_0-4,
    # rows IO1_0-3, A0-A2 low -> 0x20), as near the ATmega's old spot as the
    # restored 4th puck hole allows; its decoupling at its VDD pin
    print('  expander:')
    u2 = nearest_free(b, ('U2', ('Package_SO', 'TSSOP-24_4.4x7.8mm_P0.65mm'), 'PCA9555PW', PCA_NETS),
                      U1_AT, floor=floor)
    new.append(u2)
    new += place_near(b, u2, [('C3', C0402, '100n', {'1': '+3V3', '2': 'GND'}, ('24',))], floor=floor)
    fps = {f.GetReference(): f for f in b.GetFootprints()}
    print('  left LDO, at J2:')
    new += place_near(b, fps['J2'], LEFT_LDO, floor=floor, reach=12.0)
    new += place_near(b, new[-2], LEFT_LDO_OUT, floor=floor)
    # J1/F1/R1/R2 leave GND/+5V stubs behind in the top-left corner
    stats = clean_tracks(b, new, keepout=box(40.0, 20.0, 62.0, 39.5))
    for layer in (pcbnew.F_Cu, pcbnew.B_Cu):
        zone(b, outline, layer, 'GND')
    return outline, new, stats


def build():
    """Both halves on one board, saved as the project PCB."""
    b = base_board()
    remove_refs(b, RIGHT_REMOVE + LEFT_REMOVE)
    right = build_right(b)
    left = build_left(b)
    prefix_nets(b)
    os.makedirs(PROJECT, exist_ok=True)
    pcbnew.SaveBoard(OUT, b)
    return b, right, left


# =============================================================================
# The J1 group overlaps the neighbouring Choc courtyards by up to ~2.8 mm2 on
# the stock left board too (F1/R1/R2/R7 vs SW5, F1/R6 vs SW11): the Choc
# courtyard is generous and these parts sit between the switch pins. Mirrored
# over, the same overlaps reappear against SW2/SW8 -- inherited, not new.
INHERITED = {('F1', 'SW2'), ('F1', 'SW8'), ('R1', 'SW2'), ('R2', 'SW2'),
             ('R10', 'SW2'), ('R10', 'SW8'), ('R11', 'SW2')}


def check(b, outline, new, disc=None):
    """Courtyard overlaps among new parts and against existing ones; parts
    outside the board; parts outside the ring floor."""
    problems = []
    all_fp = list(b.GetFootprints())
    hulls = {fp.GetReference(): (hull(fp) if not fp.GetReference().startswith('REF')
                                 else unary_union([pad_shape(p, 0.3) for p in fp.Pads()]),
                                 fp.IsFlipped()) for fp in all_fp}
    # switches: judge overlaps against the housing, not the keycap courtyard
    chocs = {fp.GetReference(): body(fp, 0) for fp in all_fp if is_choc(fp)}
    for fp in new:
        r = fp.GetReference()
        if r.startswith('REF'):
            continue            # the puck: stock geometry, holes already cleared of tracks
        g, back = hulls[r]
        if not outline.buffer(0.01).contains(g) and not r.startswith('J1'):
            problems.append(f'{r} crosses the board edge')
        if disc is not None and g.centroid.distance(Point(CX, CY)) < R_LEDGE and \
                not Point(CX, CY).buffer(R_PARTS).contains(g):
            problems.append(f'{r} pokes into the tower wall')
        for other in all_fp:
            o = other.GetReference()
            if o == r or o.startswith('REF'):
                continue
            og, oback = hulls[o]
            if (r, o) in INHERITED:
                continue
            if chocs.get(o) is not None:
                og = chocs[o]
            if oback == back and g.intersection(og).area > 0.02 and (o, r) not in [
                    tuple(p.split(' x ')) for p in problems if ' x ' in p]:
                problems.append(f'{r} x {o}')
    return sorted(set(problems))


if __name__ == '__main__':
    print(f'layout {LAYOUT!r}, pad centre ({CX}, {CY}), ring floor r {R_LEDGE:.2f}')
    b, (outline, new, stats, spot, zif_map), (l_outline, l_new, l_stats) = build()
    print(f'\n-> {os.path.relpath(OUT, ROOT)}')
    print(f'RIGHT outline bounds {tuple(round(v, 1) for v in outline.bounds)}, {outline.area:.0f} mm2')
    print(f'  placed {len(new)} parts; reset SW1 at {spot}')
    print(f'  tracks removed: {stats}')
    zx, zy, run, zm = ffc_zif()
    print(f'  Cirque FFC {FFC_LEN:.0f} mm: connector at {mc.CONN_CLOCK:.0f} deg, mouth {zm:.2f} mm up, '
          f'run {run:.1f} mm, J4 at pad-centre ({zx:+.1f}, {zy:+.1f}) rot {ZIF_ROT:g}')
    print('  J4 pads:', ', '.join(f'{k}={v or "nc"}' for k, v in
                                   sorted(zif_map.items(), key=lambda kv: int(kv[0]))))
    for p in check(b, outline, new, disc=True):
        print('  !', p)
    print(f'LEFT outline bounds {tuple(round(v, 1) for v in l_outline.bounds)}, {l_outline.area:.0f} mm2')
    print(f'  placed {len(l_new)} parts; tracks removed: {l_stats}')
    for p in check(b, l_outline, l_new):
        print('  !', p)
