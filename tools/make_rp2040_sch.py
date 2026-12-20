#!/usr/bin/env python3
"""Write the hierarchical schematic for the RP2040 project, from its PCB.

    nix-shell --run 'python3 tools/make_rp2040_pcbs.py && python3 tools/make_rp2040_sch.py'

pcb/rp2040/
    3W6_RP2040.kicad_sch    root: two sheet boxes, Left and Right
    Left.kicad_sch          PCA9555 expander, its LDO, left matrix, J2
    Right.kicad_sch         RP2040, flash, crystal, LDO, host USB, Cirque ZIF,
                            right matrix, J3, reset
    3W6_RP2040.kicad_pcb    updated in place: every footprint linked to its
                            symbol (so Update PCB from Schematic matches them
                            exactly), symbol-less ones (tenting puck, logos)
                            marked board-only

Every part becomes a standard KiCad library symbol whose pin numbers are the
footprint's pad numbers, and every pin gets a label with its net. The
labels are local to each sheet, so the halves' nets stay apart (/Left/GND vs
/Right/GND) and only meet through the link cable. That is a netlist drawn as
a schematic, not a hand-drawn one -- correct by construction, and checked:
the script exports the netlist with kicad-cli and compares it pad-for-pad
with the PCB, then runs ERC.
"""
import math, os, re, subprocess, sys, uuid, glob, json, tempfile
import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PROJECT = os.path.join(ROOT, 'pcb/rp2040')
NAME = '3W6_RP2040'
PCB = os.path.join(PROJECT, NAME + '.kicad_pcb')
SYMDIR = (os.environ.get('KICAD_SYMBOL_DIR')
          or next(iter(sorted(glob.glob('/nix/store/*-kicad-symbols-*/share/kicad/symbols'))), None))
NS = uuid.UUID('6d3c1b8e-3f0a-4c55-9a51-3w6000000000'.replace('3w6', '0f6'))
SCH_VERSION = '20260306'      # KiCad 10 (what `kicad-cli sch upgrade` writes)
MM = pcbnew.ToMM


def U(*parts):
    """Stable UUIDs, so regenerating doesn't churn the files."""
    return str(uuid.uuid5(NS, '/'.join(parts)))


# --- which library symbol each footprint gets --------------------------------
def symbol_for(ref, fpname):
    f = fpname.lower()
    if ref.startswith('U') and 'rp2040' in f:          return 'MCU_RaspberryPi:RP2040'
    if ref.startswith('U') and 'soic-8' in f:          return 'Memory_Flash:W25Q128JVS'
    if ref.startswith('U') and 'sot-666' in f:         return 'Power_Protection:USBLC6-2P6'
    if ref.startswith('U') and 'sot-23-6' in f:        return 'Power_Protection:USBLC6-2SC6'
    if ref.startswith('U') and 'sot-23-5' in f:        return 'Regulator_Linear:AP2112K-3.3'
    if ref.startswith('U') and 'tssop-24' in f:        return 'Interface_Expansion:PCA9555D'
    if ref.startswith('Y'):                            return 'Device:Crystal_GND24'
    if ref.startswith('C'):                            return 'Device:C'
    if ref.startswith('R'):                            return 'Device:R'
    if ref.startswith('D'):                            return 'Device:D'
    if ref.startswith('F'):                            return 'Device:Fuse'
    if ref.startswith('SW'):                           return 'Switch:SW_Push'
    if ref.startswith('JP'):                           return 'Jumper:SolderJumper_2_Open'
    if ref.startswith('TP'):                           return 'Connector:TestPoint'
    if ref.startswith('J') and 'usb-c' in f:           return 'Connector:USB_C_Receptacle_USB2.0_16P'
    if ref.startswith('J') and 'fh12' in f:            return 'Connector_Generic_MountingPin:Conn_01x12_MountingPin'
    if ref.startswith('J') and '1x03' in f:            return 'Connector_Generic:Conn_01x03'
    if ref.startswith('H'):                            return 'Mechanical:MountingHole'
    return None                                         # board-only (puck, logos, ...)


