## How it works

A PCG32 random number generator (PCG-XSH-RR: 64-bit state, 32-bit output) that
matches `pcg32_random_r()` from the pcg-random.org minimal C code, seeded with
`initstate = 42, initseq = 54`.

To fit in one tile, it works one bit at a time. The 64-bit multiply in the state
update takes 64 clocks (one multiplier bit per clock), and each output byte is
built one bit per clock. Every 64 clocks it produces one 32-bit word, sent on
`uo_out` as four bytes, low byte first, one new byte every 16 clocks while
`ui_in[0]` (run) is high.

- `uio_out[1]` (byte_strobe) is high for one clock each time a new byte appears on
  `uo_out` (even if it has the same value as the last one).
- `uio_out[0]` (word_strobe) is high while `uo_out` holds the first byte of a word.
- `ui_in[1]` (load) high loads a new state, 4 bits per clock on `ui_in[5:2]`,
  most significant first, 16 clocks for all 64 bits. It acts like a reset with
  that state; the stream starts when load goes low. To get
  `pcg32_srandom_r(initstate, 54)`, load `(109 + initstate) * 6364136223846793005 + 109`
  (mod 2^64). Reset always goes back to initstate = 42.
- `run` low freezes the design; no byte is lost. `uo_out` and word_strobe hold,
  but byte_strobe still drops after its one clock, so read the byte on that clock.

The layout meets timing up to 34 MHz at every process corner (typical parts
should reach about 60 MHz). At 34 MHz it gives 2.1 MB/s of random bytes.

## How to test

Hold reset with `run` low, release reset, then set `run` high. On every clock
where `byte_strobe` is high, read `uo_out`. The first words, assembled low byte
first, are

`0xa15c02b7 0x7b47f409 0xba1d3330 0x83d2f293 0xbfa4784b 0xcbed606e`

## External hardware

None. The demoboard's RP2350 can stream the bytes to a PC for statistical tests.
