#!/usr/bin/env python3
"""Put the RP2040 board's two halves back into a panel, like the stock 3W6.

The stock 3W6.kicad_pcb is one panel: both halves in a frame (a band along
the top and bottom; the halves' own outer edges are its sides), held by solid
breakaway tabs across ~1.85 mm routed slots. make_rp2040_pcbs.py dropped the
frame and gave each half its own outline (taken from the plate). This
rebuilds the outline in place, without touching anything else on the board:

  halves       = traced from the stock design's outline drawings (the 0.2 mm
                 lines on User.Drawings in 3W6.kicad_pcb), so Edge.Cuts sits
                 on them instead of 0.1-0.3 mm off. Only deliberate changes
                 differ: the J2/J3 link-connector notches, and on the right
                 the raised ring/pinky top edge, the J1 notch and the tower
                 bulge (taken from make_rp2040_pcbs.right_outlines()).
  frame + tabs = stock panel material minus the halves, so the stock tab
                 positions and widths are kept wherever they still work
  bottom band  = moved down to clear the right half's tower bulge (the stock
                 band ends at y=124.5, the tower reaches y=130.95)
  slots        = SLOT wide all round each half
  extra tabs   = where the stock ones no longer reach the right half
  mouse bites  = a row of NPTH holes across every tab, board side

All Edge.Cuts are rewritten as the one panel outline, at EDGE_W, and the
GND zones follow the new halves. Close the board in KiCad first. Safe to
re-run: it never reads the board's current Edge.Cuts.

    nix-shell --run 'python3 tools/panelise_rp2040.py'
"""
import io, contextlib, math, os, sys
import pcbnew
from shapely.geometry import Polygon, LineString, Point, box
from shapely.ops import unary_union, polygonize, nearest_points
from shapely.affinity import translate, scale, rotate

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
with contextlib.redirect_stdout(io.StringIO()):
    import make_rp2040_pcbs as g

PCB = os.environ.get('RP2040_PCB') or g.OUT
MM, mm, V = pcbnew.ToMM, pcbnew.FromMM, g.V
SLOT = 1.85          # stock: middle-column top 26.345 vs top band 24.50
BAND = 6.0           # stock top band: y 18.52 .. 24.50
EDGE_W = 0.15
TAB_MIN_AREA = 2.0   # bridge pieces smaller than this are slivers, not tabs
TAB_MAX = 12.0       # ...and bigger than this (bbox side, mm) are frame strips, not tabs
TAB_W = 5.0          # stock tab width
TOWER_BLEND = float(os.environ.get('TOWER_BLEND', 6.0))   # fillet radius into/out of the trackpad bulge
BLEND_ZONE = 14.0   # ...applied only this close to the tower
# Mouse bites: a row of NPTH holes across each tab on the board side, set
# just inside the board edge so the tab breaks flush.
BITE_D, BITE_PITCH, BITE_N, BITE_IN = 0.5, 1.0, 5, 0.25   # 0.5 mm web: meets min_hole_to_hole
BITE_FP = 'MouseBites_5mm'
# The right half lost both stock bottom tabs (one is under the tower bulge,
# the other merged into the reshaped edge). New ones, stock width, as
# (seed near the half's edge, footprint whose bottom edge it sits under):
#  - under the outer column, mirroring the left half's
#  - under SW25, the middle thumb key; this one is long (~11 mm), reaching
#    across the central cut-out to the bottom band
EXTRA_TABS = [(280.5, 89.0), 'SW25']


def parts(geom):
    return [p for p in getattr(geom, 'geoms', [geom]) if not p.is_empty]


# --- halves --------------------------------------------------------------------
def stock_drawn_halves():
    """The two half outlines drawn on User.Drawings in the stock board."""
    b = pcbnew.LoadBoard(g.SRC)
    lines = []
    for d in b.GetDrawings():
        if not isinstance(d, pcbnew.PCB_SHAPE) or d.GetLayer() != pcbnew.Dwgs_User:
            continue
        if d.GetShape() == pcbnew.SHAPE_T_SEGMENT:
            s, e = d.GetStart(), d.GetEnd()
            lines.append(LineString([(MM(s.x), MM(s.y)), (MM(e.x), MM(e.y))]))
        elif d.GetShape() == pcbnew.SHAPE_T_BEZIER:
            d.RebuildBezierToSegmentsPointsList(mm(0.005))
            pts = [(MM(p.x), MM(p.y)) for p in d.GetBezierPoints()]
            if len(pts) > 1:
                lines.append(LineString(pts))
    faces = unary_union(list(polygonize(unary_union(lines))))
    comps = sorted(parts(faces), key=lambda p: -p.area)[:2]
    if len(comps) != 2 or comps[1].area < 5000:
        raise SystemExit('could not find both half outlines on the stock User.Drawings')
    return sorted((Polygon(c.exterior) for c in comps), key=lambda p: p.bounds[0])


