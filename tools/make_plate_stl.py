#!/usr/bin/env python3
"""Printable plate with the Cirque bezel integrated, as one part.

The 3w6 is a plate/midplate/PCB sandwich, but printed there is no reason for
the bezel to be a separate piece: the plate is 1.2 mm generally and simply
grows a local boss down to the PCB at the pad, carrying the module pocket,
the three notch pegs and the retaining lip.

    z = 0.0   PCB top            module sits here
    z = 1.6   module top         lip starts
    z = 2.4   lip top
    z = 2.0   plate underside    (midplate thickness)
    z = 3.2   plate top

Run inside nix-shell (needs shapely).
"""
import os, re, math, importlib.util
from shapely.geometry import Point, box, Polygon
from shapely.ops import unary_union
from shapely.affinity import rotate, translate

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, name + '.py'))
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m

os.environ.setdefault('CIRQUE_PLATE_MODE', 'none')
LAYOUT = _load('layouts').apply()    # CIRQUE_LAYOUT=inboard|below
mp = _load('make_right_plate')
mc = _load('make_carrier')

# One part sitting straight on the PCB -- no midplate. 2.2 mm is the Choc
# lip-to-PCB distance, corroborated by Plate_Hole.kicad_mod placing the switch
# model at (offset (xyz 0 0 -2.2)).
#
# A 2.2 mm plate is too thick for Choc clips on its own, so the switch cutouts
# are stepped: 13.9 mm for the top CLIP_T, then relieved wider below, giving
# the clips a 1.3 mm ledge to latch on while the part stays 2.2 mm.
STACK_T = float(os.environ.get('CIRQUE_STACK_T', '2.20'))
# The clip teeth run from the BOTTOM of the switch up by TEETH_H, so the
# relief is the lower part of the cutout and the solid plate is what remains
# above it. (I originally had this inverted -- narrow section on top.)
TEETH_H = float(os.environ.get('CIRQUE_TEETH_H', '1.30'))
RELIEF = 15.40 / 2           # widened switch cutout where the teeth splay
COMP_CLR = 0.30              # extra around component reliefs

# Tower. With the pad hand-wired (jumper wires, no connector and no FFC) the
# module no longer has to sit down at the PCB, so it rides on a tower level
# with the keycaps instead of in a well.
#   Choc flange 2.20 + stem 5.70 = stem top 7.90 above the PCB (drawing
#   CPG135001D01), plus ~1.6 mm of keycap -> ~9.5 mm.
TOWER_H = float(os.environ.get('CIRQUE_TOWER_H', '9.50'))
TOWER_WALL = 2.00
LEDGE_W = 1.20               # the module rests on this
WIRE_SLOT = 6.0              # gap in the tower wall for the jumper wires
SWITCH = 13.90 / 2


def switch_cutouts():
    src = open(mp.SRC).read()
    outs = []
    for m in re.finditer(r'\(module (\S+) \(layer \S+\) \(tedit [^)]*\)(?: \(tstamp [^)]*\))?\s*\n\s*\(at ([-\d.]+) ([-\d.]+)(?: ([-\d.]+))?\)', src):
        if 'Plate_Hole' not in m.group(1):
            continue
        x, y = float(m.group(2)), float(m.group(3))
        rot = float(m.group(4) or 0)
        if x < mp.HALF_X:
            continue
        if any(math.hypot(x - dx, y - dy) < 1.5 for dx, dy in mp.DROP_HOLES):
            continue
        if not mp.KEEP_SW17 and math.hypot(x - 225.8, y - 94.15) < 1.0:
            continue            # SW17, the outer thumb, gives way to the pad
        # NOTE: -rot, not +rot. KiCad's displayed rotation is counterclockwise
        # while the file's y axis points down, so footprint-local geometry maps
        # to global by rotating -rot. Verified against kicad-cli's own
        # Edge.Cuts SVG export: SW25 (file -165) plots at 75 deg, SW33 (file
        # 126) at 54 deg -- both match -rot, not +rot.
        outs.append(translate(rotate(box(-SWITCH, -SWITCH, SWITCH, SWITCH), -rot,
                                     origin=(0, 0)), x, y))
    return outs


