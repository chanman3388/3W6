#!/usr/bin/env python3
"""Printable mocks: the Cirque carrier and a 1.5u Choc keycap.

Carrier: tower for a TM040040 (40.00 +/-0.13 mm, flats 39.40, 5.15 +/-0.20 mm
thick with its vertical non-ZIF connector; datasheet rev 1.2 p7), with three M3
heat-set lugs at LUG_ANGLES (16/136/256 degrees). Screws come up through the PCB into the inserts, so the inserts open
downward. Three rather than four because a circle is located by three points,
and three can be rotated clear of the tight bearings (0 deg = index column,
~73 deg = SW33, the 1.5u inner thumb).

Keycap: a 1.5u mock at the 3w6's own envelope (26.5 x 16.5 mm) so the clearance
to the carrier can be checked by hand rather than trusted from a drawing.

Run inside nix-shell (needs shapely).
"""
import math, os, sys
from shapely.geometry import Point, box
from shapely.affinity import translate
from shapely.ops import unary_union
from shapely import constrained_delaunay_triangles

import importlib.util as _ilu
_spec = _ilu.spec_from_file_location('layouts', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'layouts.py'))
layouts = _ilu.module_from_spec(_spec); _spec.loader.exec_module(layouts)
OUT = layouts.out_dir(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))

# --- Cirque TM040040 ---------------------------------------------------------
# All from the TM040040 drawing, datasheet rev 1.2 page 7 (Figure 2).
MODULE_DIA   = 40.00         # overall
MODULE_FLATS = 39.40         # across the two flats: the module is NOT a disc
MODULE_TOL   = 0.13          # +/-0.13 for two decimal places
MODULE_THICK = 5.15          # TOTAL THICKNESS +/-0.20  (not 5.61)
PCB_ADHESIVE = 0.99          # PCB + adhesive above
COMP_HEIGHT  = 4.10          # components below the PCB
SENSOR_DIA   = 38.00         # active area
# Alignment notches, Sensor Dimensions figure. The 35/25/30 callouts chain
# from the top centreline and sum to 90 deg (the 3 o'clock horizontal), so
# they are notches at 35 and 60 deg clockwise; 135 deg is the separate
# counterclockwise arc to the lower-left notch the 1.00 width points at.
NOTCH_ANGLES = (35.0, 60.0, 225.0)   # clockwise from top
NOTCH_W = 1.00               # dimensioned
NOTCH_D = 0.50               # depth NOT dimensioned -- estimated
KEEPOUT_DIA  = 36.01         # component keep-out, plus a 2.00 mm perimeter ring
POCKET_CLR   = 0.35          # per side
POCKET_DIA = MODULE_DIA + 2 * POCKET_CLR
# --- carrier -----------------------------------------------------------------
WALL = 1.5                   # 1.5 not 2.0: buys 0.5 mm where SW33 is tightest
R_BASE = MODULE_DIA / 2 + MODULE_TOL + WALL
R_SCREW, R_BOSS, PHI = 22.3, 3.2, 40.0
# Retention follows what people actually do: the three alignment notches
# locate it, and a shallow overhanging lip holds it in. No clamp ring.
MODULE_THICK_NOCONN = 1.60   # ESTIMATED: 0.99 PCB+adhesive plus the ASIC and
                             # passives, once the connector is desoldered.
                             # Measure yours -- the connector is ~4.1 of 5.15.
# Default: connector KEPT, module cabled to a ZIF on the RP2040 board with a
# 30 mm FFC (tools/make_rp2040_pcbs.py). CIRQUE_KEEP_CONNECTOR=0 for the older
# hand-wired build with the connector desoldered.
USE_CONNECTOR = os.environ.get('CIRQUE_KEEP_CONNECTOR', '1') not in ('', '0', 'no')
POCKET_DEPTH = MODULE_THICK if USE_CONNECTOR else MODULE_THICK_NOCONN
INSERT_DEPTH = 4.0
TOWER_H_RING = float(os.environ.get('CIRQUE_TOWER_H', '9.50'))
LIP_OVERHANG = 0.50          # inward from the module edge -> clears the 38.00 sensing area
LIP_H = 0.80
PEG_W, PEG_PROUD = 0.90, 0.45    # locating pegs into the 1.00 mm notches
# A 2.4 mm bezel cannot hold a 4 mm M3 insert, so the three bosses stand proud
# of the ring to full insert depth. They sit outside the pad, clear of the
# finger. Set CIRQUE_BOSS_H to override.
BOSS_H = float(os.environ.get('CIRQUE_BOSS_H', 0)) or max(
    INSERT_DEPTH + 0.8, POCKET_DEPTH + LIP_H)
