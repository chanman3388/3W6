#!/usr/bin/env python3
"""Generate a standalone right-hand PCB carrying the Cirque pocket.

Mirrors tools/make_right_plate.py, applied to the main board. Same reasoning:
3W6.kicad_pcb is a panel holding both boards in a frame on breakaway tabs, and
the 40 mm lobe has to grow past where the frame sits, so the right half (the
PCA9555 / trackball half) is lifted out and emitted on its own.

Run inside nix-shell (needs shapely).
"""
import re, math, os
from shapely.geometry import Polygon, Point, LineString
from shapely.ops import unary_union

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SRC  = os.path.join(ROOT, 'pcb/3w6/3W6.kicad_pcb')
DST  = os.path.join(ROOT, 'pcb/3w6/3W6_Right_Cirque.kicad_pcb')

MODULE_DIA, MODULE_TOL = 40.00, 0.25
OPENING_DIA = 36.00
WEB, BLEND, SLIVER = 1.75, 7.0, 0.02
CENTRE = (234.00, 108.90)
if os.environ.get('CIRQUE_CENTRE'):
    CENTRE = tuple(float(v) for v in os.environ['CIRQUE_CENTRE'].split(','))
# SW17 only has to go if the pad sits on top of it. With the Dilemma-style
# inboard placement it stays a thumb key -- and so net 29 (SW17 <-> D17) is
# needed after all, rather than being obsolete.
KEEP_SW17 = os.environ.get('CIRQUE_KEEP_SW17', '') not in ('', '0', 'no', 'false')
# The PCB stays SOLID under the pad: it is the support surface, and the Dilemma
# puts its FPC connector 14.15 mm from the pad centre, inside where a hole
# would be. Only the plate gets a window.
CUT_WINDOW = False
M3_OFFSETS = [(-15.5, -16.0), (15.5, -16.0), (-15.5, 16.0), (15.5, 16.0)]
M3_DIA, M3_WEB = 3.2, 1.5
HALF_X = 165.0               # anything left of this belongs to the other half
HALF_PANEL_W = 130.0         # a single half is narrower than this; the panel is not
SW17 = (225.759, 94.071)


def read_loops(src):
    prims = []
    for a, b, c, d in re.findall(
            r'\(gr_line \(start ([-\d.]+) ([-\d.]+)\) \(end ([-\d.]+) ([-\d.]+)\) \(layer "Edge\.Cuts"\)', src):
        prims.append([(float(a), float(b)), (float(c), float(d))])
    for m in re.finditer(r'\(gr_curve \(pts ((?:\(xy [-\d.]+ [-\d.]+\) ?)+)\) \(layer "Edge\.Cuts"\)', src):
        p = [(float(x), float(y)) for x, y in re.findall(r'\(xy ([-\d.]+) ([-\d.]+)\)', m.group(1))]
        pts = [p[0]]
        for i in range(1, 33):
            t = i / 32; mt = 1 - t
            pts.append((mt**3*p[0][0] + 3*mt*mt*t*p[1][0] + 3*mt*t*t*p[2][0] + t**3*p[3][0],
                        mt**3*p[0][1] + 3*mt*mt*t*p[1][1] + 3*mt*t*t*p[2][1] + t**3*p[3][1]))
        prims.append(pts)
    from collections import defaultdict
    k = lambda q: (round(q[0], 3), round(q[1], 3))
    adj = defaultdict(list)
    for i, pl in enumerate(prims):
        adj[k(pl[0])].append(i); adj[k(pl[-1])].append(i)
    loops, used = [], set()
    for i in range(len(prims)):
        if i in used:
            continue
        ch = list(prims[i]); used.add(i)
        while True:
            e = k(ch[-1]); nxt = None
            for j in adj[e]:
                if j not in used:
                    nxt = j; break
            if nxt is None:
                break
            pl = prims[nxt]; used.add(nxt)
            ch += pl[1:] if k(pl[0]) == e else list(reversed(pl))[1:]
        loops.append(ch)
    loops.sort(key=lambda L: -len(L))
    return loops


