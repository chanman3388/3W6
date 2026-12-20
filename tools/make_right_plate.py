#!/usr/bin/env python3
"""Generate a standalone right-hand plate carrying the Cirque pocket.

The stock 3W6_Plate.kicad_pcb is a panel: both half-plates held in a frame by
breakaway tabs, all one connected piece of material. A 40 mm pad needs the
right thumb lobe to grow past where the frame currently sits, so the right
half is lifted out of the panel and emitted as its own board. Re-panelise
later -- that is a fab concern, not a design one.

Run with tools/env.sh sourced (needs shapely).
"""
import re, math, os, sys, importlib.util
from shapely.geometry import Polygon, Point, box
from shapely.ops import unary_union

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SRC  = os.path.join(ROOT, 'pcb/3w6/3W6_Plate.kicad_pcb')
DST  = os.environ.get('CIRQUE_OUT') or os.path.join(ROOT, 'pcb/3w6/3W6_Plate_Right_Cirque.kicad_pcb')

spec = importlib.util.spec_from_file_location("po", os.path.join(HERE, "plate_outline.py"))
po = importlib.util.module_from_spec(spec); spec.loader.exec_module(po)

# --- Cirque TM040040 -------------------------------------------------------
MODULE_DIA  = 40.00
MODULE_TOL  = 0.25
OPENING_DIA = 36.00          # bezel window; clears the whole reachable area
WEB         = 1.75           # plate material beyond the module rim
CENTRE      = (234.00, 108.90)

# Overridable so ergonomic variants can be generated without editing the file:
#   CIRQUE_CENTRE="215.31,105.96" CIRQUE_DROP="204.9,96.3" CIRQUE_OUT=... python3 tools/make_right_plate.py
if os.environ.get('CIRQUE_CENTRE'):
    CENTRE = tuple(float(v) for v in os.environ['CIRQUE_CENTRE'].split(','))
# extra switch positions to remove, as "x,y;x,y" in plate coordinates
DROP_HOLES = [tuple(float(v) for v in pair.split(','))
              for pair in os.environ.get('CIRQUE_DROP', '').split(';') if pair.strip()]
# SW17 is the stock trackball position. It only has to go if the pad sits on
# top of it; move the pad elsewhere and SW17 goes back to being a thumb key,
# which is the whole point of the Dilemma-style inboard placement.
KEEP_SW17 = os.environ.get('CIRQUE_KEEP_SW17', '') not in ('', '0', 'no', 'false')

# Dilemma trackpad mounting: 4 x M3 on a 31 x 32 mm rectangle centred on the
# pad, i.e. offsets (+/-15.5, +/-16.0), corners at r = 22.28 mm. The board has
# to reach past those, so the lobe radius is driven by the holes, not the
# module.
M3_OFFSETS  = [(-15.5, -16.0), (15.5, -16.0), (-15.5, 16.0), (15.5, 16.0)]
# The Dilemma-style carrier bolts to the PCB and passes up through the plate,
# so the plate wants a clearance opening around the 42 x 46 mm holder, not a
# 36 mm bezel window with its own screws.
# Round 3-boss carrier of our own rather than the Dilemma's 42 x 46 rectangle:
# a circle needs three points, and three bosses can be rotated away from the
# tight bearings (0 deg = index column, ~73 deg = SW33, the 1.5u inner thumb).
HOLDER_W, HOLDER_H = 42.0, 46.0          # Dilemma rectangle, kept for 'rect' mode
CARRIER_WALL  = 2.0
CARRIER_RBASE = 20.25 + CARRIER_WALL     # module worst case + wall
CARRIER_RSCREW = 22.3                    # screw circle (matches the Dilemma pattern)
CARRIER_RBOSS  = 3.2                     # boss outer radius, M3 heat-set insert
CARRIER_PHI    = 40.0                    # boss rotation, optimised
HOLDER_SHAPE = os.environ.get('CIRQUE_HOLDER_SHAPE', 'round')  # 'round' | 'rect' | 'tower'
TOWER_OUTER_R = 40.0 / 2 + 0.35 + 2.0   # module + clearance + tower wall
HOLDER_CLR = 0.4             # slip fit around the printed carrier
HOLDER_R   = 3.0             # corner radius
PLATE_MODE = os.environ.get('CIRQUE_PLATE_MODE', 'holder')   # 'holder' | 'bezel' | 'none'
LOBE_WEB   = 3.5             # board material around the carrier opening
LOBE_R     = 5.0             # lobe corner radius
M3_DIA      = 3.2            # clearance hole for M3
M3_WEB      = 1.5            # material beyond the hole
SLIVER      = 0.02           # opening radius used to clean union slivers
BLEND       = 7.0            # morphological closing radius; blends the lobe into the thumb lobe
SPLIT_ERODE = 2.5            # breaks the breakaway tabs
HALF_X      = 165.0          # anything left of this belongs to the other half