LUG_FILLET = 5.0             # closing radius: blends the lugs into the rim.
                             # Never grows the outer envelope (verified 1-8 mm:
                             # max extent stays 25.50 mm), so reinforcement is
                             # free in clearance terms.
BORE_CHAMFER = 1.0           # bore opens out above the lip so the rim is not a wall
CHAMFER_STEPS = 6            # stepped to approximate a smooth taper
FLOOR = 1.0
CUP_H = POCKET_DEPTH + LIP_H
INSERT_DIA = 4.0                                 # M3 heat-set
CONN_W, CONN_L = 8.0, 13.0                       # connector relief in the floor (radial x tangential)
# Connector position. The user read it off the datasheet as 6 o'clock with
# the sensor face up (the p9 photo has it there, long side along the bottom
# edge). An earlier reading of the p7 Component View put it at 3/9 o'clock;
# that drawing and the photo disagree, and the user's reading wins.
# Distance from the centre is scaled from the drawing (body 13.7-17.4 mm out,
# 8.8 mm long): +/-1 mm. Pin 1 (user, from the module): seen from the CHIP
# side with the connector at 6 o'clock, pin 1 is on the left -- so from the
# sensor side, as it sits in the tower, it is the right-hand (+x) end.
CONN_CLOCK = float(os.environ.get('CIRQUE_CONN_CLOCK', '180'))   # deg clockwise from top
CONN_R = 15.6                            # slot centre from the pad centre
CONN_BODY_W, CONN_BODY_L = 3.7, 8.8      # radial x tangential
CONN_X = CONN_R * math.sin(math.radians(CONN_CLOCK))
CONN_Y = -CONN_R * math.cos(math.radians(CONN_CLOCK))
# unit vector along the connector (clockwise tangent) and which way pin 1 is
CONN_TANGENT = (math.cos(math.radians(CONN_CLOCK)), math.sin(math.radians(CONN_CLOCK)))
CONN_PIN1_SIGN = int(os.environ.get('CIRQUE_CONN_PIN1', '-1'))
                                         # -1: pin 1 at the counter-clockwise end,
                                         # i.e. the +x end at 6 o'clock (confirmed)
CONN_MATED_H = 4.10                      # Molex 78127 mated height (= COMP_HEIGHT)
RING_H, RING_INNER = 3.0, 38.0
SCREW_CLR = 3.4


def module_shape(extra=0.0):
    """Ø40.00 with flats top and bottom at +/-19.70 (39.40 across).

    The chord at y=19.70 on a 40 mm circle is 6.90 mm, which is exactly the
    width the drawing calls out -- so the flats are confirmed, and the module
    is keyed rather than free to rotate.
    """
    disc = Point(0, 0).buffer(MODULE_DIA / 2 + extra, quad_segs=96)
    band = box(-30, -MODULE_FLATS / 2 - extra, 30, MODULE_FLATS / 2 + extra)
    shape = disc.intersection(band)
    if extra == 0.0:
        r = MODULE_DIA / 2
        for a in NOTCH_ANGLES:
            th = math.radians(a)
            px, py = r * math.sin(th), -r * math.cos(th)
            shape = shape.difference(
                Point(px, py).buffer(NOTCH_W / 2, quad_segs=16)
                .union(Point(px * (1 + NOTCH_D / r), py * (1 + NOTCH_D / r))
                       .buffer(NOTCH_W / 2, quad_segs=16)))
    return shape


def bosses(cx=0.0, cy=0.0, r=R_BOSS):
    return [Point(cx + R_SCREW * math.cos(math.radians(PHI + k * 120)),
                  cy + R_SCREW * math.sin(math.radians(PHI + k * 120))).buffer(r, quad_segs=32)
            for k in range(3)]


def screw_points():
    return [(R_SCREW * math.cos(math.radians(PHI + k * 120)),
             R_SCREW * math.sin(math.radians(PHI + k * 120))) for k in range(3)]


def tris_of(poly):
    """Triangulate a polygon that may have holes.

    Constrained Delaunay respects the polygon boundary exactly, so cap edges
    coincide with wall edges. Plain Delaunay plus a centroid filter does not:
    it leaves unmatched boundary edges, which show up as a non-manifold mesh.
    """
    out = []
    for t in constrained_delaunay_triangles(poly).geoms:
        c = list(t.exterior.coords)[:3]
        if len(set(c)) == 3:
            out.append(c)
    return out


def _parts(g):
    """Differences can yield MultiPolygon; walls and caps need single rings."""
    if g.is_empty:
        return []
    return [g] if g.geom_type == 'Polygon' else [p for p in g.geoms if p.geom_type == 'Polygon']


