# Run test/test.py on the TT demoboard (RP2350, TT SDK with microcotb), against
# the real pins of the design: the chip, or the FPGA bitstream on an FPGA board.
#
# Copy to the board as a package (from the repo's test/ folder):
#     mpremote mkdir :pcg32_tb
#     mpremote cp board/__init__.py test.py pcg32.py :pcg32_tb/
# On an FPGA board, also copy the bitstream:  mpremote cp <file>.bin :/bitstreams/
# Then in the board's REPL (main.py must have run, so not `mpremote run`):
#     import pcg32_tb; pcg32_tb.run()               # chip, or FPGA as named below
#     pcg32_tb.run('pcg32_gf')                      # a bitstream named pcg32_gf.bin
import sys

sys.path.append('/pcg32_tb')          # so test.py can `from pcg32 import PCG32`


def run(project='tt_um_jamestimothymeech_pcg32'):
    import microcotb as cocotb
    from microcotb.time.value import TimeValue
    from ttboard.demoboard import DemoBoard
    from ttboard.mode import RPMode
    import ttboard.cocotb.dut
    import test                       # registers the @cocotb.test() functions

    tt = DemoBoard.get()
    getattr(tt.shuttle, project).enable()   # on FPGA boards: loads /bitstreams/<project>.bin
    tt.mode = RPMode.ASIC_RP_CONTROL        # the RP2350 drives ui_in (DIP switches OFF)
    tt.clock_project_stop()                 # test.py gives single clock pulses itself
    tt.uio_oe_pico.value = 0b1111_1100      # read uio[1:0] (the design's outputs)

    TimeValue.ReBaseStringUnits = True
    dut = ttboard.cocotb.dut.DUT('pcg32')
    runner = cocotb.get_runner(test.__name__)
    runner.test(dut)
