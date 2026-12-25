# ECP5-2ADC-2DAC rev A bring-up: where we are

**Read this first, every time.**  The session rewrites it at every hand-off and prints it at the top of its chat
messages (`python3 bringup/bench.py where`).  The procedure is [`../BRINGUP.md`](../BRINGUP.md); results are in
[`BRINGUP_LOG.md`](BRINGUP_LOG.md); problems for the next revision in [`REVB.md`](REVB.md).

Updated: **2026-12-24 16:09, by Claude (Prompt 221).  The project lives in its own repository,
`~/pcbs/ECP5-2ADC-2DAC` (github.com/gallicchio/ECP5-2ADC-2DAC); everything is recorded here.**

**Where we are (2026-12-24): board A is off the bench PC (bell saw no FT2232H on 2026-12-23 at 15:19 and 15:38, nor on
2026-12-24 at 12:15; the bench is working for GPSDO-PYNQ-Z2), so nothing below has been checked since 2026-11-19.  The
microSD question was gone through on paper (Prompt 216, 2026-12-23): no fault in the footprint, the copper, the FPGA
pins, the gateware or the test, and the photos of 2026-11-16 show the card locked in the right way up.  What is left
can only be measured: the card itself, J504 microSD's solder joints and springs, the FPGA's balls for CLK and CMD.
CONFIGS 3 is rewritten for that (ten minutes, [`figs/microsd_tails.png`](figs/microsd_tails.png)); REVB 36 has what
rev B should change.  On 2026-12-24 (Prompt 217, gateware written and simulated, no board) the probe design of
CONFIGS 3d got an SD host of its own (`gateware/bringup/rtl/sd_host.v`): a card that answers is then read on all
four data lines at 25 and 50 MHz with a CRC on each line (and written, only if `--write-back` is given), so a data
line that does not reach the card is named too.  It passes in simulation (17 worlds, the synthesised netlist,
and a card model by other people: Prompt 220) and its bit stream meets timing; nothing of it has run on a board.**

**Where board A stood on 2026-11-19, not re-checked: board A alone, visit 3 (Prompt 174's three tests) done but for one fault.  (1) LEDs and the RGB LED: pass (REVB 30: blue dim, green bright).  (2) The noise source and the correlation: pass; with the measured gain (x100 / x1 = 100.86) T = 487 +- 189 K, room temperature within 1 sigma (the tutorial's 1.22; REVB 31 the shared floor).  (3) The light path: the receiver passes (a flashlight); D201 is wired backwards by our footprint (REVB 33, 2026-12-24: **do not turn it round, that shorts +5V to its cathode land**; use J210 LED EXT) and the LED driver does not sink current (REVB 34): the probe of `figs/revb34_driver_probe.png` is ready (DAC 1 asks 20 mA) whenever Jason has time.  Jumpers: JP101 TERM in, JP102 SMA, SW101 all off, JP1203 PD, JP202 ALT, all four GAIN shunts in (x1), JP2009 EXT with a test LED on J210 LED EXT.  One SMA cable, J204 DAC 1 OUT -> J101 ADC A IN.**  The README shows board A at work (2026-11-18 11:30, `photos/20261118_113014.jpg`).  Earlier, board A and the Icepi Zero DK0GFLAW each swept the same
AMOD-P tile on their own AMOD-P board at the same time (`amodp/README.md`).  p0 (the through, the calibration), p1-p3
and **p4 with both switches off** are measured on both and make sense (BRINGUP_LOG).  Board A's p4 (2026-11-18 08:39,
after a fresh load of lockin2; yesterday's failure was the lock-in bitstream, not the cables): peak -1.8 dB at 1.075
MHz, Q 5.4.  It sits 1 dB under the handbook's circuit at the peak and well under it above 3 MHz because the 100 uH coil
loses more than its 10 ohm DC resistance (21-23 ohm at 1 MHz) and resonates by itself at 14 MHz.  p5 (09:26) showed
that board A's lock-in sees the DAC's staircase (DAC and ADC on one 25 MHz clock): above a few MHz a low-pass tile
reads the DAC's sinc droop that the through hides.  Modelled, board A fits p2-p5 within 0.2-0.3 dB with the handbook's
values; amodp.py's dashed lines do not have it yet (BRINGUP_LOG, p5).  Every sweep loads the lock-in first.