def _cap(poly, z, up):
    tri = []
    for pp in _parts(poly):
        tri += _cap_one(pp, z, up)
    return tri


def _cap_one(poly, z, up):
    tri = []
    for t in tris_of(poly):
        a, b, c = t[0], t[1], t[2]
        if up:
            tri.append([(a[0], a[1], z), (b[0], b[1], z), (c[0], c[1], z)])
        else:
            tri.append([(a[0], a[1], z), (c[0], c[1], z), (b[0], b[1], z)])
    return tri


def _walls(poly, z0, z1):
    tri = []
    for pp in _parts(poly):
        tri += _walls_one(pp, z0, z1)
    return tri


def _walls_one(poly, z0, z1):
    tri = []
    for r in [poly.exterior] + list(poly.interiors):
        c = list(r.coords)
        for i in range(len(c) - 1):
            a, b = c[i], c[i + 1]
            tri.append([(a[0], a[1], z0), (b[0], b[1], z0), (b[0], b[1], z1)])
            tri.append([(a[0], a[1], z0), (b[0], b[1], z1), (a[0], a[1], z1)])
    return tri


def taper(poly_lo, poly_hi, z0, z1):
    """One conical surface between two rings, not a stack of steps.

    Stepped tapers print as stair-stepping with a little overhang at every
    level; a single sloped wall prints cleanly. Both rings must come from the
    same quad_segs so their vertices correspond.
    """
    tri = []
    a = list(poly_lo.exterior.coords)
    b = list(poly_hi.exterior.coords)
    if len(a) != len(b):
        raise SystemExit('taper rings must have matching vertex counts')
    for i in range(len(a) - 1):
        p0, p1 = a[i], a[i + 1]
        q0, q1 = b[i], b[i + 1]
        tri.append([(p0[0], p0[1], z0), (p1[0], p1[1], z0), (q1[0], q1[1], z1)])
        tri.append([(p0[0], p0[1], z0), (q1[0], q1[1], z1), (q0[0], q0[1], z1)])
    return tri


def stack(levels):
    """Watertight solid from [(polygon, z0, z1), ...] stacked in z.

    Stacking independent extrusions leaves both solids capping the shared
    plane, which is non-manifold wherever the cross-sections differ. Here each
    interface is capped only by the part that actually changes: the step that
    appears (facing down) and the step that disappears (facing up).
    """
    tri = []
    for i, (poly, z0, z1) in enumerate(levels):
        tri += _walls(poly, z0, z1)
    tri += _cap(levels[0][0], levels[0][1], up=False)
    tri += _cap(levels[-1][0], levels[-1][2], up=True)
    for (pa, _, za), (pb, _, _) in zip(levels, levels[1:]):
        shrink = pa.difference(pb)      # material that ends here
        grow = pb.difference(pa)        # material that starts here
        for g in _parts(shrink):
            tri += _cap(g, za, up=True)
        for g in _parts(grow):
            tri += _cap(g, za, up=False)
    return tri


def write_stl(path, tris, name="mock"):
    # Geometry is built in KiCad's frame, where +y points DOWN the page. STL
    # is right-handed with +y up, so writing it raw mirrors every part (a
    # right-hand plate came out as a left-hand one). Flip y, and reverse the
    # vertex order so the normals still point outward.
    tris = [[(v[0], -v[1], v[2]) for v in reversed(t)] for t in tris]
    with open(path, 'w') as f:
        f.write(f"solid {name}\n")
        for t in tris:
            ux, uy, uz = (t[1][0]-t[0][0], t[1][1]-t[0][1], t[1][2]-t[0][2])
            vx, vy, vz = (t[2][0]-t[0][0], t[2][1]-t[0][1], t[2][2]-t[0][2])
            nx, ny, nz = uy*vz-uz*vy, uz*vx-ux*vz, ux*vy-uy*vx
            m = math.sqrt(nx*nx+ny*ny+nz*nz) or 1.0
            f.write(f"  facet normal {nx/m:.6e} {ny/m:.6e} {nz/m:.6e}\n    outer loop\n")
            for v in t:
                f.write(f"      vertex {v[0]:.6e} {v[1]:.6e} {v[2]:.6e}\n")
            f.write("    endloop\n  endfacet\n")
        f.write(f"endsolid {name}\n")
    return len(tris)


# Two-piece: the plate is one part, this ring is the other. The ring clamps
# itself to the PCB with three snap legs through small holes, so the plate
# needs no flange around it -- just a clearance hole.
LUG_ANGLES  = tuple(float(a) for a in os.environ.get(
    'CIRQUE_LUG_ANGLES').split(','))   # deg clockwise from top
