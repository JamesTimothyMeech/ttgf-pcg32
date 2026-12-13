# Verilator stream of the chip's serial design, for statistical test suites.
#   make                -> obj_stream/Vtt_um_jamestimothymeech_pcg32
#   make dieharder      -> full dieharder battery, results in ../results/dieharder_verilator.txt
VFLAGS = --cc --exe --build -O3 --x-assign fast --x-initial fast -Wno-fatal \
         -CFLAGS "-O3 -march=native" -j 0
TOP    = tt_um_jamestimothymeech_pcg32
BIN    = obj_stream/V$(TOP)

all: $(BIN)

$(BIN): tb_stream.cpp ../src/$(TOP).sv
	verilator $(VFLAGS) --Mdir obj_stream --top-module $(TOP) ../src/$(TOP).sv tb_stream.cpp

dieharder: $(BIN)
	./$(BIN) | dieharder -g 200 -a | tee ../results/dieharder_verilator.txt

clean:
	rm -rf obj_stream
.PHONY: all dieharder clean