# --- library symbols ---------------------------------------------------------
def sexpr_block(s, start):
    d, i = 0, start
    while True:
        c = s[i]
        if c == '"':
            i += 1
            while s[i] != '"':
                i += 2 if s[i] == '\\' else 1
        elif c == '(':
            d += 1
        elif c == ')':
            d -= 1
            if d == 0:
                return s[start:i + 1]
        i += 1


_libcache = {}


def children(blk):
    """Depth-1 sub-expressions of an s-expression, as text."""
    out, i, d = [], 1, 0
    while i < len(blk) - 1:
        c = blk[i]
        if c == '"':
            i += 1
            while blk[i] != '"':
                i += 2 if blk[i] == '\\' else 1
        elif c == '(':
            sub = sexpr_block(blk, i)
            out.append(sub)
            i += len(sub)
            continue
        i += 1
    return out


def lib_symbol(lib_id):
    """The symbol's s-expression with its top-level name set to the full
    lib_id (as schematics embed it), flattened if it 'extends' a parent:
    the parent's body and pins under the child's name and properties."""
    lib, name = lib_id.split(':')
    if lib not in _libcache:
        _libcache[lib] = open(os.path.join(SYMDIR, lib + '.kicad_sym')).read()
    s = _libcache[lib]
    m = re.search(r'\n\t\(symbol "%s"\s' % re.escape(name), s)
    if not m:
        raise SystemExit(f'{lib_id} not in library')
    blk = sexpr_block(s, m.start() + 2)
    kids = children(blk)
    ext = next((k for k in kids if k.startswith('(extends ')), None)
    if ext is None:
        return f'(symbol "{lib_id}" ' + ' '.join(kids) + ')'
    pname = re.match(r'\(extends "([^"]+)"\)', ext).group(1)
    parent = lib_symbol(f'{lib}:{pname}')
    pk = children(parent)
    props = [k for k in kids if k.startswith('(property ')]
    keep = [k for k in pk if not k.startswith('(property ') and not k.startswith('(symbol ')]
    units = [k.replace(f'(symbol "{pname}_', f'(symbol "{name}_', 1)
             for k in pk if k.startswith('(symbol ')]
    return f'(symbol "{lib_id}" ' + ' '.join(keep + props + units) + ')'


def pins_of(symtext):
    """[(number, x, y, angle, length, etype)] for unit 1 / common."""
    out = []
    for m in re.finditer(r'\(symbol "[^"]*_(\d+)_(\d+)"', symtext):
        unit, style = int(m.group(1)), int(m.group(2))
        if unit not in (0, 1) or style not in (0, 1):
            continue
        sub = sexpr_block(symtext, m.start())
        for pm in re.finditer(r'\(pin (\w+) \w+', sub):
            pb = sexpr_block(sub, pm.start())
            at = re.search(r'\(at ([-\d.]+) ([-\d.]+) ([-\d.]+)\)', pb)
            ln = re.search(r'\(length ([-\d.]+)\)', pb)
            num = re.search(r'\(number "([^"]*)"', pb).group(1)
            out.append((num, float(at.group(1)), float(at.group(2)), float(at.group(3)),
                        float(ln.group(1)) if ln else 2.54, pm.group(1)))
    return out


def bbox_of(symtext, pins):
    xs, ys = [], []
    for m in re.finditer(r'\((?:start|end|xy|at|center) ([-\d.]+) ([-\d.]+)', symtext):
        xs.append(float(m.group(1))); ys.append(float(m.group(2)))
    for _, x, y, *_ in pins:
        xs.append(x); ys.append(y)
    return min(xs), min(ys), max(xs), max(ys)


# --- schematic text ----------------------------------------------------------
def fx(v):
    return f'{round(v / 1.27) * 1.27:.4f}'.rstrip('0').rstrip('.')


