# cocotb tests for tt_um_jamestimothymeech_pcg32: a new byte every 16 run-clocks, flagged by
# uio_out[1] (byte_strobe); uio_out[0] (word_strobe) marks the first byte of a word.
# Only the pins are used, so the same tests run on the RTL, on the routed netlist,
# and on the TT demoboard (FPGA or chip) under microcotb: see test/board/.
import sys

ON_BOARD = sys.implementation.name == "micropython"

if ON_BOARD:
    # On the demoboard the RP2350 drives the real pins. It cannot see uio_oe or
    # drive ena, and uio[1:0] are the design's outputs, so it only drives uio[7:2].
    import microcotb as cocotb
    from ttboard.demoboard import DemoBoard
    cocotb.set_runner_scope(__name__)
    NWORDS, NLONG = 20, 40          # each clock edge is a Python call: keep it short
    UIO_NOISE = 0b1111_1100
else:
    import os
    import cocotb
    from cocotb.clock import Clock
    from cocotb.triggers import FallingEdge
    NWORDS = int(os.environ.get("NWORDS", "200"))
    NLONG = max(NWORDS, 300)
    UIO_NOISE = 0xFF

from pcg32 import PCG32

GOLDEN = [0xA15C02B7, 0x7B47F409, 0xBA1D3330, 0x83D2F293, 0xBFA4784B, 0xCBED606E]


class Rng:
    """Small seeded random generator (xorshift32): MicroPython has no
    random.Random, and this gives the same sequence everywhere."""
    def __init__(self, seed):
        self.s = (seed * 2654435761 + 1) & 0xFFFFFFFF or 1

    def getrandbits(self, n):
        s = self.s
        s ^= (s << 13) & 0xFFFFFFFF
        s ^= s >> 17
        s ^= (s << 5) & 0xFFFFFFFF
        self.s = s
        return s >> (32 - n)

    def random(self):
        return self.getrandbits(24) / (1 << 24)

    def randint(self, a, b):
        return a + self.getrandbits(16) % (b - a + 1)


def repeat(value, n=None):
    """value n times, or forever (like itertools.repeat)."""
    i = 0
    while n is None or i < n:
        yield value
        i += 1


def cycle(values):
    """values over and over (like itertools.cycle)."""
    while True:
        for v in values:
            yield v


async def tick(dut):
    """One clock: inputs set before it take effect at its rising edge, and the
    outputs read after it are the ones that edge produced. In simulation, wait
    for the falling edge. On the board, give one clock pulse from the SDK:
    microcotb's Clock does not reach the project clock on TT FPGA boards
    (firmware ttdbv3 2026-01-13; Pat's tt_um_factory_test.test_counter fails too)."""
    if ON_BOARD:
        DemoBoard.get().clock_project_once()
    else:
        await FallingEdge(dut.clk)


def ref_words(n, initstate=42):
    """The first n words of the reference generator, pcg32_srandom_r(initstate, 54)."""
    ref = PCG32(initstate)
    return [ref.next() for _ in range(n)]


M64 = (1 << 64) - 1
MULT, INC = 6364136223846793005, 109              # INC = 54*2 + 1


def seeded_state(initstate):
    """The state pcg32_srandom_r(initstate, 54) leaves: what to load."""
    return ((INC + initstate) * MULT + INC) & M64


def quiet(dut):
    """run low, ignored inputs back to their defaults."""
    if not ON_BOARD:
        dut.ena.value = 1
    dut.ui_in.value = 0
    dut.uio_in.value = 0


def check_static_pins(dut, uio):
    """uio_oe == 0b11 and uio_out[7:2] == 0 (only visible in simulation)."""
    if not ON_BOARD:
        assert int(dut.uio_oe.value) == 0b11, "uio_oe must be 0b00000011"
        assert uio >> 2 == 0, "uio_out[7:2] must be 0"


async def reset(dut, cycles=10):
    """Hold rst_n low for some clocks (clock already running); release on a falling edge."""
    quiet(dut)
    await tick(dut)
    dut.rst_n.value = 0
    for _ in range(cycles + 1):
        await tick(dut)
    dut.rst_n.value = 1
    assert int(dut.uo_out.value) == 0, "uo_out not 0 after reset"
    assert int(dut.uio_out.value) & 0b11 == 0, "strobes not 0 after reset"


async def start(dut):
    if ON_BOARD:
        dut.uio_oe_pico.value = UIO_NOISE    # RP2350 drives uio[7:2], reads uio[1:0]
    else:
        cocotb.start_soon(Clock(dut.clk, 20, unit="ns").start())   # 50 MHz
    await reset(dut)


def stalls(prob, rng):
    """run is low with probability prob on each clock."""
    while True:
        yield int(rng.random() >= prob)


def drive(dut, run, noise=None):
    """Set run; with a noise rng, also put random values on every ignored input
    (ui_in[7:2]: the seed pins are ignored while load, ui_in[1], is low)."""
    if noise:
        dut.ui_in.value = run | (noise.getrandbits(6) << 2)
        dut.uio_in.value = noise.getrandbits(8) & UIO_NOISE
        if not ON_BOARD:
            dut.ena.value = noise.getrandbits(1)
    else:
        dut.ui_in.value = run