def right_half_material():
    return half_material((225.759, 94.071), right=True)


def j1_corner():
    """The left half's J1 corner, mirrored onto the right.

    With the host USB moved to the right half (RP2040 conversion), the right
    outer column has to grow up to where the left one is: its top edge sits at
    y=30.84 on the left but 38.34 on the right, over x in [42.38, 60.38]. The
    halves are exact mirrors about the midpoint of their outer edges.
    """
    from shapely.affinity import scale, translate
    left, right = left_half_material(), right_half_material()
    ax = (left.bounds[0] + right.bounds[2]) / 2
    piece = scale(left.intersection(box(40.0, 20.0, 60.38, 39.5)), -1, 1, origin=(ax, 0))
    # ...then raised J1_RAISE, level with the middle column's top edge
    # (y=26.345), so J1 sits on the top edge. The unraised copy fills in below.
    corner = piece.union(translate(piece, 0, -J1_RAISE))
    # The ring column (x 249.6..267.6, top y=29.34) is raised to the same
    # line, so ring, pinky and middle share one straight top edge. The fill
    # starts inside the middle column (whose top it meets flush) and ends
    # inside the pinky corner, covering both their rounded corners.
    ring = box(248.0, TOP_Y, 268.5, 30.5)
    # The mirrored piece carries a sliver of the left's next column, which
    # the raise lifts 0.46 mm above the line (a bump at x~267.7): clip to it.
    return corner.union(ring).buffer(0.05).buffer(-0.05).intersection(box(0, TOP_Y, 400, 400))


# Right half, RP2040 conversion: the top edge over the ring and pinky columns
# is raised to the middle column's (y=26.345). J1's corner is the stock left
# one mirrored and raised by this much (left outer column top 30.845 -> 26.345).
TOP_Y = 26.345
J1_RAISE = 30.845 - TOP_Y


def left_half_material():
    # SW21, the left outer thumb (mirror of SW17 about x = 163.859)
    return half_material((101.959, 94.121), right=False)


def half_material(seed, right=True):
    """Lift one half-plate out of the panel: the piece containing `seed`."""
    loops = po.read_loops(SRC)
    polys = [Polygon(L).buffer(0) for L in loops]
    material = polys[1].difference(unary_union([p for i, p in enumerate(polys) if i != 1]))
    core = material.buffer(-SPLIT_ERODE)
    parts = list(core.geoms) if core.geom_type == 'MultiPolygon' else [core]
    seed = Point(*seed)
    hit = [p for p in parts if p.contains(seed)]
    if len(hit) != 1:
        raise SystemExit(f'expected exactly 1 eroded piece containing {seed}, got {len(hit)}')
    grown = material.intersection(hit[0].buffer(SPLIT_ERODE + 0.5))
    parts = list(grown.geoms) if grown.geom_type == 'MultiPolygon' else [grown]
    half = max((p for p in parts if p.contains(seed)), key=lambda p: p.area)
    return strip_tab_stubs(half, right)