def prop(name, val, x, y, hide=False, ang=0, just=None):
    j = f' (justify {just})' if just else ''
    return (f'(property "{name}" "{val}" (at {x:.3f} {y:.3f} {ang}) '
            f'(effects (font (size 1.27 1.27)){j}){" (hide yes)" if hide else ""})')


def wire(x1, y1, x2, y2, key):
    return (f'(wire (pts (xy {x1:.3f} {y1:.3f}) (xy {x2:.3f} {y2:.3f})) '
            f'(stroke (width 0) (type default)) (uuid "{U("wire", key)}"))')


STUB = 2.54                      # wire from each pin end to its label
CHAR = 1.15                      # label width per character, 1.27 mm font (generous)
# unit vector, in sheet coordinates (y down), for a label angle
DIRS = {0: (1, 0), 90: (0, -1), 180: (-1, 0), 270: (0, 1)}


def layout(st, pins, nets, texts=('',)):
    """Where everything of one symbol goes, relative to its origin (sheet
    coordinates, y down): per-pin (end, stub end, label angle), the extent
    of body + stubs + labels, and where Reference/Value sit so they clear
    the labels."""
    bx0, by0, bx1, by1 = bbox_of(st, pins)
    top, bot = -by1, -by0                       # body, sheet y
    ex = [bx0, top, bx1, bot]
    conns, seen, sides = [], set(), set()
    for n, px, py, ang, ln, et in pins:
        gx, gy = px, -py
        if (round(gx, 3), round(gy, 3)) in seen:    # stacked pins: one connection
            continue
        seen.add((round(gx, 3), round(gy, 3)))
        la = int((ang + 180) % 360)
        dx, dy = DIRS[la]
        netn = nets.get(n)
        if netn:
            sides.add('v' if dy else 'h')
            reach = STUB + CHAR * len(netn) + 1.0
            x2, y2 = gx + dx * reach, gy + dy * reach
            ex = [min(ex[0], gx, x2 - (1.6 if dy else 0)), min(ex[1], gy, y2 - (0 if dy else 1.8)),
                  max(ex[2], gx, x2 + (0.4 if dy else 0)), max(ex[3], gy, y2 + (0 if dy else 0.4))]
        else:
            ex = [min(ex[0], gx - 1), min(ex[1], gy - 1), max(ex[2], gx + 1), max(ex[3], gy + 1)]
        conns.append((n, gx, gy, la, netn))
    if sides == {'v'}:          # R, C, fuse...: labels above/below, text to the right
        fields = [(bx1 + 1.27, -1.27, 'left'), (bx1 + 1.27, 1.27, 'left')]
        ex[2] = max(ex[2], bx1 + 1.27 + CHAR * max(len(t) for t in texts))
    else:                       # text above and below everything
        fields = [((bx0 + bx1) / 2, ex[1] - 1.27, None), ((bx0 + bx1) / 2, ex[3] + 2.54, None)]
        ex[1] -= 2.54
        ex[3] += 3.81
        half = CHAR * max(len(t) for t in texts) / 2
        ex[0] = min(ex[0], (bx0 + bx1) / 2 - half)
        ex[2] = max(ex[2], (bx0 + bx1) / 2 + half)
    return conns, ex, fields


def label(text, x, y, ang, key):
    just = 'left' if ang in (0, 90) else 'right'
    return (f'(label "{text}" (at {x:.3f} {y:.3f} {ang}) (fields_autoplaced yes) '
            f'(effects (font (size 1.27 1.27)) (justify {just} bottom)) (uuid "{U("lbl", key)}"))')