# set per layout in layouts.py; re-solve for any new centre.
LUG_R       = 3.00           # M3 insert 4.0 + 1.0 wall
LUG_INSET   = 1.00           # lug centre sits this far outside the ring wall
INSERT_D    = 4.00
INSERT_H    = 4.00
SNAP_N      = 3
SNAP_ANGLES = (60.0, 180.0, 300.0)   # clear of the notch pegs at 35/60/225
SNAP_HOLE   = 3.50           # hole in the PCB
SNAP_LEG    = 3.10           # leg shank, slip fit
SNAP_BARB   = 4.30           # barb catches under the PCB
PCB_T       = 1.60
TOWER_WALL2 = 2.00
PLATE_T     = 1.20           # 3w6 plate
MIDPLATE_T  = 2.00           # spacer between plate and PCB
R_BODY      = MODULE_DIA / 2 + MODULE_TOL + WALL
FLANGE_W    = 1.50           # flange overhangs the plate opening by this much
FLANGE_T    = 0.80
BODY_CLR    = 0.25           # slip fit into the plate / midplate opening


def tower_profile():
    """Ring plus the three insert lugs -- the shape the plate has to follow."""
    r_out = MODULE_DIA / 2 + POCKET_CLR + TOWER_WALL2
    ring = Point(0, 0).buffer(r_out, quad_segs=96)
    lugs = []
    for a_deg in LUG_ANGLES:
        th = math.radians(a_deg)
        rr = r_out + LUG_INSET
        lugs.append(Point(rr * math.sin(th), -rr * math.cos(th)).buffer(LUG_R, quad_segs=32))
    merged = unary_union([ring] + lugs)
    # fillet the lug/ring junction; a closing never grows the outer envelope
    return merged.buffer(3.0, quad_segs=32).buffer(-3.0, quad_segs=32)


def lug_centres():
    r_out = MODULE_DIA / 2 + POCKET_CLR + TOWER_WALL2
    return [((r_out + LUG_INSET) * math.sin(math.radians(a)),
             -(r_out + LUG_INSET) * math.cos(math.radians(a))) for a in LUG_ANGLES]


TOWER_SEAT = PCB_ADHESIVE        # 0.99: module top flush with the tower top


def carrier_tower():
    """Tower ring with three heat-set insert lugs.

    Screws come up from under the PCB into M3 inserts in the lugs; the inserts
    open downward. The module drops in from above onto a ledge, located by the
    three pegs in its alignment notches.
    """
    r_in = MODULE_DIA / 2 + POCKET_CLR
    outer = tower_profile()
    bore = Point(0, 0).buffer(r_in, quad_segs=96)
    ledge = Point(0, 0).buffer(r_in - 1.2, quad_segs=96)
    pegs = []
    for a_deg in NOTCH_ANGLES:
        th = math.radians(a_deg)
        rr = MODULE_DIA / 2 - PEG_PROUD + POCKET_CLR
        pegs.append(Point(rr * math.sin(th), -rr * math.cos(th)).buffer(PEG_W / 2, quad_segs=16))
    bore_keyed = bore.difference(unary_union(pegs))
    # jumper-wire slot: only needed when the connector is desoldered
    slot = (box(-3.0, -(r_in + TOWER_WALL2 + 2), 3.0, -r_in + 1)
            if not USE_CONNECTOR else Point(0, 0).buffer(0))
    ins = unary_union([Point(x, y).buffer(INSERT_D / 2, quad_segs=32) for x, y in lug_centres()])

    # The module's rim (the 2 mm component keep-out band) rests on the ledge
    # and its parts hang down into the hollow inside it, so the seat is the
    # PCB + adhesive, NOT the module's overall thickness. (This used
    # POCKET_DEPTH, which left the pad 0.61 mm low without the connector and
    # 4.16 mm low with it.)
    z_mod = TOWER_H_RING - TOWER_SEAT
    return stack([(outer.difference(ledge).difference(slot).difference(ins), 0.0, INSERT_H),
                  (outer.difference(ledge), INSERT_H, z_mod),
                  (outer.difference(bore_keyed), z_mod, TOWER_H_RING)])