def strip_tab_stubs(poly, right=True):
    """Cut the breakaway-tab stubs flush with the plate edge.

    The stock plate is a panel and each kbd:Breakaway_Tabs is a 5 mm-wide
    bridge from the plate to the frame. Lifting the right half out leaves the
    plate-side end of each bridge as a stub. The plate edge either side of a
    tab is a straight horizontal line (y=29.34 on top, y=90.34 at the bottom),
    so the stub is cut flush along that line rather than rounded off -- an
    opening only softened them into bumps.
    """
    src = open(SRC).read()
    tabs = [(float(m.group(1)), float(m.group(2))) for m in re.finditer(
        r'\(module kbd:Breakaway_Tabs[^\n]*\n\s*\(at ([-\d.]+) ([-\d.]+)', src)]
    hlines = [(float(a), float(b), float(c), float(d)) for a, b, c, d in re.findall(
        r'\(gr_line \(start ([-\d.]+) ([-\d.]+)\) \(end ([-\d.]+) ([-\d.]+)\) \(layer Edge\.Cuts\)', src)
        if abs(float(b) - float(d)) < 1e-6]
    cy = poly.centroid.y
    for tx, ty in tabs:
        if (tx < HALF_X) == right:
            continue
        # the plate edge: a horizontal line ending at one side of the bridge
        cands = [y1 for x1, y1, x2, y2 in hlines
                 if abs(y1 - ty) < 1.0 and min(abs(x1 - (tx - 2.5)), abs(x2 - (tx - 2.5)),
                                              abs(x1 - (tx + 2.5)), abs(x2 - (tx + 2.5))) < 0.2]
        if not cands:
            raise SystemExit(f'no plate edge found beside tab at ({tx},{ty})')
        # of the two parallel lines (plate edge, frame edge) take the one nearer the plate
        edge = max(cands) if ty < cy else min(cands)
        w = 2.7
        cut = box(tx - w, edge - 10, tx + w, edge) if ty < cy else box(tx - w, edge, tx + w, edge + 10)
        poly = poly.difference(cut)
    if poly.geom_type == 'MultiPolygon':
        poly = max(poly.geoms, key=lambda p: p.area)
    return poly


def build():
    right = right_half_material()
    cx, cy = CENTRE
    r_mod   = MODULE_DIA / 2 + MODULE_TOL
    import math as _m
    r_holes = max(_m.hypot(dx, dy) for dx, dy in M3_OFFSETS) + M3_DIA / 2 + M3_WEB
    r_out   = max(r_mod + WEB, r_holes)
    r_open  = OPENING_DIA / 2
    # The lobe must contain the 42 x 46 mm carrier, not just the 40 mm module:
    # a rectangle that size has a 31.7 mm corner radius, well outside a circle
    # sized to the module. Sizing the lobe to the module let the carrier
    # opening cut straight through it.
    if HOLDER_SHAPE == 'tower':
        # The tower carries the module, so the plate only needs a web around
        # the tower footprint -- not the old lug envelope.
        lobe = Point(cx, cy).buffer(TOWER_OUTER_R + LOBE_WEB, quad_segs=64)
    elif HOLDER_SHAPE == 'round':
        _b = Point(cx, cy).buffer(CARRIER_RBASE, quad_segs=48)
        _bo = [Point(cx + CARRIER_RSCREW * _m.cos(_m.radians(CARRIER_PHI + k * 120)),
                     cy + CARRIER_RSCREW * _m.sin(_m.radians(CARRIER_PHI + k * 120)))
               .buffer(CARRIER_RBOSS, quad_segs=24) for k in range(3)]
        lobe = unary_union([_b] + _bo).buffer(HOLDER_CLR + LOBE_WEB, quad_segs=32)
    else:
        lw = HOLDER_W / 2 + HOLDER_CLR + LOBE_WEB
        lh = HOLDER_H / 2 + HOLDER_CLR + LOBE_WEB
        lobe = (box(cx - lw, cy - lh, cx + lw, cy + lh)
                .buffer(-LOBE_R).buffer(LOBE_R, quad_segs=32))
    window  = Point(cx, cy).buffer(r_open, quad_segs=48)
    merged = right.union(lobe)
    # Morphological closing fills the concave notch where the circular lobe
    # meets the thumb lobe, so the join reads as one shape rather than a
    # lollipop stuck on the edge. Confine the added material to the pad
    # neighbourhood, otherwise it also fills the breakaway-tab notches along
    # the top and right edges and scallops them.
    closed = merged.buffer(BLEND, quad_segs=32).buffer(-BLEND, quad_segs=32)
    fill = closed.difference(merged).intersection(
        Point(cx, cy).buffer(r_out + 2.5 * BLEND, quad_segs=32))
    out = merged.union(fill)
    if PLATE_MODE == 'none':
        pass            # bezel is integrated into the plate in 3D, no 2D opening
    elif PLATE_MODE == 'holder':
        if HOLDER_SHAPE == 'round':
            base = Point(cx, cy).buffer(CARRIER_RBASE, quad_segs=48)
            bosses = [Point(cx + CARRIER_RSCREW * _m.cos(_m.radians(CARRIER_PHI + k * 120)),
                            cy + CARRIER_RSCREW * _m.sin(_m.radians(CARRIER_PHI + k * 120)))
                      .buffer(CARRIER_RBOSS, quad_segs=24) for k in range(3)]
            opening = unary_union([base] + bosses).buffer(HOLDER_CLR, quad_segs=24)
        else:
            hw, hh = HOLDER_W / 2 + HOLDER_CLR, HOLDER_H / 2 + HOLDER_CLR
            opening = (box(cx - hw, cy - hh, cx + hw, cy + hh)
                       .buffer(-HOLDER_R).buffer(HOLDER_R, quad_segs=24))
        out = out.difference(opening)
    else:
        out = out.difference(window)
        for dx, dy in M3_OFFSETS:
            out = out.difference(Point(cx + dx, cy + dy).buffer(M3_DIA / 2, quad_segs=24))
    if out.geom_type == 'MultiPolygon':
        out = max(out.geoms, key=lambda p: p.area)
    # The union leaves zero-width slivers where the fill shares a boundary
    # with the original outline: the ring walks the same line out and back.
    # Shapely calls that valid, KiCad calls it a self-intersecting outline.
    # A morphological opening removes the slivers; simplify then collapses
    # the collinear runs they leave behind.
    out = out.buffer(-SLIVER, quad_segs=32).buffer(SLIVER, quad_segs=32)
    if out.geom_type == 'MultiPolygon':
        out = max(out.geoms, key=lambda p: p.area)
    out = out.simplify(SLIVER / 2, preserve_topology=True)
    # The blend can pinch off a tiny enclosed void where the lobe nearly meets
    # the thumb lobe. It is an artefact, not a feature, and KiCad reports it as
    # a malformed outline, so discard interior rings that are not the window.
    tiny = [r for r in out.interiors if Polygon(r).area < 1.0
            and not any(Polygon(r).centroid.distance(Point(cx + dx, cy + dy)) < 1.0
                        for dx, dy in M3_OFFSETS)]
    if tiny:
        keep = [r for r in out.interiors if Polygon(r).area >= 1.0]
        out = Polygon(out.exterior, keep)
        print(f'  discarded {len(tiny)} sliver void(s) left by the blend')
    return right, out


