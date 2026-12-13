#!/bin/sh
# run_dieharder.sh -- full dieharder battery (dieharder -a, 114 results, about 246 GB) on the
# chip's serial PCG32 design, from Verilator or from the TT FPGA Development Kit:
#   sh sim/run_dieharder.sh verilator   # obj_stream/... built by `make -C sim`, ~1.35 MB/s, ~2 days
#   sh sim/run_dieharder.sh fpga        # live stream from the board, ~0.45 MB/s, ~6.5 days
# Both stream straight into dieharder (no file, so no rewinds) and check the first 4096 words
# against PCG32 first. Results go to results/dieharder_<source>.txt as each test finishes.
# Start it detached so a closing terminal does not stop it:
#   setsid nohup sh sim/run_dieharder.sh fpga > /dev/null 2>&1 < /dev/null &
# The FPGA source needs pcg-project's host/capture_host.py and pcg_capture.py on the board,
# and the bitstream named pcg32_seed (this repo's src/ built for the iCE40).
set -e
cd "$(dirname "$0")/.."
SRC=$1
OUT=results/dieharder_$SRC.txt
LOG=results/dieharder_${SRC}_stream.log
PCG=${PCG_PROJECT:-../pcg-project}
case "$SRC" in
  verilator)
    make -s -C sim
    STREAM="sim/obj_stream/Vtt_um_jamestimothymeech_pcg32"
    DESC="Verilator $(verilator --version | cut -d' ' -f2), src/tt_um_jamestimothymeech_pcg32.sv" ;;
  fpga)
    "$PCG/.venv/bin/mpremote" reset; sleep 7
    STREAM="$PCG/.venv/bin/python3 -u $PCG/host/capture_host.py --project pcg32_seed --pio-hz 48000000 --bytes 0 -"
    DESC="TT FPGA Development Kit (iCE40UP5K), bitstream pcg32_seed, 24 MHz project clock, USB capture" ;;
  *) echo "usage: $0 verilator|fpga"; exit 1 ;;
esac
{
  echo "# dieharder -a on the serial PCG32 design (initstate 42, initseq 54): $DESC"
  echo "# started $(date '+%F %T'); live stream, no rewinds"
} > "$OUT"
$STREAM 2> "$LOG" | stdbuf -oL dieharder -g 200 -a >> "$OUT"
echo "# finished $(date '+%F %T')" >> "$OUT"