def outline(src):
    loops = read_loops(src)
    polys = [Polygon(L).buffer(0) for L in loops]
    material = polys[1].difference(unary_union([p for i, p in enumerate(polys) if i != 1]))
    # The breakaway tabs are not the same width on every file, so rather than
    # hardcode an erosion depth, step it up until the piece holding SW17 is
    # narrow enough to be a single half rather than the whole panel.
    erode = None
    for d in [x / 10 for x in range(20, 61)]:
        core = material.buffer(-d)
        parts = list(core.geoms) if core.geom_type == 'MultiPolygon' else [core]
        hit = [p for p in parts if p.contains(Point(*SW17))]
        if len(hit) == 1:
            x0, _, x1, _ = hit[0].bounds
            if x1 - x0 < HALF_PANEL_W:
                erode = d; break
    if erode is None:
        raise SystemExit('could not isolate the right half by erosion')
    print(f'  isolated the right half at {erode} mm erosion')
    grown = material.intersection(hit[0].buffer(erode + 0.5))
    parts = list(grown.geoms) if grown.geom_type == 'MultiPolygon' else [grown]
    right = max((p for p in parts if p.contains(Point(*SW17))), key=lambda p: p.area)

    cx, cy = CENTRE
    r_mod = MODULE_DIA / 2 + MODULE_TOL
    # The M3 mounting pattern sits at r = 22.28 mm, further out than the
    # module, so the holes -- not the module -- drive the lobe radius.
    r_holes = max(math.hypot(dx, dy) for dx, dy in M3_OFFSETS) + M3_DIA / 2 + M3_WEB
    r_out = max(r_mod + WEB, r_holes)
    lobe = Point(cx, cy).buffer(r_out, quad_segs=48)
    window = Point(cx, cy).buffer(OPENING_DIA / 2, quad_segs=48)
    merged = right.union(lobe)
    closed = merged.buffer(BLEND, quad_segs=32).buffer(-BLEND, quad_segs=32)
    fill = closed.difference(merged).intersection(
        Point(cx, cy).buffer(r_out + 2.5 * BLEND, quad_segs=32))
    out = merged.union(fill)
    if CUT_WINDOW:
        out = out.difference(window)
    for dx, dy in M3_OFFSETS:
        out = out.difference(Point(cx + dx, cy + dy).buffer(M3_DIA / 2, quad_segs=24))
    if out.geom_type == 'MultiPolygon':
        out = max(out.geoms, key=lambda p: p.area)
    out = out.buffer(-SLIVER, quad_segs=32).buffer(SLIVER, quad_segs=32)
    if out.geom_type == 'MultiPolygon':
        out = max(out.geoms, key=lambda p: p.area)
    return right, out.simplify(SLIVER / 2, preserve_topology=True), window


def block_end(src, start):
    """End offset of the s-expression beginning at `start`."""
    d, i = 0, start
    while True:
        if src[i] == '(':
            d += 1
        elif src[i] == ')':
            d -= 1
            if d == 0:
                return i + 1
        i += 1


def strip_blocks(src, header_re, keep):
    """Walk top-level blocks matching header_re; drop those where keep() is False."""
    spans = []
    for m in re.finditer(header_re, src):
        spans.append((m.start(), block_end(src, m.start() + m.group(0).index('(')), m))
    out, prev, dropped = [], 0, 0
    for a, b, m in spans:
        out.append(src[prev:a])
        if keep(m, src[a:b]):
            out.append(src[a:b])
        else:
            dropped += 1
        prev = b
    out.append(src[prev:])
    return ''.join(out), dropped


