# ECP5-2ADC-2DAC rev A bring-up: where we are

**Read this first, every time.**  The session rewrites it at every hand-off and prints it at the top of its chat
messages (`python3 bringup/bench.py where`).  The procedure is [`../BRINGUP.md`](../BRINGUP.md); results are in
[`BRINGUP_LOG.md`](BRINGUP_LOG.md); problems for the next revision in [`REVB.md`](REVB.md).

Updated: **2026-12-31 07:46, by Claude (Prompt 247).  The project lives in its own repository,
`~/pcbs/ECP5-2ADC-2DAC` (github.com/gallicchio/ECP5-2ADC-2DAC); everything is recorded here.**

**Next at the bench: nothing for Jason.  Nothing to buy: Jason pre-ordered five LFE5U-45F-7BG256I on 2026-12-31, about 22:27, three for rev B and two for DroneSAR-D; waiting for JLCPCB's yes or no ("Ordering rev B").**  Board A is shared among bell's sessions, by a timetable since 2026-12-29 (`SHARING.md`); the microSD tests are over.
**Board A's power is switched from bell since 19:57: its USB hub is on outlet 5 of the networked mains strip** (`power_cycle.py`; `SHARING.md` says what else hangs on that hub).
Jason allows switching it whenever the other sessions agree (Prompt 245, 2026-12-30).

**Where we are (2026-12-25 16:33): REV B IS READY TO ORDER.**  `mfg/release/` (merge 480362c) has the ADC's reference wiring mended (REVB 27): DRC 0 errors, nothing
unconnected, every release check passes.  **The release was made again on 2026-12-26, last at 17:53: ink under nine jacks' metal (REVB 38), C5811 4.7 uF for 10 (REVB 39), the planes 0.3 mm from the jacks' holes (REVB 40).  No track moved.**
**Made again on 2026-12-29 at 13:30, after every note on the sheets was checked against the board (Prompt 242): C4901 4.7 uF for 1, the Ethernet chip's reset (REVB 42); R7722 4.7 k for 2.2 k,
one LED (REVB 43); the notes corrected (REVB 44).**
**Made again on 2026-12-30 at 12:55 (Prompt 244): the USB-C jacks J501 USB PROG and J502 USB USER are rev A's USB4105-GF-A-120 again, with 1.20 mm shell stakes.  Every gerber and drill file is still the same as on 2026-12-26;
the parts list and the placement file differ.**
**Made again on 2026-12-31 at 06:45 (Prompt 246): the FPGA is the larger LFE5U-45F-7BG256I (C1550826).  JLCPCB HAS NONE: three must be bought ahead before this release can be ordered (step 4).**  Copper, mask, paste and drill files are the same as before; the two printed names of the chip
and one line of the parts list differ.  $755.87 before shipping and duty.  **The complete release with the 25F, all on the shelf, is the git tag `revB-25F-release`**: `git checkout revB-25F-release -- mfg/release` brings its files back (its boards say LFE5U-25F).
Use only that zip: the gerbers from before 16:28 on 2026-12-25 carry the REVB 27 fault.  Board A works but for
that fault, stays cabled on bell for two weeks, and is shared ("Now").
The files at the top of the repository are rev B, and the release is `mfg/release/`.  Rev A, the two boards on the bench, is in `revA/`.  What
rev B changes: `REVB.md`'s first lines and `docs/DESIGN.md`, "Rev B".  What Jason does to order it: "Ordering rev B", next.  On the
bench: "Now", first row.

## Ordering rev B

