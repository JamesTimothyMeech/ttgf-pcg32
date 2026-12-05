# pcg32.py -- pure-Python PCG32 (same as pcg-random.org minimal C), for checks.
M64 = (1 << 64) - 1
class PCG32:
    def __init__(self, initstate=42, initseq=54):
        self.state, self.inc = 0, ((initseq << 1) | 1) & M64
        self.next(); self.state = (self.state + initstate) & M64; self.next()
    def next(self):
        old = self.state
        self.state = (old * 6364136223846793005 + self.inc) & M64
        x = (((old >> 18) ^ old) >> 27) & 0xFFFFFFFF
        r = old >> 59
        return ((x >> r) | (x << ((-r) & 31))) & 0xFFFFFFFF
