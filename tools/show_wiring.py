#!/usr/bin/env python3
"""Show the wiring still to do on an RP2040 board: for every net, straight
lines joining the pieces that existing copper hasn't already joined (what
KiCad calls the ratsnest), coloured by group and labelled, over the board
drawing. Also prints the full netlist.

    nix-shell --run 'python3 tools/show_wiring.py [R|L] [--ring]'

Writes docs/rp2040/wiring_<side>[_ring].png. --ring zooms onto the pad.
"""
import math, os, re, subprocess, sys, tempfile, glob
import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BOARD = 'pcb/rp2040/3W6_RP2040.kicad_pcb'      # both halves; R/L picks the view
VIEW = {'R': (165.0, 20.0, 125.0, 115.0), 'L': (38.0, 20.0, 127.0, 102.0)}   # x, y, w, h
MM = pcbnew.ToMM

GROUPS = [   # (match, colour, width, label?)
    (lambda n: n == 'GND', '#9a9a9a', 0.10, False),
    (lambda n: n in ('+5V', 'VBUS'), '#d0021b', 0.30, True),
    (lambda n: n == '+3V3', '#f08c00', 0.25, True),
    (lambda n: n == '+1V1', '#8e44ad', 0.25, True),
    (lambda n: n.startswith('QSPI'), '#2a9d2a', 0.18, True),
    (lambda n: n.startswith('USB') or n.startswith('CC'), '#e0218a', 0.18, True),
    (lambda n: n.startswith('CIRQUE'), '#1f6fd1', 0.18, True),
    (lambda n: n.startswith(('XIN', 'XOUT')), '#8b5a2b', 0.18, True),
    (lambda n: n.startswith('I2C'), '#00897b', 0.18, True),
    (lambda n: n.lstrip('/').startswith(('Row', 'Col')), '#26a69a', 0.12, True),
    (lambda n: True, '#222222', 0.15, True),
]


def style(n):
    for m, col, w, lab in GROUPS:
        if m(n):
            return col, w, lab


def mst(pts):
    if len(pts) < 2:
        return []
    inside, edges = {0}, []
    while len(inside) < len(pts):
        best = None
        for i in inside:
            for j in range(len(pts)):
                if j in inside:
                    continue
                d = math.dist(pts[i], pts[j])
                if best is None or d < best[0]:
                    best = (d, i, j)
        edges.append((pts[best[1]], pts[best[2]]))
        inside.add(best[2])
    return edges


def islands(b):
    """(ref, pad) -> island id, joining pads through existing tracks/vias."""
    parent = {}

    def find(a):
        while parent.setdefault(a, a) != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def join(a, c):
        parent[find(a)] = find(c)

    pads = []
    for fp in b.GetFootprints():
        for p in fp.Pads():
            if p.GetNetCode() > 0:
                pads.append(((fp.GetReference(), p.GetNumber()), p))
    ends = []
    for t in b.GetTracks():
        key = ('T', id(t), t.m_Uuid.AsString())
        pts = [t.GetPosition()] if t.GetClass() == 'PCB_VIA' else [t.GetStart(), t.GetEnd()]
        for q in pts:
            ends.append((key, t.GetNetCode(), q))
        find(key)
    for i, (ka, na, qa) in enumerate(ends):
        for kb, nb, qb in ends[i + 1:]:
            if na == nb and abs(qa.x - qb.x) < 2000 and abs(qa.y - qb.y) < 2000:
                join(ka, kb)
    for kp, p in pads:
        find(kp)
        for k, n, q in ends:
            if n == p.GetNetCode() and p.HitTest(q):
                join(kp, k)
    return {kp: find(kp) for kp, _ in pads}


def island_links(groups):
    """MST over islands, each link drawn between their closest points."""
    if len(groups) < 2:
        return []
    inside, out = {0}, []
    while len(inside) < len(groups):
        best = None
        for i in inside:
            for j in range(len(groups)):
                if j in inside:
                    continue
                for a in groups[i]:
                    for c in groups[j]:
                        d = math.dist(a, c)
                        if best is None or d < best[0]:
                            best = (d, a, c, j)
        out.append((best[1], best[2]))
        inside.add(best[3])
    return out


