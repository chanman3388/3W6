#!/usr/bin/env python3
"""One STL with the right half assembled in place, for checking by eye.

The individual mocks are each written in their own frame (tower and module
centred on the origin, plate in board coordinates), so putting them together
in a viewer means placing them by hand -- and a hand rotation is enough to
move the module's connector to the wrong clock position. This writes them
already assembled, in board coordinates, so nothing has to be placed:

    PCB      the RP2040 board outline, 1.6 mm, top face at z = 0
    plate    tools/make_plate_stl.py, on the PCB
    tower    tools/make_carrier.py, screwed to the PCB at the pad centre
    module   the TM040040 mock seated on the tower ledge (top flush, 9.50)
    J4, U3   the ZIF (2.0 mm) and RP2040 (0.9 mm) as plain blocks

Viewed from above with +y away from you (STL convention), the keys are at
the top, and the module's connector sits at 6 o'clock, just inside the
tower's single bottom lug.

Run inside nix-shell (needs pcbnew + shapely).
"""
import os, importlib.util
from shapely.geometry import box
from shapely.affinity import rotate, translate

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, name + '.py'))
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m


rp = _load('make_rp2040_pcbs')       # loads layouts, plate, carrier with the same env
mc, ps = rp.mc, rp.ps
CX, CY = rp.CX, rp.CY
PCB_T = 1.6


def moved(tris, dx=0.0, dy=0.0, dz=0.0):
    return [[(x + dx, y + dy, z + dz) for x, y, z in t] for t in tris]


def block(poly, z0, z1):
    return mc.stack([(poly, z0, z1)])


def zif_body():
    """FH12 body from the KiCad footprint's fab outline (local x +/-4.55,
    y -1.2..4.4), placed and rotated exactly as make_rp2040_pcbs places J4."""
    ox, oy, _, _ = rp.ffc_zif()
    local = box(-4.55, -1.2, 4.55, 4.4)
    return translate(rotate(local, -rp.ZIF_ROT, origin=(0, 0)), CX + ox, CY + oy)


def build():
    _, pcb = rp.right_outlines()
    plate_tris, _ = ps.build()
    tower = moved(mc.carrier_tower(), CX, CY)
    # the mock is built with its connector from z=0 and the PCB rim at
    # COMP_HEIGHT; seated, that rim sits on the ledge at TOWER_H - TOWER_SEAT
    seat = mc.TOWER_H_RING - mc.TOWER_SEAT
    module = moved(mc.cirque_module(), CX, CY, seat - mc.COMP_HEIGHT)
    u3 = translate(box(-3.5, -3.5, 3.5, 3.5), CX, CY)
    return {
        'pcb': block(pcb, -PCB_T, 0.0),
        'plate': plate_tris,
        'tower': tower,
        'module': module,
        'zif': block(zif_body(), 0.0, 2.0),
        'rp2040': block(u3, 0.0, 0.9),
    }


if __name__ == '__main__':
    parts = build()
    out = os.path.join(_load('layouts').out_dir(ROOT), 'assembly.stl')
    tris = [t for v in parts.values() for t in v]
    n = mc.write_stl(out, tris, 'right_half_assembly')
    print(f'  {os.path.relpath(out, ROOT)}: {n} tris ({", ".join(parts)})')
    cx, cy = mc.CONN_X, mc.CONN_Y
    print(f'  module connector at pad centre {cx:+.1f}, {cy:+.1f} '
          f'(board {CX + cx:.1f}, {CY + cy:.1f}) -- {mc.CONN_CLOCK:.0f} deg clockwise from top, seen from above')