Earlier on 2026-11-17: gigabit works both ways; CONFIGS 1a-1e done; REVB 22's 3 MHz cross-talk is on the board, from
DAC 1 driving a load; REVB 24's steps are inside ADC B's chain after its preamp.  **Board A's ADC stage was hurt at
about 14:35** (a U.FL pigtail fitted to J108 TAP B on the powered board): both ADC channels compress held levels at
the ends of their range (1.5-3 % at +-0.75 of full scale; DNL, noise and distortion unchanged; U103 the AD9238 most
likely: REVB 27).  Rule: the board powered off for any U.FL work.  The chain's ENOB and IMD and the clocks'
three-cornered hat are in the log (15:17-15:24).

## Now

**As of 2026-11-19, except the first two rows.**  On 2026-12-23 and 2026-12-24 board A was not on bell's USB; whether it
is still cabled and jumpered as below is not known: look before believing a row.

| | |
|---|---|
| **2026-12-23, 2026-12-24** | board A not attached to bell (`lsusb` 2026-12-23 15:19 and 15:38, 2026-12-24 12:15: no FT2232H).  The bench's supplies and generators are claimed by GPSDO-PYNQ-Z2; this project's Fluke45 claim of 2026-11-17 14:18:05 is still listed ("J602 RAILS +1V1"): CONFIGS 3 wants the Fluke, so it was left.  The sessions of both days switched nothing on and touched no instrument. |
| **What the session left running** (2026-12-24 16:09) | nothing: its simulations and builds have ended.  `gateware/bringup/build/sdprobe.bit` is the probe with the host (built 2026-12-24 11:28, 108 MHz reached at 100; not loaded into anything).  `bringup/test_bench.py`'s failing case `v2_sdg_swapped` is settled (Prompt 218): the test was right, and visit 2's `verify` did not recognise a generator on J301 CLK IN (REVB 26: the comparator chatters on a slow sine); fixed in `visit2.py`, simulated only. |
| **Board on the bench** | **A**, reworked: FB6241 gone, a wire from R6222's +3V3 end to its left pad (VPHY 3.3 V); USB PROG through the D+/D- swapped cable.  Board B still in the bag. |
| **Powered?** | **yes, from USB PROG** (+1V1 1.1041 V at 2026-11-19 08:43:10).  The E3646A is **not connected** to the board. |
| **Cabled to the board** | J204 (DAC 1 OUT) -> SMA -> J101 (ADC A IN) (the gain check, 2026-11-18 16:00); the AMOD-P boards are off both boards (paused, Prompt 174).  JP101 TERM in.  An LED on J210 LED EXT (anode pin 1 +5V, cathode pin 2), JP2009 on EXT.  J401 (ETHERNET); both USB-C; the Fluke on J602 (RAILS) +1V1, black on GND.  The scope's CH4 went to another project (2026-11-18 16:1x); whether a U.FL pigtail is still on J108 TAP B is not known to the session. |
| **Instruments claimed for this board** | the Fluke45 only (reading).  The E3646A released (2026-11-17 22:56:51, the claims log). |
| **What is in the board's flash** | `bringup.bit` of 2026-11-16 (version 20261116): the board boots it by itself. |
| **What the session left running** | nothing on bell.  Board A runs the flash's bring-up design (booted at the power cycle of 2026-11-18 15:38); **DAC 1 at code 6827 (20 mA asked of the LED driver, 2026-11-19 08:45:21)**, DAC 2 at code 8192 (0 V).  The Icepi DK0GFLAW holds the Icepi tutorial's `ledramp.bit` in SRAM (14:11:31; its flash still the 5.08 XY show). |

## The next three tests on board A (Prompt 174), what Jason moves

Start: both SMA cables off (J204 DAC 1 OUT, J101 ADC A IN); JP101 TERM in ("50 ohm IN").  Check the bring-up positions:
JP102 and JP202 on SMA, JP1203 on PD, the four GAIN shunts in (JP103, JP104, JP203, JP204: x1), JP2009 open, SW101 all off.