# USB-C notch, in the connector's own frame (origin on the board edge, +y into
# the board): the cut-out the footprint draws on Cmts.User in
# Weteor:USB-C-12-Pin-MidMount -- 9.271 wide, 6.604 deep. J1, J2 and J3 all
# get exactly this, placed from each connector's position and rotation.
NOTCH_HW, NOTCH_D = 4.6355, 6.604


def conn_notch(fp, outside=3.0):
    """The notch as a polygon on the board; `outside` mm of it past the edge."""
    x, y = MM(fp.GetPosition().x), MM(fp.GetPosition().y)
    a = fp.GetOrientationDegrees()
    return rotate(translate(box(-NOTCH_HW, -outside, NOTCH_HW, NOTCH_D), x, y), -a, origin=(x, y))


def cut(outline, notches):
    for n in notches:
        outline = max(parts(outline.difference(n)), key=lambda p: p.area)
    # drop hair-thin slivers a cut can leave against the traced line
    outline = outline.buffer(-0.02, join_style=2).buffer(0.02, join_style=2)
    return Polygon(max(parts(outline), key=lambda p: p.area).exterior)


def traced_halves(b):
    fps = {f.GetReference(): f for f in b.GetFootprints()}
    blue_l, blue_r = stock_drawn_halves()
    # The host USB moved to the right, so the left outer column no longer
    # needs its raised J1 corner (top y=31.76): it gets the stock RIGHT outer
    # column's top (y=38.26) instead, mirrored. The two drawings are offset
    # 0.146 mm, so mirror about the midpoint of their own outer edges: that
    # lines up both the outer edge and the column step.
    axb = (blue_l.bounds[0] + blue_r.bounds[2]) / 2
    win = box(266.0, 0.0, 300.0, 40.5)         # right outer column top + its step
    corner = scale(blue_r.intersection(win), -1, 1, origin=(axb, 0))
    blue_l = unary_union([blue_l.difference(scale(win, -1, 1, origin=(axb, 0))), corner])
    blue_l = blue_l.buffer(0.02, join_style=2).buffer(-0.02, join_style=2)
    blue_l = Polygon(max(parts(blue_l), key=lambda p: p.area).exterior)
    left = cut(blue_l, [conn_notch(fps['J2'])])
    with contextlib.redirect_stdout(io.StringIO()):
        red_r = g.right_outlines()[1]
    # the right half's deliberate additions: what the generated outline has
    # beyond the drawn one, ignoring the 0.1-0.3 mm offsets between the two
    bx0, by0, bx1, by1 = blue_r.bounds
    # An opening drops the thin strips where the generated edge merely runs
    # outside the drawn one (up to 1.63 mm along the thumb cluster): only the
    # real additions -- tower bulge, J1 corner -- are wider than 2 mm.
    adds = []
    for p in parts(red_r.difference(blue_r)):
        p = p.intersection(box(bx0, -1e3, bx1, 1e3))            # outer edge: the drawn one
        p = p.buffer(-1.0, join_style=2).buffer(1.0, join_style=2)
        adds += [q for q in parts(p) if q.area > 5.0]
    # the raised ring/pinky top, flush with the drawn middle-column top
    # (y=26.26; the plate's is 26.345), and the generated J1 notch filled in:
    # J1's notch is re-cut below to the same shape as J2's and J3's
    ax = g.mirror_axis()
    old_j1 = translate(scale(g.J1_NOTCH_LEFT, -1, 1, origin=(ax, 0)), 0, -g.mp.J1_RAISE)
    adds.append(box(248.0, by0, bx1, g.mp.TOP_Y + 0.2))
    adds.append(old_j1.intersection(box(bx0, by0, bx1, 40.0)))
    base = unary_union([blue_r] + adds)
    # where an addition meets the drawn line the two can be a hair apart:
    # close those seams, but only near the additions
    seam = (base.buffer(1.0, join_style=2).buffer(-1.0, join_style=2).difference(base)
            .intersection(unary_union(adds).buffer(1.0)))
    base = unary_union([base, seam])
    # smooth the way into and out of the trackpad area: round the inside
    # corners where the tower bulge meets the rest of the outline -- beside
    # SW25, below the outer column, and where the curve leaves the outer
    # column's bottom edge -- with a TOWER_BLEND fillet. Confined to
    # BLEND_ZONE mm round the tower: the furthest join is 12.4 mm out, the
    # nearest thing that must not change (SW33/SW25's corner) 22.6 mm.
    tower = g.TOWER.buffer(g.ps.RING_CLR)
    blend = (base.buffer(TOWER_BLEND, quad_segs=32).buffer(-TOWER_BLEND, quad_segs=32)
             .difference(base).intersection(tower.buffer(BLEND_ZONE)))
    base = unary_union([base, blend])
    base = max(parts(base), key=lambda p: p.area)
    # ...and the outside corners there too (e.g. where the curve off the
    # tower meets the arc up to the outer column), but not the lugs: they
    # carry the M3 holes and are tighter than TOWER_BLEND
    lugs = unary_union([Point(x, y).buffer(8.0) for x, y in g.LUGS])
    keep = base.buffer(-TOWER_BLEND, quad_segs=32).buffer(TOWER_BLEND, quad_segs=32)
    trim = base.difference(keep).intersection(tower.buffer(BLEND_ZONE).difference(lugs).difference(tower))
    base = max(parts(base.difference(trim)), key=lambda p: p.area)
    holes = [r for r in base.interiors if Polygon(r).area > 1.0]
    if holes:
        raise SystemExit(f'right half outline encloses {len(holes)} hole(s) at '
                         + ', '.join(str([round(v, 1) for v in Polygon(r).bounds]) for r in holes)
                         + ' -- refusing to fill it in')
    right = cut(base, [conn_notch(fps['J1']), conn_notch(fps['J3'])])
    # the notches as they sit in the board, for building the slot as if they
    # were not there (else the slot dents over each notch mouth)
    fills = [conn_notch(fps[r], outside=0.0) for r in ('J1', 'J2', 'J3')]
    return [left, right], sum(p.area for p in adds), fills


