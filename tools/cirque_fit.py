#!/usr/bin/env python3
"""Fit analysis and geometry generator for the Cirque trackpad conversion.

Works directly on pcb/3w6/3W6_Plate.kicad_pcb. The plate and the main PCB share
a coordinate system (verified: plate switch-hole positions match the PCB switch
positions exactly), so SW17's PCB coordinates can be used against the plate.

Usage:
    python3 tools/cirque_fit.py            # report fit + emit SVG preview
    python3 tools/cirque_fit.py --apply    # also write the modified plate file
"""
import math, re, sys, os

HERE  = os.path.dirname(os.path.abspath(__file__))
ROOT  = os.path.dirname(HERE)
PLATE = os.path.join(ROOT, 'pcb/3w6/3W6_Plate.kicad_pcb')
SVG   = os.path.join(ROOT, 'docs/cirque/plate_opening.svg')

# --- Cirque TM023023, from the datasheet (document version 1.1) -------------
MODULE_DIA   = 23.20   # +/- 0.25
SENSING_DIA  = 21.60
MODULE_TOL   = 0.25

# --- 3w6 plate geometry -----------------------------------------------------
SW17        = (225.759, 94.071)   # trackball / outer right thumb position
KEYCAP_HALF = (9.0, 8.5)          # from Plate_Hole.kicad_mod Dwgs.User envelope

# --- chosen design ----------------------------------------------------------
OPENING_DIA = 20.00   # bezel window; still exposes the whole reachable sensing area
MIN_WEB     = 1.00    # minimum plate material between opening and board edge


def load_plate():
    s = open(PLATE).read()
    edge = []
    for a, b, c, d in re.findall(
            r'\(gr_line \(start ([-\d.]+) ([-\d.]+)\) \(end ([-\d.]+) ([-\d.]+)\) \(layer Edge\.Cuts\)', s):
        edge.append(((float(a), float(b)), (float(c), float(d))))
    for m in re.finditer(
            r'\(gr_curve \(pts ((?:\(xy [-\d.]+ [-\d.]+\) ?){4})\) \(layer Edge\.Cuts\)', s):
        p = [(float(x), float(y)) for x, y in re.findall(r'\(xy ([-\d.]+) ([-\d.]+)\)', m.group(1))]
        prev, N = p[0], 20
        for i in range(1, N + 1):
            t = i / N; mt = 1 - t
            pt = (mt**3*p[0][0] + 3*mt*mt*t*p[1][0] + 3*mt*t*t*p[2][0] + t**3*p[3][0],
                  mt**3*p[0][1] + 3*mt*mt*t*p[1][1] + 3*mt*t*t*p[2][1] + t**3*p[3][1])
            edge.append((prev, pt)); prev = pt
    mods = re.findall(
        r'\(module (\S+) \(layer \S+\) \(tedit [^)]*\)(?: \(tstamp [^)]*\))?\s*\n\s*\(at ([-\d.]+) ([-\d.]+)(?: ([-\d.]+))?\)', s)
    holes = [(float(x), float(y), float(r) if r else 0.0)
             for n, x, y, r in mods if 'Plate_Hole' in n]
    return s, edge, holes


def seg_dist(px, py, a, b):
    (ax, ay), (bx, by) = a, b
    dx, dy = bx - ax, by - ay
    L = dx*dx + dy*dy
    t = 0.0 if L == 0 else max(0.0, min(1.0, ((px-ax)*dx + (py-ay)*dy) / L))
    return math.hypot(px - (ax + t*dx), py - (ay + t*dy))


def keycap_dist(px, py, h):
    """Distance from a point to a keycap envelope rectangle."""
    cx, cy, rot = h
    th = math.radians(-rot)
    dx, dy = px - cx, py - cy
    c, s = math.cos(th), math.sin(th)
    lx, ly = dx*c - dy*s, dx*s + dy*c
    return math.hypot(max(abs(lx) - KEYCAP_HALF[0], 0.0),
                      max(abs(ly) - KEYCAP_HALF[1], 0.0))