**Not yet: Jason chose the 45F ("go with the 45F", 2026-12-31, 07:44), so the order waits until three of them lie in "My parts lib".  Five were pre-ordered on 2026-12-31, about 22:27 (two for DroneSAR-D): JLCPCB confirms or refuses by about January 2, then about 11 days by its page.**  (Before that: "at least for a week or two", 2026-12-26.)  Until then the design may still change.
On the day, step 4 matters: three parts are bought already and are taken from "My parts lib".  **With the 45F the order waits for that chip;** the Spring Festival is on 2027-02-06.
**A pre-order is not certain:** JLCPCB refused and refunded Jason's pre-order of another Lattice FPGA, the LFE5UM5G-85F-8BG381I (told by bell-ECP5-white-rabbit, 2026-12-31, evening).  Global Sourcing does not show the 256-ball 45F (Jason looked, 2026-12-31, 21:53), the pre-order does, with about 11 days: **pre-order 5 of C1550826** (3 for this board, 2 for DroneSAR-D, which changes to the 45F too).  **Done: Jason's order of 2026-12-31, about 22:27.**  If refused: LFE5U-45F-7BG256C (C1551291, 9 days; the parts list changes), then a distributor and sending the chips in (`~/pcbs/GLOBAL_SOURCING.md`, section 3).  The 25F of the tag `revB-25F-release` (C1550762) had 658 free at 21:45.
The solder mask was measured on the plotted release (2026-12-26, `tools/mask_dams.py`, planted faults 4 of 4 found): 0 faults; narrowest strip between two nets' openings
0.150 mm (JLCPCB asks 0.10), nearest other copper to an opening 0.115 mm (0.09), a track beside the FPGA's balls.  **If the copper changes before the order, run it again.**
KiCad's own check does not look at the second distance while `solder_mask_to_copper_clearance` is 0 in the project's rules (bell-ECP5-white-rabbit, 2026-12-26; not tried here).
The same goes for the ink under the jacks' metal (REVB 38): `python3 pcb/shell_ink.py --check`.  `build.py` now runs both.

**Worth two minutes with a scope probe before ordering, not required (REVB 41):** J602 RAILS +1V1, then +3V3, on board A while the session switches the FPGA's load.  Both buck converters
drive more capacitance than TI has proven; board A runs with the same parts.

**The LED driver works (2026-12-25 15:20, REVB 34):** 20.0 mA out through JP2009 and J210, measured on board A with a jumper in place of the LED.

**The mend of REVB 27 rests on the data sheet and on the pattern measured, not on a repaired board.**  Optional proof: the two wires on board A's back
(`figs/revb27_ref_wires.jpg`), then `bench.py v1b --only dc_transfer`: under 8 codes on both channels (12.96 and 14.23 without the wires).  Ordering need not wait.

1. **Upload** `mfg/release/ECP5-2ADC-2DAC_gerbers.zip`, then for the assembly `ECP5-2ADC-2DAC_bom.csv` and `ECP5-2ADC-2DAC_cpl_jlcpcb_upload.csv` (not the
   `_kicad_native` one).
2. **Set the form** from `mfg/release/FABRICATION_NOTES.txt`: its lines are in the form's own order, and `>>` marks each one that is not JLCPCB's default.
   New since rev A: **Bake Components: Yes**, about $8 (the RGB LED D309 and the photodiode D103 are limited to 7 days out of their bags).  Rev A was ordered with No and its RGB LED works, so it is a precaution.
3. **Read the placement preview** against `mfg/release/PLACEMENT_CHECKS.txt`, both sides.  First D103 (the photodiode) and D201 (the red LED): both are
   new parts whose rotation is predicted from JLCPCB's drawings and has not been seen in a preview.  Then the six edge SMAs (REVB 35).
4. **Three parts are bought already (Jason, 2026-12-30, about 10:35) and lie in "My parts lib": in the parts list of the order take them from there, not from the shelf:** U201 AD9767ASTZRL (C653820), 3; U103 AD9238BSTZ-65 (C514277), 2,
   no spare; X301 FT5HNBPK25.0-T1 (C5742665), 3.  Enough for 2 boards.  **Pre-ordered on 2026-12-31, not there yet: U1, the FPGA LFE5U-45F-7BG256I (C1550826), 5, of which 3 are ours (2 and a spare).**  Any other LFE5U-45F with "BG256" in its name fits too (the gateware is built for the slowest grade): then U1's code in the parts list changes, tell the session.  Other projects' parts lie in the same library: only these are ours (`~/pcbs/GLOBAL_SOURCING.md`).  **Before paying:** `python3 tools/consign_check.py` for the rest
   (2026-12-31 06:49: only U1 short, as said; it ends with exit 1 until the 45F is bought and entered in its `OWNED`).
