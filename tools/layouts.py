"""Named Cirque layouts, so earlier designs can be rebuilt while iterating.

Pick one with CIRQUE_LAYOUT=<name> (default: below). Each layout's STLs go to
docs/cirque/mockup/<name>/. Any CIRQUE_* variable set explicitly still wins
over the preset, so a layout can be used as a starting point for a tweak:

    CIRQUE_LAYOUT=inboard python3 tools/make_plate_stl.py
    CIRQUE_LAYOUT=below CIRQUE_CENTRE=240.46,105 python3 tools/make_plate_stl.py
"""
import os

LAYOUTS = {
    # Dilemma-style: pad inboard of the index column, reached by an arc from
    # the middle-row home key. All three right thumbs kept.
    'inboard': {
        'CIRQUE_CENTRE':     '171.50,64.00',
        'CIRQUE_KEEP_SW17':  '1',
        'CIRQUE_LUG_ANGLES': '16,136,256',     # ring clears SW33 by 1.15 mm
    },
    # Pad below the alphas, centred on column 3 (spans ~cols 2-4); SW17, the
    # outer thumb, removed. 2 mm below the highest centre that clears the
    # bottom-row caps by 1 mm (102.0).
    'below': {
        'CIRQUE_CENTRE':     '240.46,104.00',
        'CIRQUE_KEEP_SW17':  '0',
        'CIRQUE_LUG_ANGLES': '60,180,300',     # >= 4.1 mm to every keycap
    },
}
DEFAULT = 'below'


def apply():
    """Fill in CIRQUE_* defaults from the chosen layout; return its name."""
    name = os.environ.get('CIRQUE_LAYOUT', DEFAULT)
    if name not in LAYOUTS:
        raise SystemExit(f'unknown CIRQUE_LAYOUT {name!r}; have {sorted(LAYOUTS)}')
    os.environ['CIRQUE_LAYOUT'] = name
    for k, v in LAYOUTS[name].items():
        os.environ.setdefault(k, v)
    return name


def out_dir(root):
    d = os.path.join(root, 'docs/cirque/mockup', apply())
    os.makedirs(d, exist_ok=True)
    return d