def main():
    args = sys.argv[1:]
    ring = '--ring' in args
    side = next((a for a in args if a in VIEW), 'R')
    path = os.path.join(ROOT, BOARD)
    half = '/Right/' if side == 'R' else '/Left/'
    b = pcbnew.LoadBoard(path)
    nets = {}
    for fp in b.GetFootprints():
        for p in fp.Pads():
            n = p.GetNetname()
            if not n.startswith(half):
                continue
            n = n[len(half):]
            c = p.GetPosition()
            nets.setdefault(n, []).append((fp.GetReference(), p.GetNumber(), (MM(c.x), MM(c.y))))
    # netlist printout (nets with 2+ pads), ring parts first
    print(f'{side} board netlist (net: ref.pin ...)')
    for n in sorted(nets, key=lambda k: (k.startswith('/'), k)):
        ps = nets[n]
        if len(ps) < 2:
            continue
        uniq = sorted({f'{r}.{q}' for r, q, _ in ps})
        if len(uniq) > 14:
            uniq = uniq[:14] + [f'... (+{len(uniq) - 14})']
        print(f'  {n:14} {" ".join(uniq)}')

    tmp = tempfile.mkdtemp()
    svg = os.path.join(tmp, 'b.svg')
    subprocess.run(['kicad-cli', 'pcb', 'export', 'svg', '--mode-single', '--exclude-drawing-sheet',
                    '--fit-page-to-board', '--layers', 'Edge.Cuts,B.Cu,F.Cu,F.Courtyard,F.Fab,Dwgs.User',
                    '-o', svg, path], check=True, capture_output=True)
    s = open(svg).read()
    m = re.search(r'width="([\d.]+)mm" height="([\d.]+)mm" viewBox="0.0000 0.0000 ([\d.]+) ([\d.]+)"', s)
    bb = b.GetBoardEdgesBoundingBox()
    ox, oy = MM(bb.GetLeft()), MM(bb.GetTop())
    over = ['<g opacity="0.95">']
    labels = []
    comps = islands(b)
    for n, ps in nets.items():
        col, w, lab = style(n)
        # one point list per copper island already joined by existing tracks;
        # only the links BETWEEN islands still need wiring
        groups = {}
        for r, q, xy in ps:
            groups.setdefault(comps.get((r, q), (r, q)), []).append(xy)
        for (x1, y1), (x2, y2) in island_links(list(groups.values())):
            over.append(f'<line x1="{x1-ox:.3f}" y1="{y1-oy:.3f}" x2="{x2-ox:.3f}" y2="{y2-oy:.3f}" '
                        f'stroke="{col}" stroke-width="{w}" stroke-linecap="round"/>')
            if lab and math.dist((x1, y1), (x2, y2)) > 1.5:
                labels.append(((x1 + x2) / 2 - ox, (y1 + y2) / 2 - oy, n.lstrip('/'), col))
    for x, y, t, col in labels:
        over.append(f'<text x="{x:.2f}" y="{y:.2f}" font-size="{0.55 if ring else 1.2}" font-family="sans-serif" '
                    f'fill="{col}" stroke="white" stroke-width="0.08" paint-order="stroke" '
                    f'text-anchor="middle">{t}</text>')
    over.append('</g>')
    s = s.replace('</svg>', ''.join(over) + '</svg>')
    suffix = ''
    if ring and side == 'R':
        cx, cy = 240.46, 104.0
        s = s.replace(m.group(0), f'width="44mm" height="44mm" viewBox="{cx-22-ox:.3f} {cy-22-oy:.3f} 44 44"')
        suffix = '_ring'
    else:
        vx, vy, vw, vh = VIEW[side]
        s = s.replace(m.group(0), f'width="{vw}mm" height="{vh}mm" viewBox="{vx-ox:.3f} {vy-oy:.3f} {vw} {vh}"')
    open(svg, 'w').write(s)
    rsvg = next(iter(glob.glob('/nix/store/*-librsvg-*/bin/rsvg-convert')), 'rsvg-convert')
    out = os.path.join(ROOT, f'docs/rp2040/wiring_{side}{suffix}.png')
    subprocess.run([rsvg, '-b', 'white', '-w', '1600', svg, '-o', out], check=True)
    print(f'wrote {os.path.relpath(out, ROOT)}')


if __name__ == '__main__':
    main()
