// tt_um_jamestimothymeech_pcg32.sv -- PCG32 in one Tiny Tapeout tile.
//
// This is the same generator as pcg32.sv, rebuilt to be small: it does one
// small piece of work per clock instead of everything at once.
//
// One "round" is 64 clocks and produces one 32-bit output word:
//
//   * The LCG step  state * MULT + INC  is computed one multiplier bit per
//     clock with Horner's rule (most significant bit first):
//         acc = 2*acc + MULT[k]*state + INC[k]      for k = 63, 62, ..., 0
//     After 64 clocks, acc holds the next state. This needs one 64-bit adder
//     instead of a 64x64 multiplier.
//
//   * The output word comes from the current state, which does not change
//     during the round. It leaves as 4 bytes, one every 16 clocks, and each
//     byte is built one bit per clock.
//
// Pins:
//   ui_in[0]   run         1 = run, 0 = freeze (nothing is lost)
//   ui_in[1]   load        1 = load a new state, 4 bits per clock (see below)
//   ui_in[5:2] seed        the 4 state bits to load on this clock
//   uo_out     byte        output bytes; each word is sent low byte first
//   uio_out[0] word_strobe high while uo_out holds the first byte of a word
//   uio_out[1] byte_strobe high for one clock each time a new byte appears on uo_out
//
// Reset seeds it as in ref/pcg32_ref.c: initstate = 42, initseq = 54.
//
// Loading a new seed: hold load high for 16 clocks and give the 64-bit state on
// ui_in[5:2], most significant 4 bits first. Load acts like a reset except
// that the state is the one loaded; the stream starts when load goes low.
// The stream (initseq = 54) is fixed. To get pcg32_srandom_r(initstate, 54),
// load state = (INC + initstate) * MULT + INC  (mod 2^64), where INC = 109.
`default_nettype none
module tt_um_jamestimothymeech_pcg32 (
    input  wire [7:0] ui_in,
    output wire [7:0] uo_out,
    input  wire [7:0] uio_in,
    output wire [7:0] uio_out,
    output wire [7:0] uio_oe,
    input  wire       ena,
    input  wire       clk,
    input  wire       rst_n
);
    localparam logic [63:0] MULT      = 64'd6364136223846793005;
    localparam logic [63:0] INITSTATE = 64'd42;
    localparam logic [63:0] INITSEQ   = 64'd54;

    // pcg32_srandom_r() worked out once, when the design is built:
    // inc is initseq*2 + 1, and the seeded state is one LCG step from inc + initstate.
    localparam logic [63:0] INC    = {INITSEQ[62:0], 1'b1};
    localparam logic [63:0] SEEDED = (INC + INITSTATE) * MULT + INC;

    wire       run  = ui_in[0];
    wire       load = ui_in[1];
    wire [3:0] seed = ui_in[5:2];

    logic [63:0] state;      // the PCG state; constant for a whole round
    logic [63:0] shifted;    // 2*acc + INC[k]: the running sum, ready for this clock
    logic [63:0] addend;     // MULT[k] ? state : 0
    logic [5:0]  cnt;        // which clock of the round this is: 0 .. 63
    logic [7:0]  next_byte;  // the byte being built, one bit per clock
    logic [7:0]  out_byte;   // the byte shown on uo_out
    logic        word_strobe, byte_strobe;

    // ---- LCG step, one bit per clock -------------------------------------
    // Clock cnt handles multiplier bit k = 63 - cnt. Shifting acc left leaves
    // its lowest bit empty, so INC[k] can go straight in: adding INC is free.
    //
    // For timing on GF180, both sides of that sum are prepared one clock early
    // and held in registers: shifted = 2*acc + INC[k] and addend = MULT[k]*state.
    // The constant lookups and the fan-out of MULT[k] to 64 bits then happen
    // before a register, and the critical path is just the 64-bit adder.
    wire [5:0]  k_next     = 6'd62 - cnt;            // k for the next clock (wraps 63 -> 0)
    wire [63:0] acc_next   = shifted + addend;       // = 2*acc + INC[k] + MULT[k]*state
    wire [63:0] state_next = (cnt == 6'd63) ? acc_next : state;  // a new state starts each round

    // ---- Output permutation (XSH-RR), one bit per clock ------------------
    // In C:  x = ((state >> 18) ^ state) >> 27   (keep 32 bits)
    //        out = x rotated right by rot, where rot = state >> 59.
    // Bit i of x is state[27+i] ^ state[45+i] (the second term is 0 past bit 63).
    // Rotating right by rot means output bit j is x[(j + rot) mod 32].
    wire [31:0] x    = state[58:27] ^ {13'd0, state[63:45]};
    wire [4:0]  rot  = state[63:59];
    wire [4:0]  j    = {cnt[5:4], cnt[2:0]};   // output bit: byte cnt[5:4], bit cnt[2:0]
    wire [4:0]  idx  = j + rot;                // wraps mod 32 by itself (5 bits)
    wire        xbit = x[idx];

    // ---- Registers --------------------------------------------------------
    // Within each 16-clock byte slot:
    //   clocks 0..7   build the byte, lowest bit first
    //   clock 15      show the byte on uo_out
    always_ff @(posedge clk) begin
        if (!rst_n) begin
            state       <= SEEDED;
            shifted     <= {63'd0, INC[63]};   // acc = 0 (any value works: 64 doublings remove it)
            addend      <= MULT[63] ? SEEDED : 64'd0;
            cnt         <= '0;
            next_byte   <= '0;
            out_byte    <= '0;
            word_strobe <= 1'b0;
            byte_strobe <= 1'b0;
        end else if (load) begin                   // like reset, but shift in the state
            state       <= {state[59:0], seed};
            shifted     <= {63'd0, INC[63]};
            addend      <= MULT[63] ? {state[59:0], seed} : 64'd0;
            cnt         <= '0;
            next_byte   <= '0;
            out_byte    <= '0;
            word_strobe <= 1'b0;
            byte_strobe <= 1'b0;
        end else begin
            byte_strobe <= 1'b0;
            if (run) begin
                cnt     <= cnt + 6'd1;
                shifted <= {acc_next[62:0], INC[k_next]};
                addend  <= MULT[k_next] ? state_next : 64'd0;
                state   <= state_next;             // changes on the round's last clock only

                if (cnt[3] == 1'b0)                // clocks 0..7 of a byte slot
                    next_byte <= {xbit, next_byte[7:1]};

                if (cnt[3:0] == 4'd15) begin       // clock 15 of a byte slot
                    out_byte    <= next_byte;
                    word_strobe <= (cnt[5:4] == 2'd0);
                    byte_strobe <= 1'b1;
                end
            end
        end
    end

    assign uo_out  = out_byte;
    assign uio_out = {6'd0, byte_strobe, word_strobe};
    assign uio_oe  = 8'b0000_0011;                 // uio[1:0] are outputs

    wire _unused = &{ena, uio_in, ui_in[7:6], 1'b0};
endmodule