async def read_words(dut, n, runs=None, noise=None):
    """Drive run (from the iterator runs, default all 1s) on falling edges; after
    each rising edge, take a byte if byte_strobe is high. Every clock it also checks:
      - exactly 16 run-clocks between bytes, word_strobe on the first byte of a word;
      - uo_out and word_strobe change only with byte_strobe, which needs run=1
        (so a frozen design holds its pins);
      - uio_oe == 0b11 and uio_out[7:2] == 0 (in simulation)."""
    runs = runs or repeat(1)
    words, word, nbytes, count = [], 0, 0, 0
    prev_uo, prev_ws = int(dut.uo_out.value), int(dut.uio_out.value) & 1
    while len(words) < n:
        run = next(runs)
        drive(dut, run, noise)
        await tick(dut)                             # one rising edge has passed
        count += run
        uo, uio = int(dut.uo_out.value), int(dut.uio_out.value)
        check_static_pins(dut, uio)
        strobe, ws = bool(uio & 2), uio & 1
        if not strobe:                              # no new byte: nothing may change
            assert (uo, ws) == (prev_uo, prev_ws), "pins changed without byte_strobe"
        prev_uo, prev_ws = uo, ws
        if not strobe:
            assert count < 16, "16 run-clocks with no byte_strobe"
            continue
        assert run, "byte_strobe while run was low"
        assert count == 16, f"{count} run-clocks between bytes, expected 16"
        count = 0
        assert bool(ws) == (nbytes == 0), "word_strobe out of step"
        word |= uo << (8 * nbytes)
        nbytes += 1
        if nbytes == 4:
            words.append(word)
            word, nbytes = 0, 0
    quiet(dut)
    return words


async def run_clocks(dut, n):
    """Give n run-clocks without reading anything."""
    dut.ui_in.value = 1
    for _ in range(n):
        await tick(dut)
    dut.ui_in.value = 0


@cocotb.test()
async def test_golden_and_stream(dut):
    """First six words equal pcg32-demo; then NWORDS words bit-exact."""
    await start(dut)
    got = await read_words(dut, NWORDS)
    for i, w in enumerate(got[:6]):
        dut._log.info(f"word {i} = 0x{w:08x}")
    assert got[:6] == GOLDEN
    assert got == ref_words(NWORDS)