def write_sheet(sheet, parts, root_uuid, sheet_uuid, path):
    """parts: [(ref, lib_id, value, footprint, {pad: net})]"""
    libs, body = {}, []
    # pack symbols in rows, ICs and connectors first, matrix last
    order = lambda p: ({'U': 0, 'J': 1, 'Y': 2, 'F': 3, 'R': 4, 'C': 5, 'JP': 4, 'TP': 6, 'H': 9}
                       .get(re.match(r'[A-Z]+', p[0]).group(0), 8),
                       int(re.sub(r'\D', '', p[0]) or 0))
    x0, y0, x, y, rowh, width = 25.4, 25.4, 25.4, 25.4, 0.0, 560.0
    for ref, lib_id, val, fpid, nets in sorted(parts, key=order):
        if lib_id not in libs:
            libs[lib_id] = lib_symbol(lib_id)
        st = libs[lib_id]
        pins = pins_of(st)
        conns, (ex0, ey0, ex1, ey1), fields = layout(st, pins, nets, (ref, val))
        w, h = ex1 - ex0, ey1 - ey0
        if x + w > width:
            x, y, rowh = x0, y + rowh + 5.08, 0.0
        sx, sy = float(fx(x - ex0)), float(fx(y - ey0))
        x += w + 5.08
        rowh = max(rowh, h)
        su = U(sheet, ref)
        (rx, ry, rj), (vx, vy, vj) = fields
        body.append(
            f'(symbol (lib_id "{lib_id}") (at {sx:.3f} {sy:.3f} 0) (unit 1) '
            f'(exclude_from_sim no) (in_bom yes) (on_board yes) (dnp no) (uuid "{su}") '
            + prop('Reference', ref, sx + rx, sy + ry, just=rj)
            + prop('Value', val, sx + vx, sy + vy, just=vj)
            + prop('Footprint', fpid, sx, sy, hide=True)
            + prop('Datasheet', '', sx, sy, hide=True)
            + ''.join(f'(pin "{n}" (uuid "{U(sheet, ref, "pin", n)}"))' for n, *_ in pins)
            + f'(instances (project "{NAME}" (path "/{root_uuid}/{sheet_uuid}" '
              f'(reference "{ref}") (unit 1)))))')
        for n, px, py, la, netn in conns:
            gx, gy = sx + px, sy + py
            if netn:
                dx, dy = DIRS[la]
                lx, ly = gx + dx * STUB, gy + dy * STUB
                body.append(wire(gx, gy, lx, ly, f'{sheet}/{ref}/{n}'))
                body.append(label(netn, lx, ly, la, f'{sheet}/{ref}/{n}'))
            else:
                body.append(f'(no_connect (at {gx:.3f} {gy:.3f}) (uuid "{U("nc", sheet, ref, n)}"))')
    # power flags so ERC knows these supplies are driven from off-sheet
    flags = sorted({n for _, _, _, _, nets in parts for n in nets.values()} & {'GND', '+5V', 'VBUS'})
    if flags:
        st = libs.setdefault('power:PWR_FLAG', lib_symbol('power:PWR_FLAG'))
        for i, n in enumerate(flags):
            fref = f'#FLG{"L" if sheet == "Left" else "R"}{i + 1:02d}'
            fx_, fy_ = 25.4 + i * 20.32, float(fx(y + rowh + 25.4))
            px, py = pins_of(st)[0][1:3]
            body.append(
                f'(symbol (lib_id "power:PWR_FLAG") (at {fx_:.3f} {fy_:.3f} 0) (unit 1) '
                f'(exclude_from_sim no) (in_bom yes) (on_board yes) (dnp no) (uuid "{U(sheet, "flag", n)}") '
                + prop('Reference', fref, fx_, fy_ - 5, hide=True)
                + prop('Value', 'PWR_FLAG', fx_, fy_ - 3)
                + prop('Footprint', '', fx_, fy_, hide=True) + prop('Datasheet', '', fx_, fy_, hide=True)
                + f'(pin "1" (uuid "{U(sheet, "flag", n, "pin")}"))'
                + f'(instances (project "{NAME}" (path "/{root_uuid}/{sheet_uuid}" '
                  f'(reference "{fref}") (unit 1)))))')
            body.append(label(n, fx_ + px, fy_ - py, 270, f'{sheet}/flag/{n}'))
    txt = (f'(kicad_sch (version {SCH_VERSION}) (generator "eeschema") (generator_version "10.0") '
           f'(uuid "{U("file", sheet)}") (paper "A2") '
           f'(title_block (title "3W6 RP2040 -- {sheet} half") '
           f'(comment 1 "Generated by tools/make_rp2040_sch.py from the PCB: one label per pin.")) '
           f'(lib_symbols {" ".join(libs.values())}) '
           + '\n'.join(body) + ')\n')
    open(path, 'w').write(txt)