def solve(edge, holes, opening_dia=OPENING_DIA, web=MIN_WEB, step=0.05, span=8.0):
    """Find the centre that maximises the worst-case clearance.

    Two constraints:
      - the opening must stay `web` mm inside the board edge
      - the module body must clear neighbouring keycap envelopes
    """
    r_open = opening_dia / 2
    r_mod  = MODULE_DIA / 2 + MODULE_TOL      # worst-case module radius
    near_edge  = [e for e in edge
                  if min(math.dist(SW17, e[0]), math.dist(SW17, e[1])) < 45]
    near_holes = [h for h in holes
                  if 1 < math.dist(h[:2], SW17) < 45]
    best = None
    n = int(span / step)
    for i in range(-n, n + 1):
        for j in range(-n, n + 1):
            px, py = SW17[0] + i*step, SW17[1] + j*step
            ed = min(seg_dist(px, py, a, b) for a, b in near_edge)
            cd = min(keycap_dist(px, py, h) for h in near_holes)
            slack = min(ed - (r_open + web), cd - r_mod)
            if best is None or slack > best[0]:
                best = (slack, (px, py), ed, cd)
    return best


def emit_svg(edge, holes, centre, opening_dia):
    """Preview of the thumb area, 1 unit = 1 mm, for eyeballing in a browser."""
    cx, cy = centre
    x0, x1, y0, y1 = cx - 42, cx + 32, cy - 40, cy + 26
    W, H = x1 - x0, y1 - y0
    P = []
    P.append(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x0} {y0} {W} {H}" width="{W*9:.0f}" height="{H*9:.0f}">')
    P.append('<style>'
             '.edge{fill:none;stroke:#111;stroke-width:.35}'
             '.cap{fill:none;stroke:#bbb;stroke-width:.18;stroke-dasharray:1 .8}'
             '.hole{fill:none;stroke:#777;stroke-width:.22}'
             '.old{fill:none;stroke:#d33;stroke-width:.3;stroke-dasharray:1.2 .8}'
             '.open{fill:#2b7bba22;stroke:#2b7bba;stroke-width:.4}'
             '.mod{fill:none;stroke:#e08b00;stroke-width:.3;stroke-dasharray:1 .7}'
             '.sens{fill:none;stroke:#2b9348;stroke-width:.25}'
             'text{font:1.9px sans-serif;fill:#333}'
             '</style>')
    P.append(f'<rect x="{x0}" y="{y0}" width="{W}" height="{H}" fill="#fff"/>')
    for a, b in edge:
        if min(a[0], b[0]) > x0 - 5 and max(a[0], b[0]) < x1 + 5:
            P.append(f'<line class="edge" x1="{a[0]:.3f}" y1="{a[1]:.3f}" x2="{b[0]:.3f}" y2="{b[1]:.3f}"/>')
    for hx, hy, rot in holes:
        if not (x0 < hx < x1 and y0 < hy < y1):
            continue
        if math.dist((hx, hy), SW17) < 1:
            P.append(f'<g transform="translate({hx:.3f},{hy:.3f}) rotate({-rot})">'
                     f'<rect class="old" x="-6.95" y="-6.95" width="13.9" height="13.9"/></g>')
            continue
        P.append(f'<g transform="translate({hx:.3f},{hy:.3f}) rotate({-rot})">'
                 f'<rect class="hole" x="-6.95" y="-6.95" width="13.9" height="13.9"/>'
                 f'<rect class="cap" x="-9" y="-8.5" width="18" height="17"/></g>')
    P.append(f'<circle class="mod"  cx="{cx:.3f}" cy="{cy:.3f}" r="{MODULE_DIA/2:.3f}"/>')
    P.append(f'<circle class="open" cx="{cx:.3f}" cy="{cy:.3f}" r="{opening_dia/2:.3f}"/>')
    P.append(f'<circle class="sens" cx="{cx:.3f}" cy="{cy:.3f}" r="{SENSING_DIA/2:.3f}"/>')
    P.append(f'<text x="{x0+1.5}" y="{y0+3.5}">Cirque TM023023 in the 3w6 rev2 plate (right half, thumb area)</text>')
    P.append(f'<text x="{x0+1.5}" y="{y0+6.2}">blue = plate opening {opening_dia:.1f} mm   '
             f'orange = module {MODULE_DIA:.1f} mm   green = sensing {SENSING_DIA:.1f} mm</text>')
    P.append(f'<text x="{x0+1.5}" y="{y0+8.9}">red dashed = original SW17 switch cutout   '
             f'grey dashed = keycap envelopes</text>')
    P.append('</svg>')
    return '\n'.join(P)