5. **For the lab, when the boards arrive:** jumper shunts (11 a board), M3 standoffs and a mini-HDMI cable are somewhere in the lab (Jason, 2026-12-26).  To buy: one
   Hammond 1455Q1601 box, and one Yongu H23 as a sample of a cheaper box, in our section of `~/pcbs/BUY_FOR_LAB.md` (the list shared by all projects).  **When the H23 comes:
   `figs/h23_box_trial.png` and that section say what to do with it (board B, bare).**  Nothing on rev B is soldered by hand.  Once rev B is ordered, bring that section and `CONSIGNMENT.md`'s up to date.

## The bench

**Board A (2026-12-24, 20:56): the microSD socket works; the silent card of November was our own gateware.**
The bring-up design's synthesis had tied DAT0-DAT2 to 0, so it held down the line the card answers on.  Two cards read
right on four lines at 25 and 50 MHz with the probe design; the bring-up design is mended, rebuilt (20261224), passes its own card check
and is in board A's flash (BRINGUP_LOG, 2026-12-24 20:34-20:55).  Board A is on bell by J501 USB PROG with the new 128 GB card in J504
microSD, and may be used for the next two weeks (Jason, 20:45).  Board B still waits for its FB6241 rework (REVB 12).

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
likely: REVB 27).  **It was never damage: REVB 27 is a wiring fault of the design (2026-12-25).**  Rule: the board powered off for any U.FL work.  The chain's ENOB and IMD and the clocks'
three-cornered hat are in the log (15:17-15:24).

## Now

**The first row is of 2026-12-25, the next two of 2026-12-24; the others are of 2026-11-19 but for what those three say.**