def check_outline(out):
    """Brute-force check that no two outline segments cross or overlap.

    Shapely considers a ring with a zero-width out-and-back sliver valid;
    KiCad reports it as invalid_outline (self-intersecting). Catching it here
    means a bad variant fails loudly instead of exporting an empty board.
    """
    from shapely.geometry import LineString
    segs = []
    for ring in [out.exterior] + list(out.interiors):
        c = list(ring.coords)
        segs += [LineString([c[i], c[i + 1]]) for i in range(len(c) - 1)
                 if c[i] != c[i + 1]]
    bad = [(i, j) for i in range(len(segs)) for j in range(i + 1, len(segs))
           if segs[i].crosses(segs[j]) or segs[i].overlaps(segs[j])]
    if bad:
        i, j = bad[0]
        raise SystemExit(f'outline self-intersects: {len(bad)} segment pair(s), '
                         f'first at {list(segs[i].coords)} / {list(segs[j].coords)}')
    return len(segs)


def rings(poly):
    yield list(poly.exterior.coords)
    for r in poly.interiors:
        yield list(r.coords)


def emit(out):
    src = open(SRC).read()
    # drop every board-level Edge.Cuts primitive
    src = re.sub(r'\n\s*\(gr_line \(start [-\d.]+ [-\d.]+\) \(end [-\d.]+ [-\d.]+\) \(layer Edge\.Cuts\)[^\n]*\)', '', src)
    src = re.sub(r'\n\s*\(gr_curve \(pts (?:\(xy [-\d.]+ [-\d.]+\) ?)+\) \(layer Edge\.Cuts\)[^\n]*\)', '', src)
    src = re.sub(r'\n\s*\(gr_circle \(center [-\d.]+ [-\d.]+\) \(end [-\d.]+ [-\d.]+\) \(layer Edge\.Cuts\)[^\n]*\)', '', src)

    # Drop the copper zones. They were filled against the old panel outline,
    # are meaningless on a mechanical plate, and otherwise trip
    # copper_edge_clearance against the new lobe.
    out_chars, i = [], 0
    while True:
        j = src.find('\n  (zone ', i)
        if j < 0:
            out_chars.append(src[i:]); break
        out_chars.append(src[i:j])
        d, k = 0, j + 3
        while True:
            if src[k] == '(': d += 1
            elif src[k] == ')':
                d -= 1
                if d == 0: break
            k += 1
        i = k + 1
    src = ''.join(out_chars)

    # drop modules belonging to the other half, the tabs, and the SW17 hole
    kept = dropped = 0
    while True:
        m = re.search(r'\n  \(module (\S+)[^\n]*\n\s*\(at ([-\d.]+) ([-\d.]+)(?: ([-\d.]+))?\)', src)
        if not m:
            break
        break
    def strip(src):
        nonlocal kept, dropped
        res, i = [], 0
        for m in re.finditer(r'\n  \(module (\S+)[^\n]*\n\s*\(at ([-\d.]+) ([-\d.]+)', src):
            name, x, y = m.group(1), float(m.group(2)), float(m.group(3))
            d, j = 0, m.start() + 3
            while True:
                if src[j] == '(': d += 1
                elif src[j] == ')':
                    d -= 1
                    if d == 0: break
                j += 1
            end = j + 1
            drop = (x < HALF_X) or ('Breakaway' in name) or ('Logo_L' in name) \
                   or (not KEEP_SW17 and math.hypot(x - 225.8, y - 94.15) < 1.0) \
                   or any(math.hypot(x - dx, y - dy) < 1.5 for dx, dy in DROP_HOLES)
            res.append((m.start(), end, drop))
        out, prev = [], 0
        for a, b, drop in res:
            out.append(src[prev:a])
            if not drop:
                out.append(src[a:b]); kept += 1
            else:
                dropped += 1
            prev = b
        out.append(src[prev:])
        return ''.join(out)
    src = strip(src)

    lines = []
    for ring in rings(out):
        for i in range(len(ring) - 1):
            (x1, y1), (x2, y2) = ring[i], ring[i + 1]
            if abs(x1 - x2) < 1e-9 and abs(y1 - y2) < 1e-9:
                continue
            lines.append(f'  (gr_line (start {x1:.4f} {y1:.4f}) (end {x2:.4f} {y2:.4f}) '
                         f'(layer Edge.Cuts) (width 0.05))')
    i = src.rindex('\n)')
    src = src[:i] + '\n' + '\n'.join(lines) + '\n' + src[i:]
    with open(DST, 'w') as fh:
        fh.write(src)
    return kept, dropped, len(lines)


