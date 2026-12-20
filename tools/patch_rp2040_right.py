#!/usr/bin/env python3
"""Edit the hand-worked RP2040 board in place (no regeneration):

  1. right-half Edge.Cuts -> the current right_outlines() (ring and pinky
     columns raised to the middle column's top edge, J1 notch moved up)
  2. right GND zones follow the new outline (only if they still match the
     old one exactly -- a hand-edited zone is left alone and reported)
  3. J1 moved to its new notch; track ends sitting on its pads go with it
  4. the loose tower items (H1..H3, the 'tower wall' rule area, the tower and
     ledge sketch lines on User.Drawings) replaced by one Weteor:Cirque_Tower
     footprint (tools/make_tower_footprint.py) at the pad centre

Everything else on the board -- routing, placement, the left half -- is left
untouched. Close the board in KiCad first.

    nix-shell --run 'python3 tools/patch_rp2040_right.py'
"""
import io, contextlib, math, os, sys
import pcbnew
from shapely.geometry import Polygon, Point, LineString

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
with contextlib.redirect_stdout(io.StringIO()):
    import make_rp2040_pcbs as g

PCB = os.environ.get('RP2040_PCB') or g.OUT
MM, mm, V = pcbnew.ToMM, pcbnew.FromMM, g.V
RIGHT = lambda item: item.GetBoundingBox().GetCenter().x > mm(g.HALF_X)


def board_outline(b, right=True):
    ps = pcbnew.SHAPE_POLY_SET()
    b.GetBoardPolygonOutlines(ps, False)
    for i in range(ps.OutlineCount()):
        o = ps.Outline(i)
        if (o.BBox().GetX() > mm(g.HALF_X)) == right:
            return Polygon([(MM(o.CPoint(j).x), MM(o.CPoint(j).y)) for j in range(o.PointCount())])


def zone_poly(z):
    o = z.Outline()
    if o.OutlineCount() != 1 or o.HoleCount(0):
        return None
    ol = o.Outline(0)
    return Polygon([(MM(ol.CPoint(k).x), MM(ol.CPoint(k).y)) for k in range(ol.PointCount())])


def main():
    if os.path.exists(os.path.join(os.path.dirname(PCB), '~' + os.path.basename(PCB) + '.lck')):
        raise SystemExit('the board is open in KiCad (lock file present) -- close it first')
    b = pcbnew.LoadBoard(PCB)
    old = board_outline(b)
    with contextlib.redirect_stdout(io.StringIO()):
        _, new = g.right_outlines()

    # 1. outline
    gone = [d for d in b.GetDrawings() if d.GetLayer() == pcbnew.Edge_Cuts and RIGHT(d)]
    for d in gone:
        b.Remove(d)
    g.edge_cuts(b, new)
    print(f'outline: replaced {len(gone)} Edge.Cuts items; area {old.area:.1f} -> {new.area:.1f} mm^2')

    # 2. zones that were the old outline become the new one
    for z in b.Zones():
        if z.GetIsRuleArea() or not RIGHT(z):
            continue
        zp = zone_poly(z)
        layer = b.GetLayerName(z.GetLayer())
        if zp is not None and zp.symmetric_difference(old).area < 0.5:
            ol = z.Outline(); ol.RemoveAllContours(); ol.NewOutline()
            for x, y in list(new.exterior.coords)[:-1]:
                ol.Append(mm(x), mm(y))
            z.UnFill()
            print(f'zone {z.GetNetname()} on {layer}: now follows the new outline')
        elif zp is None or zp.area > 50:
            print(f'zone {z.GetNetname()} on {layer}: NOT the board outline, left alone -- check it')

    # 3. J1 to the new notch
    j1 = next(f for f in b.GetFootprints() if f.GetReference() == 'J1')
    tx, ty = next(xy for ref, _, xy, *_ in g.host_usb_parts(g.mirror_axis()) if ref == 'J1')
    x0, y0 = g.pos(j1)
    d = V(tx - x0, ty - y0)
    pads = list(j1.Pads())
    moved = 0
    for t in b.GetTracks():
        if isinstance(t, pcbnew.PCB_VIA):
            continue
        for get, put in ((t.GetStart, t.SetStart), (t.GetEnd, t.SetEnd)):
            p = get()
            if any(pd.GetNetCode() and pd.GetNetCode() == t.GetNetCode() and pd.HitTest(p)
                   for pd in pads):
                put(p + d); moved += 1
    j1.SetPosition(j1.GetPosition() + d)
    print(f'J1: ({x0:.3f}, {y0:.3f}) -> ({tx:.3f}, {ty:.3f}); {moved} track end(s) moved with it')

    # 4. tower
    for ref in ('H1', 'H2', 'H3'):
        fp = next((f for f in b.GetFootprints() if f.GetReference() == ref), None)
        if fp is not None:
            b.Remove(fp)
    ka = [z for z in b.Zones() if z.GetIsRuleArea() and z.GetZoneName() == 'tower wall']
    for z in ka:
        b.Remove(z)
    guides = [g.TOWER.exterior, Point(g.CX, g.CY).buffer(g.R_LEDGE, quad_segs=96).exterior]
    sketch = []
    for dw in b.GetDrawings():
        if dw.GetLayer() != pcbnew.Dwgs_User or dw.GetShape() != pcbnew.SHAPE_T_SEGMENT:
            continue
        s, e = dw.GetStart(), dw.GetEnd()
        a, c = Point(MM(s.x), MM(s.y)), Point(MM(e.x), MM(e.y))
        if any(gl.distance(a) < 0.01 and gl.distance(c) < 0.01 for gl in guides):
            sketch.append(dw)
    for dw in sketch:
        b.Remove(dw)
    tw = pcbnew.FootprintLoad(g.WETEOR, 'Cirque_Tower')
    tw.SetFPID(pcbnew.LIB_ID('Weteor', 'Cirque_Tower'))
    tw.SetReference('TW1')
    tw.SetPosition(V(g.CX, g.CY))
    b.Add(tw)
    print(f'tower: removed H1-H3, {len(ka)} rule area(s), {len(sketch)} sketch segments; '
          f'placed TW1 at ({g.CX}, {g.CY})')

    pcbnew.SaveBoard(PCB, b)
    print('saved', PCB)


if __name__ == '__main__':
    main()
