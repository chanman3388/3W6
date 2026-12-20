#!/usr/bin/env python3
"""Write the Cirque tower as a footprint: Weteor:Cirque_Tower.

The printed tower (tools/make_carrier.py) bolts to the right PCB with three
M3 screws into heat-set inserts in its lugs. On the board it used to be four
loose things -- mounting holes H1..H3, a 'tower wall' keep-out and two sketch
outlines on User.Drawings. As one footprint they move together, like the
tenting puck does.

Origin = pad centre (make_right_plate.CENTRE on the board). Contents:
  - 3 x M3 NPTH holes at the lug centres (the stock MountingHole_3.2mm_M3
    pad and courtyard, copied)
  - a rule area under the tower wall: no footprints (tracks and copper are
    fine under printed plastic); the lugs' holes are cut out of it
  - F.Fab: the tower outline (ring + lugs), the 40 mm module and the ledge
    circle -- everything inside the ledge is open floor for the RP2040
Board-only and excluded from BOM/position files: it has no symbol.

    nix-shell --run 'python3 tools/make_tower_footprint.py'
"""
import glob, os, importlib.util
import pcbnew
from shapely.geometry import Point
from shapely.ops import unary_union

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
WETEOR = os.path.join(ROOT, 'pcb/part_library/weteor.pretty')
NAME = 'Cirque_Tower'
STD = (os.environ.get('KICAD_FOOTPRINT_DIR')
       or next(iter(sorted(glob.glob('/nix/store/*-kicad-footprints-*/share/kicad/footprints'))), None))


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, name + '.py'))
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m


mc = _load('make_carrier')
mm, V = pcbnew.FromMM, lambda x, y: pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y))

# same numbers make_rp2040_pcbs.py used for the loose items
R_LEDGE = mc.MODULE_DIA / 2 + mc.POCKET_CLR - 1.2          # 19.15
TOWER = mc.tower_profile()
LUGS = mc.lug_centres()
HOLE_KEEPOUT_R = 3.8                                        # M3 courtyard r 3.45 + margin
WALL = TOWER.difference(Point(0, 0).buffer(R_LEDGE, quad_segs=96)).difference(
    unary_union([Point(x, y).buffer(HOLE_KEEPOUT_R, quad_segs=24) for x, y in LUGS]))


def seg(fp, layer, x1, y1, x2, y2, w=0.1):
    s = pcbnew.PCB_SHAPE(fp, pcbnew.SHAPE_T_SEGMENT)
    s.SetLayer(layer); s.SetWidth(mm(w)); s.SetStart(V(x1, y1)); s.SetEnd(V(x2, y2))
    fp.Add(s)


def circle(fp, layer, r, w=0.1):
    s = pcbnew.PCB_SHAPE(fp, pcbnew.SHAPE_T_CIRCLE)
    s.SetLayer(layer); s.SetWidth(mm(w)); s.SetCenter(V(0, 0)); s.SetEnd(V(r, 0))
    fp.Add(s)


def ring(fp, layer, coords, w=0.1):
    c = list(coords)
    for (x1, y1), (x2, y2) in zip(c, c[1:]):
        seg(fp, layer, x1, y1, x2, y2, w)


def build():
    fp = pcbnew.FOOTPRINT(None)
    fp.SetFPID(pcbnew.LIB_ID('Weteor', NAME))
    fp.SetLibDescription('Cirque TM040040 tower (tools/make_carrier.py): 3 x M3 lugs, '
                         'footprint keep-out under the wall, open floor inside the ledge')
    fp.SetKeywords('cirque trackpad tower carrier mounting')
    fp.SetReference('TW**')
    fp.SetValue(NAME)
    fp.Reference().SetLayer(pcbnew.F_Fab); fp.Reference().SetPosition(V(0, -3))
    fp.Value().SetLayer(pcbnew.F_Fab); fp.Value().SetPosition(V(0, 3))
    fp.SetBoardOnly(True)
    fp.SetExcludedFromBOM(True)
    fp.SetExcludedFromPosFiles(True)
    fp.SetAttributes(fp.GetAttributes() | pcbnew.FP_EXCLUDE_FROM_BOM | pcbnew.FP_EXCLUDE_FROM_POS_FILES
                     | pcbnew.FP_BOARD_ONLY)

    hole = pcbnew.FootprintLoad(os.path.join(STD, 'MountingHole.pretty'), 'MountingHole_3.2mm_M3')
    hpad = list(hole.Pads())[0]
    crt = [g for g in hole.GraphicalItems() if g.GetLayer() == pcbnew.F_CrtYd]
    for x, y in LUGS:
        p = pcbnew.PAD(hpad)
        p.SetParent(fp)
        p.SetPosition(V(x, y))
        fp.Add(p)
        for g in crt:                       # its r=3.45 courtyard circle
            c = g.Duplicate(); c.SetParent(fp); c.Move(V(x, y)); fp.Add(c)

    ring(fp, pcbnew.F_Fab, TOWER.exterior.coords)
    circle(fp, pcbnew.F_Fab, mc.MODULE_DIA / 2)
    circle(fp, pcbnew.F_Fab, R_LEDGE)

    z = pcbnew.ZONE(fp)
    z.SetIsRuleArea(True)
    z.SetDoNotAllowFootprints(True)
    z.SetDoNotAllowTracks(False); z.SetDoNotAllowVias(False)
    z.SetDoNotAllowPads(False); z.SetDoNotAllowZoneFills(False)
    z.SetLayerSet(pcbnew.LSET.AllCuMask())
    z.SetZoneName('tower wall')
    ol = z.Outline(); ol.NewOutline()
    for x, y in list(WALL.exterior.coords)[:-1]:
        ol.Append(mm(x), mm(y))
    for hr in WALL.interiors:
        ol.NewHole()
        for x, y in list(hr.coords)[:-1]:
            ol.Append(mm(x), mm(y), -1, 0)
    fp.Add(z)
    return fp


if __name__ == '__main__':
    fp = build()
    pcbnew.FootprintSave(WETEOR, fp)
    print(f'wrote {WETEOR}/{NAME}.kicad_mod  ({len(LUGS)} M3 holes at '
          + ', '.join(f'({x:.3f}, {y:.3f})' for x, y in LUGS) + ')')
