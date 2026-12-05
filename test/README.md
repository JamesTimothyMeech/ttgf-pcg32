# Sample testbench for a Tiny Tapeout project

This is a sample testbench for a Tiny Tapeout project. It uses [cocotb](https://docs.cocotb.org/en/stable/) to drive the DUT and check the outputs.
See below to get started or for more information, check the [website](https://tinytapeout.com/hdl/testing/).

## Setting up

1. Edit [Makefile](Makefile) and modify `PROJECT_SOURCES` to point to your Verilog files.
2. Edit [tb.v](tb.v) and replace `tt_um_example` with your module name.

## How to run

To run the RTL simulation:

```sh
make -B
```

To run gatelevel simulation, first harden the project (`../harden_local.sh` does all of this) and copy
`runs/wokwi/final/pnl/tt_um_jamestimothymeech_pcg32.pnl.v` from the hardening run to
`gate_level_netlist.v`. Set `PDK_ROOT` to the gf180mcu PDK that LibreLane used (the
Makefile reads the cell models from `$PDK_ROOT/gf180mcuD`).

Then run:

```sh
make -B GATES=yes
```

If you wish to save the waveform in VCD format instead of FST format, edit tb.v to use `$dumpfile("tb.vcd");` and then run:

```sh
make -B FST=
```

This will generate `tb.vcd` instead of `tb.fst`.

## How to view the waveform file

Using GTKWave

```sh
gtkwave tb.fst tb.gtkw
```

Using Surfer

```sh
surfer tb.fst
```

## Running the same tests on the TT demoboard (microcotb)

`test.py` also runs on the demoboard's RP2350 under the SDK's microcotb, against
the real pins of the chip or of the FPGA bitstream. On the board it uses fewer
words (NWORDS = 20), skips what the RP2350 cannot see (`uio_oe`, `ena`,
`uio_out[7:2]`), and clocks the design with the SDK's `clock_project_once()`.
microcotb's own `Clock` does not reach the project clock on TT FPGA boards with
firmware ttdbv3 2026-01-13: Pat's `tt_um_factory_test` `test_counter` fails the
same way.

From this folder, with `mpremote`:

```sh
mpremote mkdir :pcg32_tb
mpremote cp board/__init__.py test.py pcg32.py :pcg32_tb/
mpremote reset
```

Then in the board's REPL (after a reset, so that main.py has run):

```python
import pcg32_tb
pcg32_tb.run()             # the chip
pcg32_tb.run('pcg32_gf')   # FPGA board: the bitstream /bitstreams/pcg32_gf.bin
```

All 8 tests take about 2.5 minutes on the FPGA board: see `../results/fpga_tt_devkit.txt`.

