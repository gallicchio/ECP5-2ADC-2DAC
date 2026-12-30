# 2026-12-30: one wrong SDRAM word after a cold boot (board A)

20 power cycles by outlet 5 (`bootcycles.py`; 1-13 at 09:30-09:35, 14-20 at 09:47-09:50): 20 of 20 booted from the flash and linked at 1000 Mb/s.  In the 13th the first
SDRAM test, 65,536 words of pattern 5 (0000), had one wrong word: **address 0, the first word written since the power-up, ffff for 0000** (`word0_registers.json`).
That one was not read a second time: the script of cycles 1-13 stopped there, and this tester writes before it reads.  From cycle 14 on each test is done twice.

| Tried | Wrong first words | File |
|---|---|---|
| first test after a power-up | 1 of 20 | `bootcycles_*.json` |
| first test after a reload from the flash, the power on | 0 of 126 | `sdreload.py`, `.json` |
| first test after 2 s of refreshes with the clock at polarity 0 (480 s in all) | 0 of 240 | `sdpol.py`, `sdpol_long.json` |
| the same, 0.02 and 0.5 s, polarity 0 and 1 in turn | 0 of 104 and 0 of 104 | `sdpol.py`, `sdpol.json` |
| `soak.py` before it, 2.5 h at polarity 1 | 0 of 1203 tests of all 16 M words | BRINGUP_LOG |

The suspicion: `top.v` starts with `sd_pol = 0`, the marginal clock of REVB 19, until the first test sets 1; a refresh misread as ACTIVATE would leave a row open, and the
first write would go into it.  It would explain word 0 alone, but the runs above did not show it: neither confirmed nor excluded.  Cause open: REVB 45.