def component_reliefs():
    """Pockets in the underside so the plate can sit on the PCB.

    With no midplate the plate lands on the board, so anything tall needs
    local relief: the TSSOP-24 is 1.20 mm and the mid-mount USB-C stands
    proud, against a 2.20 mm plate.
    """
    src = open(pcb_path()).read()
    out = []
    def blk_end(t, a):
        d, i = 0, a
        while True:
            if t[i] == '(': d += 1
            elif t[i] == ')':
                d -= 1
                if d == 0: return i + 1
            i += 1
    for m in re.finditer(r'\n\s*\(footprint "([^"]+)"', src):   # KiCad 8+ indents with tabs
        a = m.start(); b = blk_end(src, src.index('(', a)); blk = src[a:b]
        # KiCad 6 writes (fp_text reference "U2" ...); KiCad 8+ writes
        # (property "Reference" "U2" ...) -- the RP2040 board is saved by 10.
        r = re.search(r'fp_text reference "([^"]+)"|\(property "Reference" "([^"]+)"', blk)
        at = re.search(r'\(at ([-\d.]+) ([-\d.]+)(?: ([-\d.]+))?\)', blk)
        if not r or not at or re.search(r'(?i)choc|trackball|breakaway|logo|tenting|mountinghole', m.group(1)):
            continue
        ox, oy, rot = float(at.group(1)), float(at.group(2)), float(at.group(3) or 0)
        pts = [(float(x), float(y)) for x, y in
               re.findall(r'\((?:start|end|xy) ([-\d.]+) ([-\d.]+)\)', blk)][:200]
        if not pts:
            continue
        th = math.radians(-rot)          # local -> global is -rot (see switch_cutouts)
        g = [(ox + px*math.cos(th) - py*math.sin(th), oy + px*math.sin(th) + py*math.cos(th))
             for px, py in pts]
        xs = [q[0] for q in g]; ys = [q[1] for q in g]
        out.append(box(min(xs), min(ys), max(xs), max(ys)).buffer(COMP_CLR))
    return unary_union(out) if out else None


RING_CLR = 0.60              # clearance between plate and tower
PLATE_WEB = 3.00             # plate material following the tower profile
JOIN_R = float(os.environ.get('CIRQUE_JOIN_R', '10.0'))
                             # closing radius that blends the tower lobe into
                             # the main plate, filling the notches between them
SLIVER_R = 0.30              # opening radius to remove union slivers


def build():
    """Plate only. The tower is a separate part that snaps to the PCB, so the
    plate carries no lobe and no flange -- it is the stock right-half outline
    with a bite taken out of its inner edge to clear the ring."""
    outline = plate_outline()
    cuts = switch_cutouts()
    switches = unary_union(cuts)
    relief = unary_union([g.buffer(RELIEF - SWITCH) for g in cuts])
    comps = component_reliefs()

    lower = outline.difference(relief)
    if comps is not None:
        lower = lower.difference(comps)
    holes = access_holes()
    if holes is not None:
        lower = lower.difference(holes)
        outline = outline.difference(holes)
    return mc.stack([(lower, 0.0, TEETH_H),
                     (outline.difference(switches), TEETH_H, STACK_T)]), outline


# Holes right through the plate, for parts that have to be reached from above
# (the reset button). Footprint names are matched against the PCB that
# component_reliefs() reads.
ACCESS_FOOTPRINTS = ('Micro_Push_Button',)
ACCESS_HOLE = (4.0, 7.0)     # 3 x 6 mm button body + 0.5 mm each side


def pcb_path():
    """The PCB the plate is relieved against: the RP2040 project board once it
    exists (tools/make_rp2040_pcbs.py; both halves, the left half's parts fall
    outside this plate and do nothing), else the older ATmega-era one."""
    for rel in (os.environ.get('CIRQUE_PCB'), 'pcb/rp2040/3W6_RP2040.kicad_pcb',
                'pcb/3w6/3W6_Right_Cirque.kicad_pcb'):
        if rel and os.path.exists(os.path.join(ROOT, rel)):
            return os.path.join(ROOT, rel)