def cirque_module():
    """Mock of the TM040040 itself.

    Sourced values (datasheet rev 1.2 text + the TM023023 spec, same family):
    Sourced (TM040040 datasheet rev 1.2, p7 and text):
      diameter        40.00 mm +/-0.13, flats 39.40 across
      overlay         39.80 mm flat black laminate, part 50-000069-20
      PCB + overlay    0.99 mm
      total thickness  5.15 mm +/-0.20 with all components
      connector       Molex 78127-1128, 12-pin 0.5 mm, vertical non-ZIF
      notches         35/60/225 deg CW from top, 1.00 wide (see NOTCH_ANGLES)

    ASSUMED (not dimensioned on the drawing):
      - connector body size and exact position (CONN_* below)
      - notch depth (NOTCH_D)
    """
    body = module_shape()
    overlay = module_shape().intersection(Point(0, 0).buffer(39.80 / 2, quad_segs=96))
    # built radial-along-x (as at 3 o'clock), then turned to its clock
    # position; with +y down, shapely's positive angle reads clockwise
    from shapely.affinity import rotate as _rot
    conn = translate(_rot(box(-CONN_BODY_W / 2, -CONN_BODY_L / 2, CONN_BODY_W / 2, CONN_BODY_L / 2),
                          CONN_CLOCK - 90, origin=(0, 0)), CONN_X, CONN_Y)
    return stack([(conn, 0.0, COMP_HEIGHT),
                  (body, COMP_HEIGHT, COMP_HEIGHT + PCB_ADHESIVE - 0.1),
                  (overlay, COMP_HEIGHT + PCB_ADHESIVE - 0.1, COMP_HEIGHT + PCB_ADHESIVE)])


def keycap_15u():
    """3w6's own 1.5u envelope, with a Choc stem socket so it sits on a switch."""
    top = box(-13.25, -8.25, 13.25, 8.25).buffer(-1.0).buffer(1.0, quad_segs=16)
    rails = unary_union([box(-2.85-0.63, -1.5, -2.85+0.63, 1.5),
                         box(2.85-0.63, -1.5, 2.85+0.63, 1.5)])
    return stack([(top.difference(rails), 0.0, 1.2),   # stem socket
                  (top, 1.2, 3.0)])


if __name__ == '__main__':
    os.makedirs(OUT, exist_ok=True)
    jobs = [("carrier_tower.stl", carrier_tower(), "tower ring, snaps to PCB"),
            ("keycap_1_5u.stl", keycap_15u(), "1.5u choc cap mock"),
            ("cirque_40mm.stl", cirque_module(), "TM040040 module mock")]
    for fn, tris, label in jobs:
        n = write_stl(os.path.join(OUT, fn), tris, label.replace(' ', '_'))
        zs = [v[2] for t in tris for v in t]
        xs = [v[0] for t in tris for v in t]
        ys = [v[1] for t in tris for v in t]
        print(f"  {fn:22} {n:5d} tris  "
              f"{max(xs)-min(xs):5.1f} x {max(ys)-min(ys):5.1f} x {max(zs)-min(zs):5.2f} mm   {label}")
    print(f"\n  carrier: wall {WALL} mm, base r {R_BASE:.2f}, bosses r{R_BOSS} @ "
          f"{[int((PHI+k*120)%360) for k in range(3)]} deg on a {R_SCREW} mm circle")
    print(f"  pocket keyed to the module (40.00 x 39.40 + {POCKET_CLR} clr), "
          f"{POCKET_DEPTH:.2f} mm deep")
    print(f"  lip {LIP_OVERHANG} mm overhang x {LIP_H} mm -> clear bore "
          f"{MODULE_DIA - 2*LIP_OVERHANG:.2f} mm vs {SENSOR_DIA} mm sensing area")
    print(f"  pegs {PEG_W} mm into the notches at {NOTCH_ANGLES} deg")
    print(f"  connector {'KEPT' if USE_CONNECTOR else 'DESOLDERED'}; tower seat {TOWER_SEAT:.2f} mm, "
          f"connector mouth {TOWER_H_RING - TOWER_SEAT - CONN_MATED_H:.2f} mm above the PCB"
          if USE_CONNECTOR else f"  connector DESOLDERED; tower seat {TOWER_SEAT:.2f} mm")
    print(f"  tower ring OD {2*(MODULE_DIA/2+POCKET_CLR+TOWER_WALL2):.2f} mm, "
          f"height {TOWER_H_RING:.2f} mm, no flange")
    _tp = tower_profile()
    _r = max(math.hypot(x, y) for x, y in _tp.exterior.coords)
    print(f"  3 insert lugs at {LUG_ANGLES} deg, M3 {INSERT_D} x {INSERT_H} mm opening down")
    print(f"  profile max radius {_r:.2f} mm (ring alone would be "
          f"{MODULE_DIA/2+POCKET_CLR+TOWER_WALL2:.2f})")

