# Source this to get pcbnew, shapely and numpy on PYTHONPATH without nix-shell.
# Regenerate the shapely/numpy part with:
#   nix-shell -p python3Packages.shapely python3Packages.numpy --run 'echo $PYTHONPATH'
KICAD_PY=/nix/store/ys66872828bd1xrp66l8ldqwp025ixy5-kicad-base-10.0.4/lib/python3.13/site-packages
EXTRA_PY=$(cat "$(dirname "${BASH_SOURCE[0]}")/../.pypath" 2>/dev/null || true)
export PYTHONPATH="$KICAD_PY${EXTRA_PY:+:$EXTRA_PY}${PYTHONPATH:+:$PYTHONPATH}"