def write_root(path, root_uuid, sheets):
    out = []
    for i, (name, su) in enumerate(sheets):
        x = 30.48 + i * 76.2
        out.append(
            f'(sheet (at {x} 50.8) (size 50.8 25.4) (fields_autoplaced yes) '
            f'(stroke (width 0.1524) (type solid)) (fill (color 0 0 0 0.0000)) (uuid "{su}") '
            f'(property "Sheetname" "{name}" (at {x} 50.0 0) (effects (font (size 1.27 1.27)) (justify left bottom))) '
            f'(property "Sheetfile" "{name}.kicad_sch" (at {x} 76.8 0) (effects (font (size 1.27 1.27)) (justify left top))) '
            f'(instances (project "{NAME}" (path "/{root_uuid}" (page "{i + 2}")))))')
    note = ('(text "Two boards in one project: the halves are joined only by the USB-C link '
            'cable (J2 on the left, J3 on the right: VBUS, GND, SDA, SCL). Their nets are kept '
            'per sheet on purpose." (exclude_from_sim no) (at 30.48 30.48 0) '
            '(effects (font (size 1.5 1.5)) (justify left bottom)) (uuid "%s"))' % U('note'))
    txt = (f'(kicad_sch (version {SCH_VERSION}) (generator "eeschema") (generator_version "10.0") '
           f'(uuid "{root_uuid}") (paper "A4") (title_block (title "3W6 RP2040 + Cirque")) '
           f'(lib_symbols) {note} ' + ' '.join(out)
           + ' (sheet_instances (path "/" (page "1"))))\n')
    open(path, 'w').write(txt)


def main():
    b = pcbnew.LoadBoard(PCB)
    # Nets that reach only one symbol pin connect nothing: the link
    # connectors' CC/SBU pads, USB shields, and the stock board's spare
    # diodes D40/D43/D44/D50/D52 whose pads go nowhere. Clear them so they
    # are plain no-connects in both the schematic and the PCB.
    reach = {}
    for fp in b.GetFootprints():
        for p in fp.Pads():
            if p.GetNetCode() > 0 and p.GetNumber():
                reach.setdefault(p.GetNetname(), set()).add((fp.GetReference(), p.GetNumber()))
    lone = {n for n, s_ in reach.items() if len(s_) == 1}
    for fp in b.GetFootprints():
        for p in fp.Pads():
            if p.GetNetname() in lone:
                p.SetNetCode(0)
    for t in list(b.GetTracks()):
        if t.GetNetname() in lone:
            b.Delete(t)
    print(f'  cleared {len(lone)} single-pin nets')
    root_uuid = U('root')
    sheets = {s: U('sheet', s) for s in ('Left', 'Right')}
    parts = {'Left': [], 'Right': []}
    board_only = []
    for fp in b.GetFootprints():
        ref = fp.GetReference()
        fpid = f'{fp.GetFPID().GetLibNickname().wx_str()}:{fp.GetFPID().GetLibItemName().wx_str()}'
        lib_id = symbol_for(ref, fpid)
        if lib_id is None or ref.startswith('REF') or ref.startswith('#'):
            board_only.append(fp)
            continue
        side = 'Right' if MM(fp.GetPosition().x) >= 165.0 else 'Left'
        nets = {}
        for p in fp.Pads():
            n = p.GetNetname()
            if p.GetNumber() and n:
                nets[p.GetNumber()] = n.split('/', 2)[2] if n.startswith('/') else n
        parts[side].append((ref, lib_id, fp.GetValue(), fpid, nets))
        fp.SetPath(pcbnew.KIID_PATH(f'/{sheets[side]}/{U(side, ref)}'))
        fp.SetSheetname(side)
        fp.SetSheetfile(f'{side}.kicad_sch')
    for fp in board_only:
        fp.SetBoardOnly(True)
    pcbnew.SaveBoard(PCB, b)
    for s in ('Left', 'Right'):
        write_sheet(s, parts[s], root_uuid, sheets[s], os.path.join(PROJECT, f'{s}.kicad_sch'))
        print(f'  {s}.kicad_sch: {len(parts[s])} symbols')
    write_root(os.path.join(PROJECT, NAME + '.kicad_sch'), root_uuid, list(sheets.items()))
    for f in ('Left', 'Right', NAME):     # re-save in KiCad's own layout
        r = subprocess.run(['kicad-cli', 'sch', 'upgrade', '--force',
                            os.path.join(PROJECT, f + '.kicad_sch')], capture_output=True, text=True)
        if r.returncode:
            raise SystemExit(f'{f}.kicad_sch did not load:\n{r.stdout}{r.stderr}')
    with open(os.path.join(PROJECT, 'fp-lib-table'), 'w') as f:
        f.write('(fp_lib_table (version 7)\n'
                '  (lib (name "Weteor")(type "KiCad")(uri "${KIPRJMOD}/../part_library/weteor.pretty")(options "")(descr ""))\n)\n')
    print(f'  board-only (no symbol): {sorted(fp.GetReference() + ":" + fp.GetFPID().GetLibItemName().wx_str() for fp in board_only)}')
    verify(b)