def find_sw17_module(src):
    """Offset and extent of the Plate_Hole module sitting at the SW17 position.

    The plate's own hole is at (225.8, 94.15, rot 357) -- very slightly off the
    PCB's (225.759, 94.071) -- so it is located by proximity, not by literal
    coordinate match.
    """
    best = None
    for m in re.finditer(
            r'\(module (\S+) \(layer \S+\) \(tedit [^)]*\)(?: \(tstamp [^)]*\))?\s*\n\s*\(at ([-\d.]+) ([-\d.]+)(?: ([-\d.]+))?\)', src):
        if 'Plate_Hole' not in m.group(1):
            continue
        d = math.dist((float(m.group(2)), float(m.group(3))), SW17)
        if best is None or d < best[0]:
            best = (d, m.start())
    if best is None or best[0] > 1.0:
        raise SystemExit('could not locate the SW17 Plate_Hole module in the plate')
    start = best[1]
    depth, i = 0, start
    while True:                      # paren-match to the end of the module block
        if src[i] == '(':
            depth += 1
        elif src[i] == ')':
            depth -= 1
            if depth == 0:
                return start, i + 1
        i += 1


def apply_edit(src, centre, opening_dia):
    """Drop the SW17 Plate_Hole module and cut a circular opening instead."""
    cx, cy = centre
    a, b = find_sw17_module(src)
    new = src[:a].rstrip(' ') + src[b:].lstrip(' ')
    circ = (f'  (gr_circle (center {cx:.3f} {cy:.3f}) '
            f'(end {cx + opening_dia/2:.3f} {cy:.3f}) (layer Edge.Cuts) (width 0.05))\n')
    i = new.rindex('\n)')
    return new[:i] + '\n' + circ + new[i:]


def main():
    src, edge, holes = load_plate()
    print(f'loaded plate: {len(edge)} edge segments, {len(holes)} switch holes')
    slack, centre, ed, cd = solve(edge, holes)
    r_open, r_mod = OPENING_DIA/2, MODULE_DIA/2 + MODULE_TOL
    print(f'\nCirque TM023023: module {MODULE_DIA} +/-{MODULE_TOL} mm, sensing {SENSING_DIA} mm')
    print(f'plate opening:   {OPENING_DIA} mm, minimum web {MIN_WEB} mm\n')
    print(f'  centre          ({centre[0]:.2f}, {centre[1]:.2f})')
    print(f'  shift from SW17  {math.dist(centre, SW17):.2f} mm')
    print(f'  to board edge    {ed:.2f} mm   (need {r_open + MIN_WEB:.2f})  '
          f'slack {ed - r_open - MIN_WEB:+.2f}')
    print(f'  to keycap        {cd:.2f} mm   (need {r_mod:.2f})  slack {cd - r_mod:+.2f}')
    print(f'  worst-case slack {slack:+.2f} mm')
    if slack < 0:
        print('  *** DOES NOT FIT ***')

    os.makedirs(os.path.dirname(SVG), exist_ok=True)
    open(SVG, 'w').write(emit_svg(edge, holes, centre, OPENING_DIA))
    print(f'\nwrote {os.path.relpath(SVG, ROOT)}')
    print(f'\nKiCad Edge.Cuts geometry for the plate:')
    print(f'  (gr_circle (center {centre[0]:.3f} {centre[1]:.3f}) '
          f'(end {centre[0]+OPENING_DIA/2:.3f} {centre[1]:.3f}) (layer Edge.Cuts) (width 0.05))')
    print(f'  and delete the Plate_Hole module at (225.759, 94.071)')

    if '--apply' in sys.argv:
        content = apply_edit(src, centre, OPENING_DIA)   # build first ...
        with open(PLATE, 'w') as fh:                     # ... then truncate
            fh.write(content)
        print(f'\napplied to {os.path.relpath(PLATE, ROOT)}')


if __name__ == '__main__':
    main()
