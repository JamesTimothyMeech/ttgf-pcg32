// tb_stream.cpp -- run the chip's serial PCG32 design (src/tt_um_jamestimothymeech_pcg32.sv)
// in Verilator and write its output bytes to stdout, ready for dieharder / PractRand:
//   ./obj_stream/Vtt_um_jamestimothymeech_pcg32 | dieharder -g 200 -a
// It drives the pins as the board does: reset with run low, then run high, and takes uo_out
// on every clock where byte_strobe (uio_out[1]) is high. The first 4096 words are checked
// against PCG32 (initstate 42, initseq 54) before anything is written.
#include <cerrno>
#include <cstdio>
#include <cstdint>
#include "Vtt_um_jamestimothymeech_pcg32.h"
#include "verilated.h"

static uint64_t ref_state, ref_inc;
static uint32_t ref_next() {                        // pcg32_random_r(), pcg-random.org
    uint64_t old = ref_state;
    ref_state = old * 6364136223846793005ULL + ref_inc;
    uint32_t x = (uint32_t)(((old >> 18u) ^ old) >> 27u), r = old >> 59u;
    return (x >> r) | (x << ((-r) & 31));
}

int main(int argc, char** argv) {
    Verilated::commandArgs(argc, argv);
    ref_state = 0; ref_inc = (54ULL << 1) | 1; ref_next(); ref_state += 42; ref_next();

    Vtt_um_jamestimothymeech_pcg32 dut;
    auto tick = [&] { dut.clk = 0; dut.eval(); dut.clk = 1; dut.eval(); };
    dut.ena = 1; dut.uio_in = 0; dut.ui_in = 0; dut.rst_n = 0;
    for (int i = 0; i < 10; i++) tick();
    dut.rst_n = 1; dut.ui_in = 1;                    // run

    static uint8_t buf[1 << 16];
    size_t n = 0; uint64_t words = 0;
    for (;;) {
        tick();
        if (!(dut.uio_out & 2)) continue;            // no new byte this clock
        buf[n++] = dut.uo_out;
        if (words < 4096 && n % 4 == 0) {            // check the first 4096 words
            uint32_t w = buf[n-4] | buf[n-3] << 8 | buf[n-2] << 16 | (uint32_t)buf[n-1] << 24;
            if (w != ref_next()) { fprintf(stderr, "MISMATCH at word %llu\n", (unsigned long long)words); return 1; }
            if (++words == 4096) fprintf(stderr, "first 4096 words match the C reference\n");
        }
        if (n == sizeof buf) {
            if (fwrite(buf, sizeof buf, 1, stdout) != 1) {
                if (errno == EPIPE) return 0;                // reader closed (SIGPIPE ignored)
                perror("tb_stream: write"); return 1;        // any other write error is a failure
            }
            n = 0;
        }
    }
}
