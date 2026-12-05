# cocotb tests for tt_um_jamestimothymeech_pcg32: a new byte every 16 run-clocks, flagged by
# uio_out[1] (byte_strobe); uio_out[0] (word_strobe) marks the first byte of a word.
# Only the pins are used, so the same tests run on the RTL and on the routed netlist.
import itertools
import os
import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge

from pcg32 import PCG32

NWORDS = int(os.environ.get("NWORDS", "200"))
GOLDEN = [0xA15C02B7, 0x7B47F409, 0xBA1D3330, 0x83D2F293, 0xBFA4784B, 0xCBED606E]


def ref_words(n):
    """The first n words of the reference generator."""
    ref = PCG32()
    return [ref.next() for _ in range(n)]


def quiet(dut):
    """run low, ignored inputs back to their defaults."""
    dut.ena.value = 1
    dut.ui_in.value = 0
    dut.uio_in.value = 0


async def reset(dut, cycles=10):
    """Hold rst_n low for some clocks (clock already running); release on a falling edge."""
    quiet(dut)
    await FallingEdge(dut.clk)
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, cycles)
    await FallingEdge(dut.clk)
    dut.rst_n.value = 1
    assert int(dut.uo_out.value) == 0, "uo_out not 0 after reset"
    assert int(dut.uio_out.value) == 0, "strobes not 0 after reset"


async def start(dut):
    cocotb.start_soon(Clock(dut.clk, 20, unit="ns").start())   # 50 MHz
    await reset(dut)


def stalls(prob, rng):
    """run is low with probability prob on each clock."""
    return (int(rng.random() >= prob) for _ in itertools.count())


def drive(dut, run, noise=None):
    """Set run; with a noise rng, also put random values on every ignored input."""
    if noise:
        dut.ui_in.value = run | (noise.getrandbits(7) << 1)
        dut.uio_in.value = noise.getrandbits(8)
        dut.ena.value = noise.getrandbits(1)
    else:
        dut.ui_in.value = run


async def read_words(dut, n, runs=None, noise=None):
    """Drive run (from the iterator runs, default all 1s) on falling edges; after
    each rising edge, take a byte if byte_strobe is high. Every clock it also checks:
      - exactly 16 run-clocks between bytes, word_strobe on the first byte of a word;
      - uo_out and word_strobe change only with byte_strobe, which needs run=1
        (so a frozen design holds its pins);
      - uio_oe == 0b11 and uio_out[7:2] == 0."""
    runs = runs or itertools.repeat(1)
    words, word, nbytes, count = [], 0, 0, 0
    prev_uo, prev_ws = int(dut.uo_out.value), int(dut.uio_out.value) & 1
    while len(words) < n:
        run = next(runs)
        drive(dut, run, noise)
        await FallingEdge(dut.clk)                  # one rising edge has passed
        count += run
        uo, uio = int(dut.uo_out.value), int(dut.uio_out.value)
        assert int(dut.uio_oe.value) == 0b11, "uio_oe must be 0b00000011"
        assert uio >> 2 == 0, "uio_out[7:2] must be 0"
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
        await FallingEdge(dut.clk)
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
    got = await read_words(dut, NWORDS // 2, stalls(0.25, random.Random(1)))
    assert got == ref_words(NWORDS // 2)


@cocotb.test()
async def test_idle_after_reset(dut):
    """Until run is first raised: no strobes and uo_out stays 0, even with noise
    on the ignored inputs. Then the stream starts at the first golden word."""
    await start(dut)
    rng = random.Random(2)
    for _ in range(500):
        drive(dut, 0, rng)
        await FallingEdge(dut.clk)
        assert int(dut.uo_out.value) == 0, "uo_out changed before run"
        assert int(dut.uio_out.value) == 0, "strobe before run"
        assert int(dut.uio_oe.value) == 0b11, "uio_oe must be 0b00000011"
    quiet(dut)
    assert await read_words(dut, 6) == GOLDEN


@cocotb.test()
async def test_reset_mid_round(dut):
    """Reset at awkward points (mid-byte, on byte and round boundaries, while
    frozen or running, one-clock pulse): the stream restarts bit-exact."""
    await start(dut)
    rng = random.Random(3)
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
            await FallingEdge(dut.clk)
        dut.rst_n.value = 1
        dut.ui_in.value = 0
        assert int(dut.uo_out.value) == 0, f"uo_out not cleared by reset {case}"
        assert int(dut.uio_out.value) == 0, f"strobes not cleared by reset {case}"
        got = await read_words(dut, 8, stalls(0.3, rng))
        assert got == ref_words(8), f"bad restart after reset {case}"


def long_freezes(points, length):
    """All 1s, except run is held low for `length` clocks when the run-clock count
    since reset reaches each value in points (16k = byte edge, 64k = round edge)."""
    total = 0
    while True:
        if total in points:
            yield from itertools.repeat(0, length)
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
    """run toggles every clock (1,0,1,0,... then 0,1,0,1,...) over hundreds of words."""
    await start(dut)
    n = max(NWORDS, 300)
    assert await read_words(dut, n, itertools.cycle([1, 0])) == ref_words(n)
    await reset(dut)
    assert await read_words(dut, n // 2, itertools.cycle([0, 1])) == ref_words(n // 2)


def bursts(rng):
    """Long bursts of 1s (up to 500 clocks) broken by short runs of 0s."""
    while True:
        yield from itertools.repeat(1, rng.randint(1, 500))
        yield from itertools.repeat(0, rng.randint(1, 5))


@cocotb.test()
async def test_long_bursts(dut):
    """Long runs of 1s with short random gaps, over hundreds of round boundaries."""
    await start(dut)
    n = max(NWORDS, 300)
    assert await read_words(dut, n, bursts(random.Random(4))) == ref_words(n)


@cocotb.test()
async def test_ignored_inputs(dut):
    """Random ui_in[7:1], uio_in and ena every clock, with stalls: output still
    bit-exact (read_words also checks uio_oe and uio_out[7:2] every clock)."""
    await start(dut)
    rng = random.Random(5)
    got = await read_words(dut, NWORDS // 2, stalls(0.25, rng), noise=rng)
    assert got == ref_words(NWORDS // 2)