# --- tabs ----------------------------------------------------------------------
def outward(half, pt):
    """Unit normal of the half's edge at `pt`, pointing out of the half."""
    ring = half.exterior
    s = ring.project(pt)
    a, c = ring.interpolate(s - 1.0), ring.interpolate(s + 1.0)
    tx, ty = c.x - a.x, c.y - a.y
    n = math.hypot(tx, ty)
    nx, ny = -ty / n, tx / n
    if half.contains(Point(pt.x + nx * 0.3, pt.y + ny * 0.3)):
        nx, ny = -nx, -ny
    return nx, ny


def tab_at(halves, clear, seed):
    """A TAB_W-wide bridge from just inside the half's edge nearest `seed`,
    straight out (normal to the edge) until just inside the frame."""
    half = min(halves, key=lambda h: h.exterior.distance(Point(seed)))
    edge = nearest_points(half.exterior, Point(seed))[0]
    dx, dy = outward(half, edge)
    ray = LineString([(edge.x + dx * 0.05, edge.y + dy * 0.05), (edge.x + dx * 30, edge.y + dy * 30)])
    hit = ray.intersection(clear)
    if hit.is_empty:
        raise SystemExit(f'tab at {seed}: nothing to bridge to')
    reach = min(edge.distance(Point(c)) for p in parts(hit) for c in p.coords) + 0.5
    nx, ny = -dy, dx
    a, w = -0.5, TAB_W / 2
    return Polygon([(edge.x + dx * a + nx * w, edge.y + dy * a + ny * w),
                    (edge.x + dx * reach + nx * w, edge.y + dy * reach + ny * w),
                    (edge.x + dx * reach - nx * w, edge.y + dy * reach - ny * w),
                    (edge.x + dx * a - nx * w, edge.y + dy * a - ny * w)])