def build():
    src = open(SRC).read()
    right, out, window = outline(src)
    cx, cy = CENTRE
    cutters = unary_union(
        ([window] if CUT_WINDOW else [])
        + [Point(cx + dx, cy + dy).buffer(M3_DIA / 2 + 0.25, quad_segs=24)
           for dx, dy in M3_OFFSETS])

    # board-level Edge.Cuts: replace wholesale
    src = re.sub(r'\n\s*\(gr_line \(start [-\d.]+ [-\d.]+\) \(end [-\d.]+ [-\d.]+\) \(layer "Edge\.Cuts"\)[^\n]*\)', '', src)
    src = re.sub(r'\n\s*\(gr_curve \(pts (?:\(xy [-\d.]+ [-\d.]+\) ?)+\) \(layer "Edge\.Cuts"\)[^\n]*\)', '', src)

    stats = {}
    # footprints belonging to the other half
    src, stats['footprints'] = strip_blocks(
        src, r'\n  \(footprint "',
        lambda m, blk: (float(re.search(r'\(at ([-\d.]+) ([-\d.]+)', blk).group(1)) >= HALF_X))

    # Tracks: drop anything on the other half, and drop net 29 outright.
    # Net 29 is Net-(D17-Pad2) -- the node between SW17's switch contact and
    # its diode, and those are its only two pads. SW17 is becoming the
    # trackpad, so the whole net is obsolete rather than something to reroute
    # around the window. Leaving its far end in place also parks copper within
    # 0.05mm of the new window edge.
    def keep_seg(m, blk):
        g = re.search(r'\(start ([-\d.]+) ([-\d.]+)\) \(end ([-\d.]+) ([-\d.]+)\)', blk)
        x1, y1, x2, y2 = map(float, g.group(1, 2, 3, 4))
        if max(x1, x2) < HALF_X:
            return False
        if not KEEP_SW17 and re.search(r'\(net 29\)', blk):
            return False
        return not LineString([(x1, y1), (x2, y2)]).intersects(cutters)
    src, stats['segments'] = strip_blocks(src, r'\n  \(segment ', keep_seg)

    src, stats['vias'] = strip_blocks(
        src, r'\n  \(via ',
        lambda m, blk: float(re.search(r'\(at ([-\d.]+) ([-\d.]+)', blk).group(1)) >= HALF_X
                       and not Point(*map(float, re.search(r'\(at ([-\d.]+) ([-\d.]+)', blk).group(1, 2))).within(cutters))

    # zone fills are stale once the outline moves; drop the cached polygons and
    # let KiCad refill. The zone outlines themselves are kept.
    src = re.sub(r'\n\s*\(filled_polygon\s*\(layer "[^"]*"\)(?:\s*\(island\))?\s*\(pts(?:\s*\(xy [-\d.]+ [-\d.]+\))+\s*\)\s*\)', '', src)

    # SW17's ball cutout is superseded by the 36 mm window. Remove every
    # Edge.Cuts primitive inside the trackball footprint, by paren-matching
    # rather than regex -- the fp_line bodies span lines and carry stroke and
    # tstamp sub-expressions. Note the library name is lowercase
    # ("Weteor:trackball_choc_combi"); matching "Trackball" silently finds
    # nothing and leaves the old ball cutout sitting inside the new window,
    # which KiCad then reports as a self-intersecting outline.
    m = re.search(r'\n  \(footprint "[^"]*trackball[^"]*"', src, re.I)
    stats['ball_cut_lines'] = 0
    if m:
        a = m.start(); b = block_end(src, a + 3)
        blk = src[a:b]
        pieces, i = [], 0
        while True:
            j = blk.find('(fp_line ', i)
            if j < 0:
                pieces.append(blk[i:]); break
            k = block_end(blk, j)
            if '"Edge.Cuts"' in blk[j:k]:
                pieces.append(blk[i:j]); stats['ball_cut_lines'] += 1
            else:
                pieces.append(blk[i:k])
            i = k
        src = src[:a] + ''.join(pieces) + src[b:]
    else:
        raise SystemExit('trackball footprint not found -- check the library name')

    lines = []
    for ring in [list(out.exterior.coords)] + [list(r.coords) for r in out.interiors]:
        for i in range(len(ring) - 1):
            (x1, y1), (x2, y2) = ring[i], ring[i + 1]
            if math.hypot(x1 - x2, y1 - y2) < 1e-9:
                continue
            lines.append(f'  (gr_line (start {x1:.4f} {y1:.4f}) (end {x2:.4f} {y2:.4f}) '
                         f'(stroke (width 0.05) (type default)) (layer "Edge.Cuts"))')
    i = src.rindex('\n)')
    src = src[:i] + '\n' + '\n'.join(lines) + '\n' + src[i:]
    with open(DST, 'w') as fh:
        fh.write(src)
    return right, out, stats, len(lines)


if __name__ == '__main__':
    right, out, stats, n = build()
    print(f'right half: {right.area:.1f} mm^2 -> with lobe+window {out.area:.1f} mm^2')
    print(f'  bounds {tuple(round(v,1) for v in out.bounds)}, interior rings {len(out.interiors)}')
    for k, v in stats.items():
        print(f'  dropped {k}: {v}')
    print(f'wrote {os.path.relpath(DST, ROOT)} with {n} Edge.Cuts segments')
