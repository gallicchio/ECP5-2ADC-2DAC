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

The suspicion of the morning: `top.v` starts with `sd_pol = 0`, the marginal clock of REVB 19, until the first test sets 1; a refresh misread as ACTIVATE would leave a row open, and the
first write would go into it.

## The afternoon (15:07-17:11)

| Tried | Wrong first words | File |
|---|---|---|
| 17 cold starts more with the old design (20261224), all 16 M words tested first, patterns 5555 and aaaa in turn | 1 of 17: address 0, 5555 for aaaa | `coldstarts_old_1-17.json` |
| **100 cold starts with the new design (20261230): `sd_pol = 1` from the start, nothing else changed** | **0 of 100** | `coldstarts_new_1-100.json` |
| old design: first test after 10 s of refreshes at polarity 0, and at 1, in turn (25 min each) | 0 of 150 and 0 of 150 | `sdpol.py`, `sdpol_idle10.json` |
| a row left open on purpose (a write aborted between ACTIVATE and WRITE), polarity 1 | **69 of 508: one word, address 0, its old value**; 0 of 509 without the abort | `sdopen.py`, `sdopen.json` |

What it says:
* **The first write is lost, the cells are good:** both wrong words were what the cycle before had left at address 0 (ffff, 5555), kept through 15 s without power.  So a test must change the pattern from one
  power-up to the next: four of the morning's twenty could not have shown it.
* **An open row in bank 0 does exactly this**, and nothing else was wrong in either case; banks 1 to 3 started right in all 117 cold starts of the afternoon.
* Not a refresh misread while idle: 0 in 1,980 s of them at polarity 0 (morning and afternoon), where the cold starts' rate would have given about ten.  So it happens in the power-up itself: a row open since the power came and not
  closed, or the initialisation's PRECHARGE ALL taken for an ACTIVATE (one line, WE, apart).  Reloads could not show the first: with the power on every row is closed before.  Which of the two: not known.
* **With the clock inverted from the first edge it did not happen in 100.**  2 of 37 against 0 of 100 is luck in 7 cases of 100 by the numbers alone.  More certainty would take some 60 cold starts more with the old design.
* `power_cycle.py --lent`: DroneChirp's five cuts, `cuts_dronechirp.log`.

## The soak's own check (2026-12-31 04:12)

`soak_morning.json` (2 h 28 min, design 20261224) and `soak_11h.json` (11 h, design 20261230) are the sums of the two `soak.py` runs: no error.  `soak_control.py` shows that a fault would have been
seen: the word count is right for one word fewer than the whole array (the whole array wraps to 0), and a wrong read latency gives 16,777,207 errors.