if __name__ == '__main__':
    right, out = build()
    cx, cy = CENTRE
    print(f'right half material: {right.area:.1f} mm^2, bbox {tuple(round(v,1) for v in right.bounds)}')
    print(f'with lobe + window:  {out.area:.1f} mm^2, bbox {tuple(round(v,1) for v in out.bounds)}')
    print(f'  module  {MODULE_DIA} +/-{MODULE_TOL} mm  -> worst-case r {MODULE_DIA/2+MODULE_TOL:.2f}')
    print(f'  window  {OPENING_DIA} mm (r {OPENING_DIA/2:.2f})  lip {(MODULE_DIA-OPENING_DIA)/2:.2f} mm per side')
    import math as _m
    _rh = max(_m.hypot(dx, dy) for dx, dy in M3_OFFSETS) + M3_DIA / 2 + M3_WEB
    _ro = max(MODULE_DIA / 2 + MODULE_TOL + WEB, _rh)
    print(f'  outline r {_ro:.2f} mm  (module+web {MODULE_DIA/2+MODULE_TOL+WEB:.2f}, '
          f'M3 holes need {_rh:.2f})')
    print(f'  M3 x4 at offsets {M3_OFFSETS[0]} etc, r={_m.hypot(*M3_OFFSETS[0]):.2f} mm')
    print(f'  interior rings (holes): {len(out.interiors)}')
    nseg = check_outline(out)
    print(f'  outline check: {nseg} segments, no self-intersections')
    k, d, n = emit(out)
    print(f'\nwrote {os.path.relpath(DST, ROOT)}: {k} modules kept, {d} dropped, {n} Edge.Cuts segments')