def verify(b):
    """Schematic netlist vs PCB pads, then ERC."""
    tmp = tempfile.mkdtemp()
    net = os.path.join(tmp, 'n.net')
    r = subprocess.run(['kicad-cli', 'sch', 'export', 'netlist', '--format', 'kicadsexpr',
                        '-o', net, os.path.join(PROJECT, NAME + '.kicad_sch')], capture_output=True, text=True)
    if r.returncode:
        raise SystemExit('netlist export failed:\n' + r.stdout + r.stderr)
    s = re.sub(r'\s+', ' ', open(net).read())    # KiCad 10 writes it multi-line
    sch = {}
    for m in re.finditer(r'\(net \(code "?\d+"?\) \(name "([^"]*)"\)', s):
        blk = sexpr_block(s, m.start())
        for ref, pin in re.findall(r'\(node \(ref "([^"]+)"\) \(pin "([^"]+)"', blk):
            sch[(ref, pin)] = m.group(1)
    pcb = {}
    for fp in b.GetFootprints():
        for p in fp.Pads():
            if p.GetNumber() and p.GetNetname():
                pcb[(fp.GetReference(), p.GetNumber())] = p.GetNetname()
    bad = [(k, pcb.get(k), sch.get(k)) for k in sorted(set(pcb) | set(sch))
           if not k[0].startswith('#') and pcb.get(k) != sch.get(k)
           and not (sch.get(k, '').startswith('unconnected') and k not in pcb)]
    print(f'  netlist check: {len(pcb)} PCB pads, {len(bad)} mismatches')
    for k, a, c in bad[:15]:
        print(f'    {k[0]}.{k[1]}: pcb {a!r} vs sch {c!r}')
    erc = os.path.join(tmp, 'erc.json')
    subprocess.run(['kicad-cli', 'sch', 'erc', '--format', 'json', '-o', erc,
                    os.path.join(PROJECT, NAME + '.kicad_sch')], capture_output=True)
    if os.path.exists(erc):
        from collections import Counter
        d = json.load(open(erc))
        c = Counter((v['type'], v['severity']) for sh in d.get('sheets', []) for v in sh.get('violations', []))
        print(f'  ERC: {dict(c) or "clean"}')
    return bad


if __name__ == '__main__':
    main()
