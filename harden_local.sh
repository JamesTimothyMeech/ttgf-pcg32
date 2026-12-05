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
# The first run makes .venv-tt311 (Python 3.11 as in CI, TT's tools, LibreLane) and
# downloads the LibreLane image (~7.5 GB) and the gf180mcu PDK.
set -euo pipefail
# Resolve a caller's COCOTB_VENV before changing directory, so relative paths work.
[ -n "${COCOTB_VENV:-}" ] && COCOTB_VENV=$(realpath -m "$COCOTB_VENV")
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

TT_VENV="$ROOT/.venv-tt311"
if [ ! -x "$TT_VENV/bin/python" ]; then
    echo "== Making $TT_VENV: Python 3.11, as tt-gds-action uses (first run only)"
    "$COCOTB_VENV/bin/uv" venv -q --python 3.11 "$TT_VENV"
fi
# Every run, so a failed or partial earlier install is completed (quick when up to date).
"$COCOTB_VENV/bin/uv" pip install -q --python "$TT_VENV/bin/python" \
    -r tt/requirements.txt librelane==3.0.14

echo "== 1. gds: LibreLane builds the layout"
source "$TT_VENV/bin/activate"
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
"$TT_VENV/bin/ciel" enable --pdk-family gf180mcu --pdk-root "$HOME/.ciel-precheck" "$PRECHECK_PDK"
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