| test | move | the session runs |
|---|---|---|
| 1. RGB LED (D309, "RGB LED" by PMOD A) | nothing | the flash's bring-up design (a JTAG refresh), `bench.py step leds`: the white LEDs one at a time, then the RGB LED red, green, blue |
| 2. noise and correlation | SW101 switch "0" on first (one switch on at a time, never none while a SRC is on its noise side: the preamp inputs would float); JP102 to NOISE; JP202 to ALT and JP1203 to NOISE (B on the same resistor); all four GAIN shunts out (x100 both).  Then "100", "1k", "10k" in turn | fast.bit and `xspec.py`: each channel's spectrum and the cross-spectrum per resistor; the shared part is 4kTR (plus the preamps' current noise through R, visible at 10 k): Boltzmann's constant |
| 3. LED to photodiode | JP102 back to SMA, then SW101 all off; JP1203 to PD (JP202 stays ALT); JP2009 to LED (DAC 1 drives D201 through Q201, up to 48 mA at full scale); GAIN shunts back in (B at x1 to start).  A white card a few mm over D201 (the red LED, "LED" box in the DAC 1 OUT strip) and D103 (the photodiode, "NOISE + PHOTODIODE" box), 32 mm apart | `bench.py step light` (DAC 1 codes, ADC B's mean): no card, card, dark; then a lock-in sweep of the loop |
| after | JP2009 open, JP202 SMA, JP1203 PD, GAIN all in | |

## Visit 1B on board A (2026-11-16 17:00-18:00)

* **Passed:** JTAG, both bitstreams and the flash, the register bus, every clock, the PLL, the Si5351 (-25.7 ppm),
  CLK OUT -> CLK IN, the PHY, Ethernet through the PHY's loopback and on the wire both ways at gigabit, both analog
  loops (slope 1.026, offsets +8 and +3 codes, noise 0.7 codes rms, SFDR 67-81 dBc to 1 MHz, cross-talk -80 dBc),
  every ADC capture phase, the SDRAM's whole array (with the clock inverted).
* **Fixed on the way** (REVB 16-19): nine global clocks killed the TCXO domain (gateware); the ADC statistics read
  hung over USB (host); a stale GPIO copy powered the ADCs down (host); the SDRAM clock as designed is marginal (use
  polarity 1).
* **Open:** REVB 20, USB USER's full-speed pull-up does not lift D+; no microSD card answered.
* Figures: `figs/board_A/2026-11-16/` (`python3 bringup/plot_v1b.py`).

## The next thing Jason does

**The microSD card, CONFIGS 3 (ten minutes, the first step needs no board):**

1. The card out of J504 microSD (push it in a millimetre and let go) and into a card reader on any PC: does the PC
   show a disk?  If not, the card is dead and another one goes in.
2. Board A back on bell by J501 USB PROG, the card (or a new one) back in, label out, until it clicks; then the
   session runs `python3 bringup/bench.py v1b --only sd`.  Its row now says how many CMD0 went out, what DAT0 did and
   what the pins read at rest.
3. Still silent: the Fluke on volts, black on an SMA jack's body, red on J504's tail 4 (VDD): 3.3 V; then tail 6
   (VSS): 0 V.  The picture [`figs/microsd_tails.png`](figs/microsd_tails.png) numbers the nine tails: tail 9 is the
   one nearest the printed word "microSD", so tail 4 is the sixth from that end.
4. Then the probe design (CONFIGS 3d): the session loads `gateware/bringup/build/sdprobe.bit` into the FPGA and runs
   `sdprobe.py` twice, Jason takes the card out for the first run and pushes it back in for the second.  It names the
   line that does not reach the card.  Since 2026-12-24 the second run also brings the card up through the design's
   own SD host (`rtl/sd_host.v`) and reads it on all four data lines at 25 MHz with a CRC per line (then 50 MHz if
   the card has it): a pass is "ok four data lines at 25 MHz ... the CRC-16 right on DAT0, DAT1, DAT2 and DAT3".
   All of it has run in simulation only: 3e (ohms) proves what it says, 3f is a scope.

**Before any new order at JLCPCB** (rev A again or rev B): make the release anew, do not upload `mfg/release/` as it lies.
It is rev A's as ordered on 2026-10-09: its notes have three faults against JLCPCB's form of 2026-12-24, and its D201 line
lands about 1 mm off JLCPCB's new drawing.  `mfg/make_fab.py` now stops on such notes (Prompt 219).  Notes in the form's
order are in `mfg/draft/FABRICATION_NOTES.txt` (`make_fab.py --draft WHY`; a draft, not an order).  **JLCPCB had none of the FPGA
on 2026-12-24 16:07** (C1521614, LFE5U-25F-6BG256C: 0; it was 81 on 2026-10-01) and 6 of C7836 (SN74LVC1G17DBVR): look first.

**When there is time, the REVB 34 probe** (nothing to move first): the Fluke's black lead stays on J602 RAILS GND, the
red one on a probe tip, at the five points of `figs/revb34_driver_probe.png`, the five readings typed into the chat.
If the driver works: 1 R2509's lower pad 0.20 V; 2 R2508's upper pad (U202 pin 7) about 0.95 V; 3 R2508's lower pad
(Q201 base) about 0.95 V; 4 Q201's lone pin (collector) about 3 V lit, 4.1 V with no current; 5 U202 pin 5 (VA1)
0.20 V.  D201's rework is withdrawn (REVB 33: turned round it would short its two lands).  Later: the scope on J603 TAP -4V2 for REVB 31.

**Before Prompt 174 (the AMOD-P march, paused)**, what was next (both boards' cables were on p11):

* p10 (the clipper) and p12 (the LEDs) want an amplitude or DC sweep, not a frequency sweep (to be written), and p10
  reads OUT on high impedance (board A's JP101 TERM out).  p13 (the AM loopstick) needs a loopstick coil on the tile and
  AMOD-A's a4 in front of the ADC.
* Then the rest, one reply per setup ("p5"); the session answers each
  with the next "**go to pN on both boards**".
* If a sweep ever looks wrong again: the barrel (`ONLY=ecp5 amodp_both.sh p0chk`, it should read 0 dB), then the
  AMOD-P boards swapped between board A and the Icepi.  For a tile with a coil, `amodp/amodp_fit_p4.py` shows how to
  fit the real part before blaming the board.
* The Icepi's ADC is high impedance: a tile made for 50 ohm (p4-p9, p11) shows its handbook curve only with p1 after
  it (tile OUT -> a third short cable -> p1 IN, p1 OUT -> the Icepi's ADC IN).  amodp.py spots that and divides p1 out.
  Without it the Icepi's curves are the unterminated ones (also worth having, and computed in its dashed line).
* The crystal (p8) takes about a minute and a half (a search in 50 Hz steps, then 5 Hz steps); p10 (the clipper) and
  p12 (LEDs) want amplitude sweeps rather than frequency sweeps: to be written when we get there; p13 the loopstick.

Then, still open: test 4 (the hour-long soak, Jason sets it up); CONFIGS 3 (the microSD card, above), 2 (the Fluke on USB USER,
REVB 20), 5 (a monitor on mini-HDMI), 6 (board B); the cable tests 5-7 of Response 146's list; the AMOD-A board.

## The visits

| visit | what | Jason's time | state |
|---|---|---|---|
| 0 | unwrap, mark A/B, photos, jumpers | 15 min | board A done 2026-11-16 |
| 1A | board A: the supply on J601; the staircase; the eight LEDs; the Fluke along the RAILS header | 5 min | 2026-11-16: staircase pass, LEDs pass, 7 of 9 rails pass; +5V/+5VA 4.22 V from the leads: **re-read with thick leads next** |
| 1B | board A: USB PROG, USB USER, three SMA cables, Ethernet, microSD; then the session alone (an hour or more) | 5 min | ran 2026-11-16 17:00-18:00 after the USB PROG rework: 66 pass; open: REVB 20 (USB USER), the microSD (CONFIGS 3) |
| 2 | board A: both USB out for the cold-boot test; then the two generators and the scope on the six SMAs; then the session alone | 10 min | |
| 3 | board A: the sit-down session: LEDs, buttons, gain and source jumpers, the LED and photodiode, the taps, the power-on scope shot, HDMI | 30-40 min | |
| 4 | board B: visits 0 and 1 again | 10 min | |

## What is known so far

**The pin audit (2026-11-16, `PIN_AUDIT.md`).**  Every IC's supply pins, 39 pairs and 145 FPGA lines were checked by
script.  It found nothing new beyond REVB 12 and 13.  One finding from the IcepiZero audit applies here: **the Pmod
sockets are mirrored against the Pmod spec (REVB 14)**, so no third-party Pmod goes in the usual way.  Jason
(2026-11-16): rev B follows the standard, and rev A boards are marked non-standard; they mate only with the AMOD/RF-MOD
rev A plugs (some of those came in, untested).

**Board A, visit 1A (2026-11-16).**
* Staircase all in constant voltage: 1.0 V 0.000 A, 2.5 V 0.090 A, 4.0 V 0.386 A, 5.0 V 0.388 A.  No short.
* At 5.0 V: **0.385 A** with the FPGA unconfigured, steady within 1.1 %.  The eight POWER LEDs are lit.
* Rails: +3V3 3.331, +1V1 1.106, +2V5 2.508, +3V3_ADC 3.296, +3V3_DAC 3.293, +1V0_PHY 1.011, -4V2 -4.115 V, all pass.
  +5V 4.220 and +5VA 4.226 V are low: the supply gave 5.00 V, J601 saw 4.51-4.54 V (the BNC cable and thin wire), and
  D601 with F602 took another 0.30 V (normal for the SS34).  REVB rows 10 (J602's labels, accepted) and 11 (the input's
  losses, candidate).
* Two bench-tool rules were wrong on the real board and were fixed in `visit1.py`; both dry runs pass again:
  * "the current rises with the voltage" (the bucks draw constant power) is now a check on power;
  * "any negative reading is -4V2, so the walk is over" now needs seven rails first.

**The photos (2026-11-16).**  Every part position populated; pin 1 and polarity as drawn wherever readable.  JP501 has
no shunt: the session's "shunt on JP501" was a misread of a slanted photo.

Before the board, what was written and dry-run (2026-11-15/16):

* `gateware/bringup/build/bringup.bit` (version 20261115): every clock meets timing; `make sim` 60 checks, `make test`,
  `make sim-eth` 61 checks, `make sim-hdmi` 28 checks and the co-simulation (`make cosim`) all pass.  It now tests every
  connector: the RGMII data path, the microSD socket, USB USER's lines and HDMI were added on 2026-11-15.
* `bringup/bench.py`: every visit is a command (`v1a`, `rails`, `v1b`, `coldboot`, `v2`, `step NAME`, `report`,
  `where`).  `python3 bringup/test_bench.py` runs all of them against the simulated board and simulated instruments:
  206 checks pass, among them 22 injected faults (a shorted supply, crossed or missing cables, a missing card, jumpers
  not moved) that each give a worded finding.
* **What the dry run does not prove** is listed in `bringup/README.md` under that heading and in
  `gateware/bringup/README.md` ("What only the board can settle").  In short: the E3646A and Fluke 45 paths have now run on the
  real bench (visit 1A); nothing that opens the board's serial port has run; openFPGALoader has not been run; the Ethernet-on-the-wire test, the kernel-log
  reading and the USB-power test are written and untested; every analog pass window is a design number on an ideal
  simulated chain; the staircase's expected currents and the cold-boot current rule are estimates.  Expect the first
  minutes of each visit to find some of these.

## For lab-instrument-control, when its instruments are on this board's bench

This session changed nothing there.  Noted while writing the tool, to be fixed with the instrument in hand (the
library's rule is to measure before changing a driver):

* `SDS2104X.channel()` returns `'ONEMeg'`/`'FIFTy'` and `trigger()` returns `'RISing'`/`'AUTO'`, but they take `'1M'`/`'50'`
  and `'rising'`/`'auto'`: settings read back cannot be handed straight back to restore them (bench.py translates).
* `SDS2104X.waveform()` cannot bound the record length; `SDG1032X` has no `q()`; the 33220A has no voltage limit of
  its own (bench.py enforces +-1.25 V into 50 ohm).
* `Fluke45`'s default port named the adapter that now carries the BK 9130; another session was already editing
  `fluke/fluke_45.py` for that on 2026-11-16.  bench.py always passes the port from `bench_config.json`.

## Rules the session keeps on this bench

* Nothing is switched on (supply, generator) unless this project holds the claim on that channel
  (`bench_claims.py`), and every cable is checked by a harmless signal before a full-level one.
* The supply's switch is the PC's; outputs are left off, and instruments put back as found, when the board leaves.
* Root commands are Jason's, given in the chat as a block to paste.  None is needed for anything here.