def build(halves, seeds, fills=()):
    stock = g.stock_pcb_material()
    sx0, sy0, sx1, sy1 = stock.bounds
    both = unary_union(halves)
    # frame and tabs: stock material outside the new halves, minus a slot
    # round each half -- then the tabs put back where they bridge that slot
    old = stock.difference(both)
    # bottom band moves down to clear the lowest point of either half
    low = max(h.bounds[3] for h in halves)
    new_bottom = max(sy1, low + SLOT + BAND)
    # the stock band's bottom strip, continued down to the new bottom edge
    frame = old.union(box(sx0, sy1 - 1.0, sx1, new_bottom))
    ring = unary_union([both] + list(fills)).buffer(SLOT, join_style=2)
    clear = frame.difference(ring)
    bridges = []
    tower = g.TOWER.buffer(g.ps.RING_CLR)
    # an opening first drops hair-thin strips (e.g. where the ring grazes the
    # band's edge) that would otherwise join separate tabs into one piece
    cand = old.intersection(ring).buffer(-0.1, join_style=2).buffer(0.1, join_style=2)
    for p in parts(cand):
        x0, y0, x1, y1 = p.bounds
        if p.area < TAB_MIN_AREA or max(x1 - x0, y1 - y0) > TAB_MAX:
            continue
        if p.distance(tower) < 0.5:
            continue            # leftover band beside the tower, not a stock tab
        if p.buffer(0.05).intersects(clear) and p.buffer(0.05).intersects(both):
            bridges.append(p)
    for s in seeds:
        bridges.append(tab_at(halves, clear, s))
    material = unary_union([clear, both] + bridges)
    # tidy: shapely seams -> KiCad 'malformed outline'
    material = material.buffer(0.02, join_style=2).buffer(-0.02, join_style=2)
    pieces = sorted(parts(material), key=lambda p: -p.area)
    # leftover stock board where a half got smaller (e.g. the left outer
    # column's old J1 corner) ends up as a detached scrap: drop it
    loose = [p for p in pieces[1:] if p.area < 500]
    for p in loose:
        print(f'  dropped a detached scrap of frame: {p.area:.1f} mm^2 at {[round(v, 1) for v in p.bounds]}')
    pieces = [pieces[0]] + [p for p in pieces[1:] if p.area >= 500]
    return pieces, bridges, new_bottom


# --- mouse bites ---------------------------------------------------------------
def bite_footprint():
    """Weteor:MouseBites_5mm -- BITE_N holes along local x, centred. Written
    to the library on first use."""
    path = os.path.join(g.WETEOR, BITE_FP + '.kicad_mod')
    if not os.path.exists(path):
        fp = pcbnew.FOOTPRINT(None)
        fp.SetFPID(pcbnew.LIB_ID('Weteor', BITE_FP))
        fp.SetLibDescription(f'Panel breakaway tab mouse bites: {BITE_N} x {BITE_D} mm NPTH '
                             f'at {BITE_PITCH} mm pitch, for a {TAB_W:g} mm tab')
        fp.SetKeywords('panel tab mousebite breakaway')
        fp.SetReference('MB**'); fp.SetValue(BITE_FP)
        for t in (fp.Reference(), fp.Value()):
            t.SetLayer(pcbnew.F_Fab); t.SetVisible(False)
        fp.SetAttributes(pcbnew.FP_EXCLUDE_FROM_BOM | pcbnew.FP_EXCLUDE_FROM_POS_FILES
                         | pcbnew.FP_BOARD_ONLY)
        fp.SetAllowMissingCourtyard(True)
        for i in range(BITE_N):
            pd = pcbnew.PAD(fp)
            pd.SetAttribute(pcbnew.PAD_ATTRIB_NPTH)
            pd.SetShape(pcbnew.PAD_SHAPE_CIRCLE)
            pd.SetSize(pcbnew.VECTOR2I(mm(BITE_D), mm(BITE_D)))
            pd.SetDrillSize(pcbnew.VECTOR2I(mm(BITE_D), mm(BITE_D)))
            pd.SetLayerSet(pd.UnplatedHoleMask())
            pd.SetPosition(V((i - (BITE_N - 1) / 2) * BITE_PITCH, 0))
            fp.Add(pd)
        pcbnew.FootprintSave(g.WETEOR, fp)
    return pcbnew.FootprintLoad(g.WETEOR, BITE_FP)