@cocotb.test()
async def test_random_stalls(dut):
    """run drops about one clock in four; nothing is lost or repeated."""
    await start(dut)
    got = await read_words(dut, NWORDS // 2, stalls(0.25, Rng(1)))
    assert got == ref_words(NWORDS // 2)


@cocotb.test()
async def test_idle_after_reset(dut):
    """Until run is first raised: no strobes and uo_out stays 0, even with noise
    on the ignored inputs. Then the stream starts at the first golden word."""
    await start(dut)
    rng = Rng(2)
    for _ in range(500):
        drive(dut, 0, rng)
        await tick(dut)
        assert int(dut.uo_out.value) == 0, "uo_out changed before run"
        uio = int(dut.uio_out.value)
        assert uio & 0b11 == 0, "strobe before run"
        check_static_pins(dut, uio)
    quiet(dut)
    assert await read_words(dut, 6) == GOLDEN


@cocotb.test()
async def test_reset_mid_round(dut):
    """Reset at awkward points (mid-byte, on byte and round boundaries, while
    frozen or running, one-clock pulse): the stream restarts bit-exact."""
    await start(dut)
    rng = Rng(3)
    # (words read first, then extra run-clocks, reset length, run during reset)
    cases = [(0, 5, 10, 0), (1, 37, 1, 1), (2, 16, 3, 0), (0, 63, 1, 0),
             (3, 78, 2, 1), (1, 0, 1, 1), (2, 31, 5, 1), (0, 1, 1, 0), (0, 15, 1, 1)]
    for case in cases:
        nwords, extra, rclocks, run = case
        await read_words(dut, nwords, stalls(0.3, rng))
        await run_clocks(dut, extra)
        dut.rst_n.value = 0
        dut.ui_in.value = run
        for _ in range(rclocks):
            await tick(dut)
        dut.rst_n.value = 1
        dut.ui_in.value = 0
        assert int(dut.uo_out.value) == 0, f"uo_out not cleared by reset {case}"
        assert int(dut.uio_out.value) & 0b11 == 0, f"strobes not cleared by reset {case}"
        got = await read_words(dut, 8, stalls(0.3, rng))
        assert got == ref_words(8), f"bad restart after reset {case}"


def long_freezes(points, length):
    """All 1s, except run is held low for `length` clocks when the run-clock count
    since reset reaches each value in points (16k = byte edge, 64k = round edge)."""
    total = 0
    while True:
        if total in points:
            yield from repeat(0, length)
        yield 1
        total += 1


@cocotb.test()
async def test_long_freezes(dut):
    """run low for 300 clocks at byte and round boundaries, one clock either side
    of them, and mid-byte; pins hold and nothing is lost or repeated."""
    await start(dut)
    points = {0, 1, 15, 16, 17, 63, 64, 65, 64 * 2 + 7, 64 * 3 + 32, 64 * 3 + 47,
              64 * 4 + 48, 64 * 5 - 1, 64 * 6, 64 * 7 + 8}
    got = await read_words(dut, 10, long_freezes(points, 300))
    assert got == ref_words(10)


@cocotb.test()
async def test_alternating_run(dut):
    """run toggles every clock (1,0,1,0,... then 0,1,0,1,...) over many words."""
    await start(dut)
    assert await read_words(dut, NLONG, cycle([1, 0])) == ref_words(NLONG)
    await reset(dut)
    assert await read_words(dut, NLONG // 2, cycle([0, 1])) == ref_words(NLONG // 2)


def bursts(rng):
    """Long bursts of 1s (up to 500 clocks) broken by short runs of 0s."""
    while True:
        yield from repeat(1, rng.randint(1, 500))
        yield from repeat(0, rng.randint(1, 5))


@cocotb.test()
async def test_long_bursts(dut):
    """Long runs of 1s with short random gaps, over many round boundaries."""
    await start(dut)
    assert await read_words(dut, NLONG, bursts(Rng(4))) == ref_words(NLONG)


@cocotb.test()
async def test_ignored_inputs(dut):
    """Random ui_in[7:2], uio_in and ena every clock, with stalls: output still
    bit-exact (read_words also checks uio_oe and uio_out[7:2] every clock)."""
    await start(dut)
    rng = Rng(5)
    got = await read_words(dut, NWORDS // 2, stalls(0.25, rng), noise=rng)
    assert got == ref_words(NWORDS // 2)


async def load_state(dut, state, run=0):
    """Hold load high for 16 clocks, giving state on ui_in[5:2], most significant
    4 bits first; run may be high too (load wins). The outputs stay cleared."""
    for i in range(15, -1, -1):
        dut.ui_in.value = 0b10 | (((state >> (4 * i)) & 0xF) << 2) | run
        await tick(dut)
        assert int(dut.uo_out.value) == 0, "uo_out not cleared while loading"
        assert int(dut.uio_out.value) & 0b11 == 0, "strobe while loading"
    dut.ui_in.value = 0


@cocotb.test()
async def test_load_seed(dut):
    """Load the state for several initstates (0, 1, 42, all ones, random): each
    stream matches pcg32_srandom_r(initstate, 54); reset then brings back 42."""
    await start(dut)
    rng = Rng(6)
    n = max(NWORDS // 4, 8)
    for initstate in [0, 1, 42, M64, rng.getrandbits(32) << 32 | rng.getrandbits(32)]:
        await load_state(dut, seeded_state(initstate))
        got = await read_words(dut, n, stalls(0.2, rng))
        assert got == ref_words(n, initstate), f"bad stream for initstate {initstate:#x}"
    await reset(dut)
    assert await read_words(dut, 6) == GOLDEN


@cocotb.test()
async def test_load_mid_stream(dut):
    """Load at awkward points (mid-byte, on byte and round edges), with run high
    or low during the load: the new stream starts cleanly and bit-exact."""
    await start(dut)
    rng = Rng(7)
    for nwords, extra, run in [(1, 5, 0), (0, 16, 1), (2, 63, 0), (1, 0, 1), (3, 40, 1)]:
        await read_words(dut, nwords, stalls(0.3, rng))
        await run_clocks(dut, extra)
        initstate = rng.getrandbits(32)
        await load_state(dut, seeded_state(initstate), run)
        got = await read_words(dut, 4, stalls(0.3, rng))
        assert got == ref_words(4, initstate), f"bad stream after load ({nwords}, {extra}, {run})"



@cocotb.test()
async def test_reset_beats_load(dut):
    """Reset, load and run all high together: reset wins, so after releasing
    them the stream is the default seed (42). Releasing reset while load is
    still held then loads normally."""
    await start(dut)
    rng = Rng(8)
    for rclocks in [1, 3, 16, 20]:
        await read_words(dut, 1, stalls(0.3, rng))
        dut.rst_n.value = 0
        for _ in range(rclocks):            # random seed nibbles: reset must ignore them
            dut.ui_in.value = 0b11 | (rng.getrandbits(4) << 2)
            await tick(dut)
        dut.rst_n.value = 1
        dut.ui_in.value = 0
        assert int(dut.uo_out.value) == 0, "uo_out not cleared"
        assert await read_words(dut, 6) == GOLDEN, f"reset did not win over load ({rclocks} clocks)"
    # Reset released while load stays high: the 16 load clocks after it count.
    initstate = rng.getrandbits(32)
    dut.rst_n.value = 0
    dut.ui_in.value = 0b10
    await tick(dut)
    dut.rst_n.value = 1
    await load_state(dut, seeded_state(initstate))
    assert await read_words(dut, 4) == ref_words(4, initstate), "bad load right after reset"
