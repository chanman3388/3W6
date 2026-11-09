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
from shapely.geometry import Polygon, Point
from shapely.ops import unary_union

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SRC  = os.path.join(ROOT, 'pcb/3w6/3W6_Plate.kicad_pcb')
DST  = os.path.join(ROOT, 'pcb/3w6/3W6_Plate_Right_Cirque.kicad_pcb')

spec = importlib.util.spec_from_file_location("po", os.path.join(HERE, "plate_outline.py"))
po = importlib.util.module_from_spec(spec); spec.loader.exec_module(po)

# --- Cirque TM040040 -------------------------------------------------------
MODULE_DIA  = 40.00
MODULE_TOL  = 0.25
OPENING_DIA = 36.00          # bezel window; clears the whole reachable area
WEB         = 1.75           # plate material beyond the module rim
CENTRE      = (233.96, 108.67)

SLIVER      = 0.02           # opening radius used to clean union slivers
BLEND       = 7.0            # morphological closing radius; blends the lobe into the thumb lobe
SPLIT_ERODE = 2.5            # breaks the breakaway tabs
HALF_X      = 165.0          # anything left of this belongs to the other half


def right_half_material():
    loops = po.read_loops(SRC)
    polys = [Polygon(L).buffer(0) for L in loops]
    material = polys[1].difference(unary_union([p for i, p in enumerate(polys) if i != 1]))
    core = material.buffer(-SPLIT_ERODE)
    parts = list(core.geoms) if core.geom_type == 'MultiPolygon' else [core]
    sw17 = Point(225.759, 94.071)
    hit = [p for p in parts if p.contains(sw17)]
    if len(hit) != 1:
        raise SystemExit(f'expected exactly 1 eroded piece containing SW17, got {len(hit)}')
    grown = material.intersection(hit[0].buffer(SPLIT_ERODE + 0.5))
    parts = list(grown.geoms) if grown.geom_type == 'MultiPolygon' else [grown]
    right = max((p for p in parts if p.contains(sw17)), key=lambda p: p.area)
    return right


def build():
    right = right_half_material()
    cx, cy = CENTRE
    r_mod   = MODULE_DIA / 2 + MODULE_TOL
    r_out   = r_mod + WEB
    r_open  = OPENING_DIA / 2
    lobe    = Point(cx, cy).buffer(r_out, quad_segs=48)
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
    out = merged.union(fill).difference(window)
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
    return right, out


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
                   or (math.hypot(x - 225.8, y - 94.15) < 1.0)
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
    print(f'  outline r {MODULE_DIA/2+MODULE_TOL+WEB:.2f} mm (web {WEB})')
    print(f'  interior rings (holes): {len(out.interiors)}')
    k, d, n = emit(out)
    print(f'\nwrote {os.path.relpath(DST, ROOT)}: {k} modules kept, {d} dropped, {n} Edge.Cuts segments')
