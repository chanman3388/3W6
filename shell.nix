# Development environment for the Cirque conversion work.
#
#   nix-shell            # drops you in with kicad-cli, pcbnew, shapely, numpy
#
# tools/env.sh is the lighter alternative when you only want PYTHONPATH set
# on an existing shell, but it caches nix store paths that garbage collection
# will eventually remove. This file is the durable version; run
# `nix-shell --run 'tools/gcroot.sh'` to pin it against GC.
{ pkgs ? import <nixpkgs> { } }:

pkgs.mkShell {
  name = "3w6-cirque";

  buildInputs = with pkgs; [
    kicad                      # kicad-cli: drc, render, export; plus the pcbnew python module
    (python3.withPackages (ps: with ps; [
      shapely                  # polygon booleans for the board outline work
      numpy
    ]))
  ];

  shellHook = ''
    export PYTHONPATH="${pkgs.kicad.base}/lib/python3.13/site-packages''${PYTHONPATH:+:$PYTHONPATH}"
    echo "3w6-cirque env: kicad $(kicad-cli version 2>/dev/null), python $(python3 -V 2>&1 | cut -d' ' -f2)"
  '';
}