def bite_spots(halves, bridges):
    """(centre, angle_deg, contact width) per tab: on the line where the tab
    meets its half, moved BITE_IN into the half."""
    out = []
    for t in bridges:
        h = next(h for h in halves if t.buffer(0.05).intersects(h))
        contact = t.buffer(0.05).intersection(h.boundary)
        pts = [c for g_ in parts(contact) for c in g_.coords]
        if len(pts) < 2:
            raise SystemExit(f'tab at {t.centroid} has no contact line with its half')
        # chord between the two contact points furthest apart
        a, b2 = max(((p, q) for p in pts for q in pts),
                    key=lambda pq: math.dist(pq[0], pq[1]))
        cx, cy = (a[0] + b2[0]) / 2, (a[1] + b2[1]) / 2
        ux, uy = (b2[0] - a[0]), (b2[1] - a[1])
        n = math.hypot(ux, uy); ux, uy = ux / n, uy / n
        nx, ny = -uy, ux                                # pick the normal into the half
        if not h.contains(Point(cx + nx * 0.5, cy + ny * 0.5)):
            nx, ny = -nx, -ny
        ang = -math.degrees(math.atan2(uy, ux))
        ang = round((ang + 90.0) % 180.0 - 90.0, 2) + 0.0   # the row is symmetric: keep it in -90..90
        out.append(((cx + nx * BITE_IN, cy + ny * BITE_IN), ang, n))
    return out


# --- board ---------------------------------------------------------------------
def main():
    if os.path.exists(os.path.join(os.path.dirname(PCB), '~' + os.path.basename(PCB) + '.lck')):
        raise SystemExit('the board is open in KiCad (lock file present) -- close it first')
    b = pcbnew.LoadBoard(PCB)
    halves, added, fills = traced_halves(b)
    seeds = []
    for s in EXTRA_TABS:
        if isinstance(s, str):          # under a footprint: below its courtyard
            fp = next(f for f in b.GetFootprints() if f.GetReference() == s)
            bb = fp.GetBoundingBox(False)
            seeds.append((MM(bb.GetCenter().x), MM(bb.GetBottom()) + 2.0))
        else:
            seeds.append(s)
    pieces, bridges, bottom = build(halves, seeds, fills)
    if len(pieces) != 1:
        raise SystemExit(f'panel came out in {len(pieces)} pieces: '
                         + ', '.join(f'{p.area:.0f} mm^2 at {[round(v, 1) for v in p.bounds]}' for p in pieces))
    panel = pieces[0]

    gone = [d for d in b.GetDrawings() if d.GetLayer() == pcbnew.Edge_Cuts]
    for d in gone:
        b.Remove(d)
    g.edge_cuts(b, panel)
    for d in b.GetDrawings():
        if d.GetLayer() == pcbnew.Edge_Cuts:
            d.SetWidth(mm(EDGE_W))

    # copper pours follow the halves
    for z in b.Zones():
        if z.GetIsRuleArea() or z.Outline().OutlineCount() != 1:
            continue
        ol = z.Outline().Outline(0)
        zp = Polygon([(MM(ol.CPoint(k).x), MM(ol.CPoint(k).y)) for k in range(ol.PointCount())])
        if zp.area < 1000:
            continue                    # small local pours stay as drawn
        h = max(halves, key=lambda h: h.intersection(zp).area)
        o = z.Outline(); o.RemoveAllContours(); o.NewOutline()
        for x, y in list(h.exterior.coords)[:-1]:
            o.Append(mm(x), mm(y))
        z.UnFill()

    for f in [f for f in b.GetFootprints() if f.GetFPID().GetLibItemName().wx_str() == BITE_FP]:
        b.Remove(f)
    proto = bite_footprint()
    spots = bite_spots(halves, bridges)
    for i, ((x, y), ang, width) in enumerate(spots):
        f = pcbnew.FOOTPRINT(proto)
        f.SetFPID(pcbnew.LIB_ID('Weteor', BITE_FP))
        f.SetReference(f'MB{i + 1}')
        f.SetPosition(V(x, y))
        f.SetOrientationDegrees(ang)
        b.Add(f)
    pcbnew.SaveBoard(PCB, b)
    print(f'halves traced from the stock drawings; right-half additions {added:.0f} mm^2')
    print(f'mouse bites: {len(spots)} tabs x {BITE_N} holes; tab contact widths '
          + ', '.join(f'{w:.2f}' for *_, w in spots) + ' mm')
    print(f'panel: {len(bridges)} tabs, {len(panel.interiors)} slots/cut-outs, '
          f'bounds {[round(v, 2) for v in panel.bounds]} (bottom band at y={bottom:.2f}); '
          f'replaced {len(gone)} Edge.Cuts items')


if __name__ == '__main__':
    main()
