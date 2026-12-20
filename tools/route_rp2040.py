#!/usr/bin/env python3
"""Autoroute the RP2040 boards with Freerouting, then fill the GND pours.

    nix-shell --run 'python3 tools/route_rp2040.py [--passes N]'

Input is what tools/make_rp2040_pcbs.py writes (placed + netted, unrouted
except for the stock tracks it kept). Output overwrites the same file, so
re-run make_rp2040_pcbs.py first to start over.

Rules (JLCPCB-safe, and sized for the RP2040's 0.4 mm-pitch QFN, whose
0.18 mm pads leave 0.22 mm gaps):
    Default   0.15 mm track, 0.15 mm clearance, 0.6/0.3 mm via
    Power     0.40 mm track (+5V, VBUS, +3V3, +1V1, GND)
The stock tracks that survived are deleted first and everything is routed
fresh: Freerouting 2.2.4 overflows its stack merging new traces into locked
old ones. --keep-stock tries it the other way anyway. This is a first pass for a human to tidy: USB
D+/D-, the crystal and QSPI deserve a look by eye.
"""
import glob, os, shutil, subprocess, sys, time
import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
# both halves live on the one project board; they are routed together
BOARDS = {'RL': os.path.join(ROOT, 'pcb/rp2040/3W6_RP2040.kicad_pcb')}
POWER = ['+5V', 'VBUS', '+3V3', '+1V1', 'GND']
mm = pcbnew.FromMM


def freerouting():
    exe = shutil.which('freerouting') or next(iter(sorted(glob.glob(
        '/nix/store/*-freerouting-*/bin/freerouting'))), None)
    if not exe:
        raise SystemExit('freerouting not found: nix-shell -p freerouting (or set PATH)')
    return exe


def set_rules(b):
    ds = b.GetDesignSettings()
    ns = ds.m_NetSettings
    d = ns.GetDefaultNetclass()
    d.SetTrackWidth(mm(0.15)); d.SetClearance(mm(0.15))
    d.SetViaDiameter(mm(0.6)); d.SetViaDrill(mm(0.3))
    p = pcbnew.NETCLASS('Power')
    p.SetTrackWidth(mm(0.4)); p.SetClearance(mm(0.15))
    p.SetViaDiameter(mm(0.6)); p.SetViaDrill(mm(0.3))
    ns.SetNetclass('Power', p)
    for n in POWER:                      # nets are /Left/... and /Right/...
        ns.SetNetclassPatternAssignment(f'*/{n}', 'Power')
    ns.RecomputeEffectiveNetclasses()
    ds.m_TrackMinWidth = mm(0.15)
    ds.m_MinClearance = mm(0.15)
    ds.m_ViasMinSize = mm(0.5)
    ds.m_MinThroughDrill = mm(0.3)
    b.SynchronizeNetsAndNetClasses(True)


def route(which, passes, fresh=False):
    path = BOARDS[which]
    work = os.path.join(ROOT, 'pcb/3w6/.route')
    os.makedirs(work, exist_ok=True)
    dsn = os.path.join(work, f'{which}.dsn')
    ses = os.path.join(work, f'{which}.ses')
    b = pcbnew.LoadBoard(path)
    set_rules(b)
    if fresh:
        # Freerouting 2.2.4 recurses without end in PolylineTrace.combine()
        # when new traces meet the locked stock ones (StackOverflowError,
        # whatever -Xss), so by default the old tracks go and it routes
        # everything, matrix included.
        for t in list(b.GetTracks()):
            b.Delete(t)
    else:
        for t in b.GetTracks():
            t.SetLocked(True)
    if not pcbnew.ExportSpecctraDSN(b, dsn):
        raise SystemExit('DSN export failed')
    if os.path.exists(ses):
        os.remove(ses)
    t0 = time.time()
    cmd = [freerouting(), '--gui.enabled=false', '-de', dsn, '-do', ses, '-mp', str(passes)]
    print('  ' + ' '.join(cmd))
    log = open(os.path.join(work, f'{which}.log'), 'w')
    r = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT,
                       timeout=int(os.environ.get('ROUTE_TIMEOUT', '1500')))
    if not os.path.exists(ses):
        raise SystemExit(f'freerouting produced no session (exit {r.returncode}); see {log.name}')
    print(f'  routed in {time.time() - t0:.0f} s')
    if not pcbnew.ImportSpecctraSES(b, ses):
        raise SystemExit('SES import failed')
    for t in b.GetTracks():
        t.SetLocked(False)
    pcbnew.ZONE_FILLER(b).Fill(b.Zones())
    pcbnew.SaveBoard(path, b)
    print(f'  wrote {os.path.relpath(path, ROOT)}')


if __name__ == '__main__':
    args = sys.argv[1:]
    passes = 40
    fresh = '--keep-stock' not in args
    args = [a for a in args if a != '--keep-stock']
    if '--passes' in args:
        i = args.index('--passes'); passes = int(args[i + 1]); del args[i:i + 2]
    for w in (args or ['RL']):
        print(f'{w}:')
        route(w, passes, fresh)