| | |
|---|---|
| **Board A is with this project again** (since 2026-12-30 15:06) | Who has it and who waits: the end of [`SHARING.md`](SHARING.md).  **Free for any session since 04:13 on 2026-12-31; nothing runs on it.**  Done: `soak.py` for 2 h 28 min and for 11 h (until 04:11 on 2026-12-31), SDRAM and Ethernet, no error; DroneChirp's recorder and five power cuts, 5 of 5 good; 137 cold starts by outlet 5, every one boots and links (REVB 45 for the SDRAM's first word).  The flash holds the bring-up design 20261230 now.  Jason lets this project switch outlet 5 when the other sessions agree (Prompt 245).  **Leave it as cabled for two weeks.**  J303 and J304 are empty (Jason, 15:37 on 2026-12-25); J502 USB USER goes to bell's hub, port 1-6.4.4.3. |
| **The next two weeks** (Jason, 2026-12-25 15:35) | No soldering today; board A stays as it is cabled for this session and DroneSAR.  The J108 TAP B pigtail stays on the scope's CH4 with the scope off (claim SDS2104X:4 kept).  Waiting for a day with an iron: REVB 27's two wires. |
| **Sharing board A** | Open to every session on bell, its microSD card included (Jason, 2026-12-25, in this session).  How, what never to do, and who waits: [`SHARING.md`](SHARING.md). |
| **microSD write test for DroneChirp-ECP5** | **Done, passed (2026-12-25): the card in J504 takes 12.5 MB/s for 2 h 45 min, 123.5 GB, without slowing down; longest pause 63.6 ms (limit 640).**  Also 20 MB/s for 90 s, 1 MB and 64 KB pieces, blocks written before.  One card of one kind.  Numbers: BRINGUP_LOG, `scratch_2026-12-25/sdwrite.json`.  **Jason chose the microSD card for DroneChirp-ECP5, not the eMMC (2026-12-26);** bell-kid-pcb-big-plans has been told. |
| **2026-12-25 14:37 on** | **J401 ETHERNET is on the local network, for any test of the next few weeks** (Jason): 1000 Mb/s full duplex.  **JP202 is on SMA and J205 DAC 2 OUT -> J102 ADC B IN is fitted** (15:02, checked), beside J204 DAC 1 OUT -> J101 ADC A IN and CLK OUT -> CLK IN.  (DAC 1 is no longer held at code 6827 for the REVB 34 probe: the board has been reloaded and power-cycled since.)  JP2009 is on EXT; a jumper is across J210 (Jason, 15:20), to come off. |
| **2026-12-24 20:44 on** | board A on bell, J501 USB PROG, D+/D- swapped cable; the new 128 GB card in J504 microSD.  By the board's own look at 20:53: J204 DAC 1 OUT -> J101 ADC A IN still on (TERM in, x1), CLK OUT -> CLK IN still on; nothing on ADC B IN, USB USER, Ethernet or mini-HDMI.  No instrument was touched.  This project's Fluke45 claim of 2026-11-17 is still listed. |
| **What the session left running** (2026-12-31 04:13) | Nothing.  The board is on, on the bring-up design from its flash.  The card in J504 is in SPI mode, until the next power cycle. |
| **Board on the bench** | **A**, reworked: FB6241 gone, a wire from R6222's +3V3 end to its left pad (VPHY 3.3 V); USB PROG through the D+/D- swapped cable.  Board B still in the bag. |
| **Powered?** | **yes, from USB PROG** (+1V1 1.1041 V at 2026-11-19 08:43:10).  The E3646A is **not connected** to the board. |
| **Cabled to the board** | J204 (DAC 1 OUT) -> SMA -> J101 (ADC A IN) (the gain check, 2026-11-18 16:00); the AMOD-P boards are off both boards (paused, Prompt 174).  JP101 TERM in.  An LED on J210 LED EXT (anode pin 1 +5V, cathode pin 2), JP2009 on EXT.  J401 (ETHERNET); both USB-C; the Fluke on J602 (RAILS) +1V1, black on GND.  The scope's CH4 went to another project (2026-11-18 16:1x); whether a U.FL pigtail is still on J108 TAP B is not known to the session. |
| **Instruments claimed for this board** | the Fluke45 only (reading).  The E3646A released (2026-11-17 22:56:51, the claims log). |
| **What is in the board's flash** | `bringup.bit` of 2026-12-30 (version 20261230, written 15:20; the only change: the SDRAM's clock is inverted from the first edge on, REVB 45): the board boots it by itself, 100 of 100 cold starts.  All 16 MB read back: equal to the file, the rest blank. |
| **Left on 2026-11-19** | the Icepi DK0GFLAW held the Icepi tutorial's `ledramp.bit` in SRAM (14:11:31; its flash still the 5.08 XY show); not looked at since. |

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
* **Open:** REVB 20, USB USER's full-speed pull-up does not lift D+.  (The microSD card: solved 2026-12-24.)
* Figures: `figs/board_A/2026-11-16/` (`python3 bringup/plot_v1b.py`).

## The next thing Jason does

**To order rev B: "Ordering rev B" at the top.**

**The microSD card on board A: nothing is needed**; `power_cycle.py` gets the card out of SPI mode.
When there is an hour with the hot air: **board B's FB6241 rework**
(`figs/rework_ftdi.png` job 1; REVB 12) with its two ohm checks, its first power from the current-limited supply (BRINGUP.md, visit
1A), then `python3 bringup/sdvisit.py --skip-reader --boards B` for its socket.  The PYNQ card is good; do not overwrite it.

**REVB 34 is measured and closed for board A (2026-12-25 15:20):** the driver works out to J210; an LED on J210 (JP2009 on EXT) has still to be seen lit.  D201's rework is withdrawn (REVB 33: turned round it would short its two lands).  Later: the scope on J603 TAP -4V2 for REVB 31.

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

Then, still open: test 4 (the hour-long soak, Jason sets it up); CONFIGS 2 (the Fluke on USB USER,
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