def access_holes():
    s = open(pcb_path()).read()
    out = []
    for m in re.finditer(r'\n\s*\(footprint "([^"]+)"', s):
        if not any(k in m.group(1) for k in ACCESS_FOOTPRINTS):
            continue
        at = re.search(r'\(at ([-\d.]+) ([-\d.]+)(?: ([-\d.]+))?\)', s[m.end():m.end() + 2000])
        x, y, rot = float(at.group(1)), float(at.group(2)), float(at.group(3) or 0)
        w, h = ACCESS_HOLE
        # the button's long axis is its local x (pads at +/-3.8)
        out.append(translate(rotate(box(-h / 2, -w / 2, h / 2, w / 2), -rot, origin=(0, 0)), x, y))
    return unary_union(out) if out else None


# Host USB on the right (RP2040 conversion): the plate takes the left half's
# J1 corner too. CIRQUE_HOST_USB=left gives the stock right-half outline.
HOST_USB_RIGHT = os.environ.get('CIRQUE_HOST_USB', 'right') == 'right'


def plate_outline():
    outline = mp.right_half_material()
    if HOST_USB_RIGHT:
        outline = outline.union(mp.j1_corner()).buffer(0.01).buffer(-0.01)
    cx, cy = mp.CENTRE
    # The plate follows the tower profile (ring + the three insert lugs) with a
    # web, and is cut away inside it so the tower passes through. Previously it
    # just stopped at the stock edge, leaving the tower hanging off the board.
    prof = translate(mc.tower_profile(), cx, cy)
    opening = prof.buffer(RING_CLR)
    # Meet the carrier only on the near side. The carrier is screwed to the
    # PCB, so the plate does not need to surround it -- it just needs to reach
    # across and hug the carrier where they face each other. A closing of
    # (plate + carrier) fills exactly the concave space between them; the far
    # side of the carrier is convex, so nothing is added there.
    union = outline.union(opening)
    closed = union.buffer(JOIN_R, quad_segs=32).buffer(-JOIN_R, quad_segs=32)
    bridge = closed.difference(union)
    # Confine the fill to the carrier's neighbourhood. Unconfined, the same
    # closing also fills the breakaway-tab notches along the top and right
    # edges and scallops them (this regressed once already).
    r_local = max(math.hypot(x - cx, y - cy) for x, y in opening.exterior.coords) + JOIN_R
    bridge = bridge.intersection(Point(cx, cy).buffer(r_local, quad_segs=64))
    outline = outline.union(bridge).difference(opening)
    # the closing also fills small corners between the lugs and the ring on the
    # far side; those come out as islands detached from the plate -- drop them
    if outline.geom_type == 'MultiPolygon':
        outline = max(outline.geoms, key=lambda p: p.area)
    outline = outline.buffer(-SLIVER_R, quad_segs=16).buffer(SLIVER_R, quad_segs=16)
    if outline.geom_type == 'MultiPolygon':
        parts = sorted(outline.geoms, key=lambda p: -p.area)
        if len(parts) > 1 and parts[1].area > 20:
            raise SystemExit(f'ring clearance splits the plate: '
                             f'{[round(p.area,1) for p in parts]} mm2')
        outline = parts[0]
    return outline


if __name__ == '__main__':
    tris, outline = build()
    out = os.path.join(_load('layouts').out_dir(ROOT), 'plate_integrated.stl')
    print(f'  layout {LAYOUT!r}')
    n = mc.write_stl(out, tris, 'plate_with_bezel')
    zs = [v[2] for t in tris for v in t]
    xs = [v[0] for t in tris for v in t]
    ys = [v[1] for t in tris for v in t]
    print(f"  plate_integrated.stl  {n} tris  "
          f"{max(xs)-min(xs):.1f} x {max(ys)-min(ys):.1f} x {max(zs)-min(zs):.2f} mm")
    print(f"  single {STACK_T:.2f} mm plate on the PCB, no midplate")
    print(f"  switch cutouts relieved to {RELIEF*2:.2f} mm for the bottom "
          f"{TEETH_H:.2f} mm (teeth), 13.90 mm above z={TEETH_H:.2f}")
    print(f"  -> effective plate the teeth latch on: {STACK_T - TEETH_H:.2f} mm")
    print(f"  plate follows the tower profile with a {PLATE_WEB} mm web, "
          f"{RING_CLR} mm clearance")
    print(f"  plate area {outline.area:.0f} mm2, bounds "
          f"{tuple(round(v,1) for v in outline.bounds)}")
