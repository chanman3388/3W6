"""Shared helpers for reading the 3w6 plate panel outline.

The plate panel is a frame with the two half-plates held in it by breakaway
tabs. The Edge.Cuts geometry chains into several closed loops:

    loop 1 (367 pts)  the routed-away gap between/around the half-plates
    loop 2 (290 pts)  the outer panel frame
    loops 3-6         further cutouts

So a point is on plate material when it is inside the frame and outside every
other loop. Testing against loop 1 alone inverts the answer.
"""
import re, math
from collections import defaultdict


def read_loops(path, curve_segs=32):
    s = open(path).read()
    prims = []
    for a, b, c, d in re.findall(
            r'\(gr_line \(start ([-\d.]+) ([-\d.]+)\) \(end ([-\d.]+) ([-\d.]+)\) \(layer Edge\.Cuts\)', s):
        prims.append([(float(a), float(b)), (float(c), float(d))])
    for m in re.finditer(
            r'\(gr_curve \(pts ((?:\(xy [-\d.]+ [-\d.]+\) ?){4})\) \(layer Edge\.Cuts\)', s):
        p = [(float(x), float(y)) for x, y in re.findall(r'\(xy ([-\d.]+) ([-\d.]+)\)', m.group(1))]
        pts = [p[0]]
        for i in range(1, curve_segs + 1):
            t = i / curve_segs; mt = 1 - t
            pts.append((mt**3*p[0][0] + 3*mt*mt*t*p[1][0] + 3*mt*t*t*p[2][0] + t**3*p[3][0],
                        mt**3*p[0][1] + 3*mt*mt*t*p[1][1] + 3*mt*t*t*p[2][1] + t**3*p[3][1]))
        prims.append(pts)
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


def in_poly(poly, px, py):
    c = False
    for i in range(len(poly) - 1):
        ax, ay = poly[i]; bx, by = poly[i + 1]
        if (ay > py) != (by > py):
            if ax + (py - ay) * (bx - ax) / (by - ay) > px:
                c = not c
    return c


def poly_dist(poly, px, py):
    best = 1e9
    for i in range(len(poly) - 1):
        ax, ay = poly[i]; bx, by = poly[i + 1]
        dx, dy = bx - ax, by - ay
        L = dx*dx + dy*dy
        t = 0.0 if L == 0 else max(0.0, min(1.0, ((px-ax)*dx + (py-ay)*dy) / L))
        best = min(best, math.hypot(px - (ax + t*dx), py - (ay + t*dy)))
    return best


def on_material(loops, px, py):
    """Inside the frame (loop 2) and outside every other loop."""
    frame = loops[1]
    if not in_poly(frame, px, py):
        return False
    return not any(in_poly(L, px, py) for i, L in enumerate(loops) if i != 1)


def material_dist(loops, px, py):
    return min(poly_dist(L, px, py) for L in loops)
