![](../../workflows/gds/badge.svg) ![](../../workflows/docs/badge.svg) ![](../../workflows/test/badge.svg) ![](../../workflows/fpga/badge.svg)

# PCG32 random number generator (Tiny Tapeout GF180)

A one-tile (1x1) PCG32 (PCG-XSH-RR 64/32) generator for the Tiny Tapeout
GF180MCU shuttle, bit-exact with the pcg-random.org minimal C code
(`initstate = 42, initseq = 54`).

A new 64-bit state can be loaded through `ui_in`, so any
`pcg32_srandom_r(initstate, 54)` seed is available (see docs/info.md).

It works one bit per clock: the 64-bit LCG multiply takes 64 clocks, and each
32-bit word leaves on `uo_out` as four bytes, one every 16 clocks while
`ui_in[0]` (run) is high. See [docs/info.md](docs/info.md) for the pins and how
to test it.

The design, its C reference, the FPGA build and the step-by-step tutorial live
in the pcg-project repo. This repo holds only the Tiny Tapeout submission.

## Changes from the pcg-project RTL

`src/tt_um_jamestimothymeech_pcg32.sv` is `rtl/tt_um_pcg32_serial.sv` from
pcg-project with one change for GF180 timing: both sides of the per-clock sum
(`shifted = 2*acc + INC[k]` and `addend = MULT[k] ? state : 0`) are registered,
so the per-clock path is flop, 64-bit adder, flop. The output stream is unchanged.

## Timing

The layout is signed off at a 29 ns clock (34.5 MHz) with no setup or hold
violations at any of the nine corners. Slack at the slow corner (ss, 125 C,
3.0 V) is +0.05 ns, and at the typical corner +12.9 ns, so typical parts
should run near 60 MHz at room temperature. `src/config.json` changes three
things from the template default, each explained there: the clock period, no
GF180 delay cells (`dly*`) in the flow, and a 1.5 ns setup margin for the
resizer, including a repair pass after global routing.

Full numbers: [results/harden_gf180_1x1.txt](results/harden_gf180_1x1.txt).

## Checks

- `cd test && make`: 11 cocotb tests on the RTL, using only the pins. Each one
  checks the output bit-exact against the C reference, and every clock it
  checks the 16-clock byte spacing, the strobes, and that frozen pins hold.
  They cover the golden words, random `run` stalls, idle after reset, reset
  in the middle of a byte or round, long freezes at byte and round edges,
  alternating `run`, long bursts, random values on the ignored inputs, and
  loading new seeds (also mid-stream, and reset winning over load), checked
  against `pcg32_srandom_r`.
- On the TT FPGA Development Kit, the same `test.py` passes 11/11 under microcotb
  on the board, and a 16 MB capture at a 16 MHz clock matches the C reference
  byte for byte: [results/fpga_tt_devkit.txt](results/fpga_tt_devkit.txt) and
  [test/README.md](test/README.md).
- `./harden_local.sh`: the GitHub `gds`, `gl_test` and `precheck` jobs, run
  locally on gf180mcuD with the same LibreLane (3.0.14) and PDK versions as
  `tt-gds-action@ttgf26c`. The precheck runs in CI's own Nix environment
  (`tt/precheck/default.nix`) inside the `nixos/nix` Docker image. It is close
  to CI but not identical: it pins tt-support-tools (CI uses `main`), and it
  uses your local iverilog and cocotb for the gate-level test. Like CI, it runs
  TT's tools under Python 3.11. The GitHub Actions results are the reference.
