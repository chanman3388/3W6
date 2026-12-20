#!/usr/bin/env python3
"""Can the parts inside the Cirque ring actually be routed as placed?

    nix-shell --run 'python3 tools/ring_route_test.py [--passes N]'

Takes the project PCB, keeps only what sits on the ring floor, and gives
every net that leaves the ring (USB, matrix, I2C, +5V, RUN) a stand-in pad on
the ring wall in the direction it really leaves -- so its escape still has
to compete for room with the decoupling caps. GND gets a B.Cu plane, as the
real board will. Then Freerouting has a go and the result is reported and
drawn (docs/rp2040/ring_route_test.png). Nothing in the project is changed.
"""
import glob, math, os, re, subprocess, sys, tempfile, time
import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PCB = os.path.join(ROOT, 'pcb/rp2040/3W6_RP2040.kicad_pcb')
CX, CY, R_FLOOR, R_EXIT = 240.46, 104.0, 19.15, 17.6
mm, MM = pcbnew.FromMM, pcbnew.ToMM


def V(x, y):
    return pcbnew.VECTOR2I(mm(x), mm(y))


def main(passes):
    import importlib.util
    spec = importlib.util.spec_from_file_location('rr', os.path.join(HERE, 'route_rp2040.py'))
    rr = importlib.util.module_from_spec(spec); spec.loader.exec_module(rr)
    b = pcbnew.LoadBoard(PCB)
    inside = lambda x, y: math.hypot(x - CX, y - CY) < R_FLOOR
    where = {}
    for fp in b.GetFootprints():
        for p in fp.Pads():
            if p.GetNetCode() > 0 and p.GetNetname().startswith('/Right/'):
                x, y = MM(p.GetPosition().x), MM(p.GetPosition().y)
                where.setdefault(p.GetNetname(), []).append((inside(x, y), x, y))
    exits = {}
    for n, ps in where.items():
        ins = [(x, y) for i, x, y in ps if i]
        outs = [(x, y) for i, x, y in ps if not i]
        if ins and outs and not n.endswith('/GND'):
            ox, oy = min(outs, key=lambda q: math.hypot(q[0] - CX, q[1] - CY))
            exits[n] = math.atan2(oy - CY, ox - CX)
    for fp in list(b.GetFootprints()):
        x, y = MM(fp.GetPosition().x), MM(fp.GetPosition().y)
        if not inside(x, y):
            b.Delete(fp)
    for t in list(b.GetTracks()):
        b.Delete(t)
    for z in list(b.Zones()):
        if not z.GetIsRuleArea():
            b.Delete(z)
    for d in list(b.GetDrawings()):
        if d.GetLayer() == pcbnew.Edge_Cuts:
            b.Delete(d)
    # ring floor as the board outline
    n = 96
    pts = [(CX + R_FLOOR * math.cos(2 * math.pi * k / n), CY + R_FLOOR * math.sin(2 * math.pi * k / n))
           for k in range(n + 1)]
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        s = pcbnew.PCB_SHAPE(b, pcbnew.SHAPE_T_SEGMENT)
        s.SetLayer(pcbnew.Edge_Cuts); s.SetWidth(mm(0.05))
        s.SetStart(V(x1, y1)); s.SetEnd(V(x2, y2)); b.Add(s)
    # stand-in exits, spread so two nets leaving the same way don't share a pad spot
    tp = os.path.join(os.path.dirname(glob.glob('/nix/store/*-kicad-footprints-*/share/kicad/footprints')[0]),
                      'footprints', 'TestPoint.pretty')
    used = []
    for k, (n, a) in enumerate(sorted(exits.items(), key=lambda kv: kv[1])):
        while any(abs(a - u) < 0.07 for u in used):
            a += 0.07
        used.append(a)
        fp = pcbnew.FootprintLoad(tp, 'TestPoint_Pad_D1.0mm')
        fp.SetReference(f'X{k + 1}')
        b.Add(fp)
        fp.SetPosition(V(CX + R_EXIT * math.cos(a), CY + R_EXIT * math.sin(a)))
        for p in fp.Pads():
            p.SetNet(b.FindNet(n))
    # GND plane on B.Cu
    z = pcbnew.ZONE(b)
    z.SetLayer(pcbnew.B_Cu)
    z.SetNet(b.FindNet('/Right/GND'))
    ol = z.Outline(); ol.NewOutline()
    for x, y in pts[:-1]:
        ol.Append(mm(x), mm(y))
    z.SetMinThickness(mm(0.25)); z.SetLocalClearance(mm(0.2))
    b.Add(z)
    pcbnew.ZONE_FILLER(b).Fill(b.Zones())
    work = tempfile.mkdtemp()
    test = os.path.join(work, 'ring.kicad_pcb')
    pcbnew.SaveBoard(test, b)
    rr.BOARDS['ring'] = test
    rr.route('ring', passes, fresh=True)
    r = subprocess.run(['kicad-cli', 'pcb', 'drc', '--format', 'json', '-o', os.path.join(work, 'drc.json'),
                        test], capture_output=True)
    import json
    d = json.load(open(os.path.join(work, 'drc.json')))
    un = d.get('unconnected_items', [])
    nets = sorted({i['description'].split('[')[1].split(']')[0] for u in un for i in u['items']
                   if '[' in i['description']})
    print(f'  exits: {len(exits)} nets leave the ring')
    print(f'  unrouted after {passes} passes: {len(un)}  {nets}')
    errs = [v for v in d['violations'] if v['severity'] == 'error' and v['type'] in ('clearance', 'shorting_items', 'tracks_crossing')]
    print(f'  copper errors: {len(errs)}')
    out = os.path.join(ROOT, 'docs/rp2040/ring_route_test.png')
    svg = os.path.join(work, 'r.svg')
    subprocess.run(['kicad-cli', 'pcb', 'export', 'svg', '--mode-single', '--exclude-drawing-sheet',
                    '--fit-page-to-board', '--layers', 'Edge.Cuts,B.Cu,F.Cu,F.Courtyard,F.Fab',
                    '-o', svg, test], check=True, capture_output=True)
    rsvg = next(iter(glob.glob('/nix/store/*-librsvg-*/bin/rsvg-convert')), 'rsvg-convert')
    subprocess.run([rsvg, '-b', 'white', '-w', '1400', svg, '-o', out], check=True)
    print(f'  wrote {os.path.relpath(out, ROOT)}')


if __name__ == '__main__':
    a = sys.argv[1:]
    main(int(a[a.index('--passes') + 1]) if '--passes' in a else 15)
