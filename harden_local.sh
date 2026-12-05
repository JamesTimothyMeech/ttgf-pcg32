#!/bin/bash
# harden_local.sh -- run Tiny Tapeout's three GitHub checks on this machine, for GF180.
#
#   1. gds       LibreLane 3.0.14 turns the Verilog into a gf180mcuD layout (GDS)
#   2. gl_test   the cocotb tests run again, on the routed gate-level netlist
#   3. precheck  Tiny Tapeout's rule checks on the final GDS
#
# It works on a copy of this repo in ./harden (ignored by git), because TT's
# tools expect the project to be its own git repository.
#
# Needs Docker, iverilog, and a venv with uv and test/requirements.txt installed
# (COCOTB_VENV, default ../pcg-project/.venv).
# The first run makes .venv-tt (Python 3.13, TT's tools, LibreLane) and
# downloads the LibreLane image (~7.5 GB) and the gf180mcu PDK.
set -euo pipefail
cd "$(dirname "$0")"
ROOT=$(pwd)
WORK="$ROOT/harden/tt"

TOOLS_REF=53ac72e                                       # tt-support-tools main, 2026-12
PRECHECK_PDK=e8daeda73ca8f5814dbc0b11d1d05802251a3750   # gf180mcu version the precheck uses
COCOTB_VENV=${COCOTB_VENV:-$ROOT/../pcg-project/.venv}  # a venv with cocotb and uv

echo "== 0. Copy the project to $WORK"
mkdir -p "$WORK"
if [ -d "$WORK/.git" ]; then
    echo "$WORK already exists: move it out of the way first."; exit 1
fi
cp -r info.yaml LICENSE docs src test "$WORK/"
rm -rf "$WORK/test/sim_build" "$WORK/test/results.xml"
cd "$WORK"
git init -q
git add -A
git -c user.name=local -c user.email=local@localhost commit -q -m "local hardening run"
git clone -q https://github.com/TinyTapeout/tt-support-tools tt
git -C tt checkout -q "$TOOLS_REF"

if [ ! -x "$ROOT/.venv-tt/bin/python" ]; then
    echo "== Making .venv-tt: Python 3.13, TT's tools and LibreLane (first run only)"
    "$COCOTB_VENV/bin/uv" venv -q --python 3.13 "$ROOT/.venv-tt"
    "$COCOTB_VENV/bin/uv" pip install -q --python "$ROOT/.venv-tt/bin/python" \
        -r tt/requirements.txt librelane==3.0.14
fi

echo "== 1. gds: LibreLane builds the layout"
source "$ROOT/.venv-tt/bin/activate"
python tt/tt_tool.py --create-user-config --pdk gf180mcuD
python tt/tt_tool.py --harden --pdk gf180mcuD
python tt/tt_tool.py --print-stats --pdk gf180mcuD
python tt/tt_tool.py --create-tt-submission --pdk gf180mcuD
deactivate

echo "== 2. gl_test: cocotb tests on the routed netlist"
PDK_VERSION=$(python3 -c "import json; print(json.load(open('tt_submission/pdk.json'))['PDK_VERSION'])")
# Use the caller's PDK_ROOT if set (LibreLane hardened with it), else where LibreLane put the PDK.
export PDK_ROOT="${PDK_ROOT:-$HOME/.ciel/ciel/gf180mcu/versions/$PDK_VERSION}"
cp runs/wokwi/final/pnl/*.pnl.v test/gate_level_netlist.v
source "$COCOTB_VENV/bin/activate"
(cd test && make GATES=yes)

echo "== 3. precheck: Tiny Tapeout's rule checks on the GDS"
# As tt-gds-action/precheck@ttgf26c does it: ciel installs the PDK version the
# precheck pins, and the checks run in nix-shell with tt/precheck/default.nix
# (KLayout 0.30.8, Magic) plus pip's tt/precheck/requirements.txt. No Nix here,
# so the same default.nix runs in the nixos/nix image. The extra packages are
# ones the GitHub Ubuntu runner has outside Nix: Python, pmap, libstdc++.
"$ROOT/.venv-tt/bin/ciel" enable --pdk-family gf180mcu --pdk-root "$HOME/.ciel-precheck" "$PRECHECK_PDK"
GDS=$(ls "$WORK"/tt_submission/*.gds)
docker run --rm -v "$WORK:$WORK" -v "$HOME/.ciel-precheck:/home/runner/pdk" \
    -e PDK_ROOT=/home/runner/pdk -e PDK=gf180mcuD -w "$WORK/tt/precheck" nixos/nix:2.24.10 \
    nix-shell -E 'let base = import ./default.nix {};
                      pkgs = import (fetchTarball "https://github.com/NixOS/nixpkgs/archive/cee01fe2c16da2d972b56c595d96b53fdd8ecc3f.tar.gz") {};
                  in base.overrideAttrs (o: { buildInputs = o.buildInputs ++ [ pkgs.python311 pkgs.procps pkgs.git ];
                                              LD_LIBRARY_PATH = "${pkgs.stdenv.cc.cc.lib}/lib"; })' \
    --run "python3 -m venv /tmp/venv && . /tmp/venv/bin/activate && pip install -q -r requirements.txt &&
           python precheck.py --gds '$GDS' --tech gf180mcuD; status=\$?;
           chown -R $(id -u):$(id -g) '$WORK'; exit \$status" \
    || { echo "== precheck FAILED"; exit 1; }
cat tt/precheck/reports/results.md
grep -q '❌' tt/precheck/reports/results.md && { echo "== precheck FAILED"; exit 1; }
echo "== All three checks passed. Layout, logs and reports are in $WORK"
