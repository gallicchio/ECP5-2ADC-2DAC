# ECP5-2ADC-2DAC board A: the hardware configurations still to run

Written 2026-11-16 night, after the tutorial's tests pushed every interface board A can test by itself (results in
[`BRINGUP_LOG.md`](BRINGUP_LOG.md) from 18:12 on, and the tutorial repo's README, "How fast board A goes").  Each
configuration below is one cabling: what it settles, exactly what goes where, the jumpers, what the PC runs, and what
a pass looks like.  The PC switches every generator output and supply; leave them off when you connect.  **Power the board off (unplug J501 USB PROG) before fitting or removing anything on a U.FL tap** (REVB 27).

The board's connectors, by name and designator (left end, top to bottom: J301 CLK IN, J302 CLK OUT, J101 ADC A IN, J102
ADC B IN, J204 DAC 1 OUT, J205 DAC 2 OUT; right end: J401 RJ45, J501 USB PROG, J502 USB USER, J503 mini-HDMI; J504
microSD on the back).  The instruments: **SDG1032X** (2 channels, 30 MHz), **33220A** (1 output, 20 MHz),
**SDS2104X Plus** (4 channels), **Fluke 45**, **E3646A**.  "BNC-SMA" means a BNC cable ending in an SMA plug (six on the
bench), or a BNC cable with an SMA-BNC adapter.

Before any of them: **put the bring-up design back** (the FPGA holds whatever tutorial design ran last): unplug and
replug J501 USB PROG (the board boots `bringup.bit` from flash), or
`openFPGALoader -c ft2232 gateware/bringup/build/bringup.bit`.

## 0. As left tonight (no instruments)

| from | to | cable |
|---|---|---|
| PC USB | J501 **USB PROG** | the swapped (green/white crossed, labelled) USB-A-to-C cable |
| PC USB | J502 **USB USER** | USB-C cable |
| lab switch | J401 **RJ45** | Ethernet (gigabit link) |
| J204 **DAC 1 OUT** | J101 **ADC A IN** | SMA-SMA |
| J205 **DAC 2 OUT** | J102 **ADC B IN** | SMA-SMA |
| J302 **CLK OUT** | J301 **CLK IN** | SMA-SMA |

Jumpers as BRINGUP.md's table (TERM in on A and B, SRC on SMA, GAIN x1, JP3001 as it was).  Power from USB PROG; the
E3646A off (its claim released at 20:14).  In this configuration the tutorial's `dev/tools/boardtest/all.py` passes
everything it checks (11 of 13; the two LED lessons need eyes; re-run 2026-11-17 01:38-01:40 after the night's changes).
Stop the tutorial's IIO bridge first: it holds UDP port 50011, which the Ethernet lessons bind.

## 1. Generators and scope: visit 2, plus tonight's questions (about 40 minutes)

The three SMA-SMA cables off.  Then:

| instrument | channel | to | cable | the PC sets it to |
|---|---|---|---|---|
| SDG1032X | **CH1** | J101 **ADC A IN** | BNC-SMA | sine, load 50 ohm, 1 Vpp; 100 kHz-30 MHz |
| SDG1032X | **CH2** | J301 **CLK IN** | BNC-SMA | 10 MHz sine 1 Vpp, then 0.3 Vpp |
| 33220A | **Output** | J102 **ADC B IN** | BNC-SMA | sine 1 Vpp (load 50 ohm) for visit 2; **DC 0 V, output ON** for step 1c |
| SDS2104X Plus | **CH1** | J204 **DAC 1 OUT** | BNC-SMA | **50 ohm** input (or 1 Mohm with a BNC 50 ohm feed-through), DC |
| SDS2104X Plus | **CH2** | J205 **DAC 2 OUT** | BNC-SMA | the same |
| SDS2104X Plus | **CH3** | J302 **CLK OUT** | BNC-SMA | 50 ohm |
| SDS2104X Plus | CH4 | nothing (or a U.FL pigtail on J107 TAP A) | | |

Jumpers: JP3001 (CLK IN TERM) **in** for the SDG.  Type **"v2 ready"**: `bench.py v2` runs visit 2 as planned.  Then,
for REVB 21 and 22 (new tonight), the session loads the tutorial's `fast.bit` (DACs at 125 MS/s, ADCs at 62.5 MS/s) and
runs 1a-1d with the table's cabling; 1e and 1f each change one thing, said there.  **1a-1d done 2026-11-17 09:08-09:14**
(the scripts and results in `configs1/`; the scope's channels must be at probe 1x for these cables: they were at 10x):

* **1a. The ADC side alone (REVB 21):** the SDG's CH1 at 5, 10 and 20 MHz, 1 Vpp, into ADC A; ADC A's 2nd and 3rd
  harmonics.  Pass for the ADC side: below -45 dBc at 10 MHz.  Last night through the DAC and cable: -45 dBc at 6 MHz,
  -26 dBc at 11 MHz.  If ADC A alone is clean, the DAC stage makes the distortion; if not, the OPA1612 front end.
  **Done: not clean** (-28/-23 dBc at 10 MHz, -17/-25 at 20 MHz, slew-limited at about 27 V/us): the front end (REVB 21).
* **1b. The DAC side alone (REVB 21):** `fast.py --tone 5e6` etc. on DAC 1, the scope's FFT on CH1 (50 ohm): the DAC's
  own harmonics at 5, 10, 20 MHz.  **Done:** a 3rd harmonic of -49 to -53.5, -42, -35.5 dBc; the 2nd at the scope's own
  level.  And the DAC-to-DAC cross-talk: -62 to -75 dB (REVB 22).
* **1c. Cross-talk, the ADC side (REVB 22):** the 33220A at DC 0 V, output ON (a 50 ohm source: ADC B terminated); the
  SDG's CH1 at 3, 10 and 30 MHz into ADC A; what ADC B sees, in dBc.  Last night DAC-to-ADC: about -53 dBc at 3 MHz
  (A into B) and -45 dBc at 30 MHz (B into A).  If ADC B sees about that, the coupling is on the ADC side.  **Done:**
  -85 dBc at 3 MHz, -74.5 at 10, -49 at 30: not the ADC side below 10 MHz, nor the DAC side (-62 dB): the cables' ground
  loops, probably (REVB 22's test is in configuration 0).
* **1d. CLK IN's limits with a sine:** the SDG's CH2 at 1, 10 and 30 MHz, at 1 Vpp, then 0.3 Vpp.  Last night a 3.3 V
  square wave from CLK OUT counted exactly to 300 MHz; a generator's sine is the harder case.  **Done: exact** at 1, 10,
  30 MHz at 1 and 0.3 Vpp, and at 10-30 MHz down to 0.03 Vpp; a 1 MHz sine below 0.3 Vpp double-counts (REVB 26).

* **1e. The two ADC channels' timing skew** (an open question of the tutorial's 1.15: equivalent-time sampling finds
  A and B 0.01-0.02 ns apart, the 25 MS/s designs 0.6-0.7 ns; nextpnr models both ADC clock pins at the same 0.25 ns
  from the clock net, so the tools can't tell).  **Recable:** the 33220A's BNC-SMA off J102 (**ADC B IN**; on the board's
  edge "ADC B / IN"); the SDG's CH1 cable off J101 (**ADC A IN**); a **BNC tee** on the SDG's CH1 output, and from the
  tee two BNC-SMA cables of the same length to J101 (ADC A IN) and J102 (ADC B IN); JP101 and JP201 (the TERM jumpers
  beside each input, printed "50Ω IN") stay in;
  the SDG's CH1 a 5 MHz sine, 1 Vpp, load high-Z (the two 50 ohm TERMs in parallel are its 25 ohm load).  The DACs'
  own paths drop out.  The session runs
  `capture.sv` (the TCXO's clock straight to both ADC clock pins, E4 and R2) and `fast.sv` (the ADC clocks from a
  register) and compares B - A in each: the difference is the clock pins' skew.  **Done 2026-11-17:** B's path 0.106 ns
  the shorter with capture.bit, 0.27-0.28 ns with fast.bit (`configs1/run_1e.py`).

* **1f. ADC B's 1.9 s steps (REVB 24)**, no generator: **configuration 0's cabling** (every generator and scope cable
  off, the three SMA-SMA cables back: J204 DAC 1 OUT -> J101 ADC A IN, J205 DAC 2 OUT -> J102 ADC B IN, J302 CLK OUT ->
  J301 CLK IN), so run it first or last.  In the tutorial's `src/verilog`: `make load-ddc_awg` (the steps come with
  ddc_awg.bit, not udp_awg.bit), the bridge (`python3 iiod_bridge.py &`), then `python3 trng.py --seconds 60`: it
  prints each channel's "10 ms means wander"; with the steps, B's is 0.13-0.16 codes and A's 0.02-0.03.  First as
  cabled, to see it is there; then, 60 s each: (1) the two DAC cables crossed, **J204 DAC 1 OUT -> J102 ADC B IN and
  J205 DAC 2 OUT -> J101 ADC A IN** (does it move to A?); (2) back as configuration 0, then J102 ADC B IN with a 50 ohm
  SMA terminator instead of its cable (the ADC side alone); (3) back, then **the board's power moved to J601 (5 V IN)**
  first (the E3646A's output 1 leads connected to J601 (5 V IN), red to +5V, black to GND, by Jason; then its output on at 5.0 V, 1 A limit, by the session: the board switches over to it), and only then
  J501 (USB PROG) unplugged: the board stays powered and keeps its bitstream, and the bridge needs only Ethernet.
  (Unplugging USB PROG while it powers the board switches the board off.)  Received Ethernet frames were ruled out remotely (REVB 24).  The period
  (1.895-1.899 s) drifts like an RC timer's, so a warm finger on candidate parts while trng.py runs, watching whether
  the flips come faster, may find it.

The generators off and the three SMA-SMA cables back afterwards (configuration 0).

## 2. The Fluke on USB USER (REVB 20; 10 minutes)

Configuration 0, plus the Fluke 45's probes.  The bring-up design loaded (above).  The USB USER cable (J502) in.

| step | the PC runs | Fluke black on | Fluke red on | expect if all is well |
|---|---|---|---|---|
| 2a | `python3 gateware/bringup/host/ecp5bu.py gpio usb_pullup=1` | GND (a J602 even pin) | D501's **anode** (the pad toward R6313) | about 3.3 V less 1 k x 0.3 mA: 3.0 V |
| 2b | (the same) | GND | D501's **cathode** (the pad toward R6311 / the FPGA) | 2.3-2.7 V; below 2.0 V the PC never sees D+ high |
| 2c | (the same) | GND | R6313's **H13 end** | 3.3 V (if not: H13 is not driving) |
| 2d | `... gpio usb_pullup=0` | GND | **R6322's connector end** (D-) | about 0 V; last night the FPGA read D- high at rest |
| 2e | (the same) | GND | the same, **USB USER cable out** | 0 V |

Tonight's FPGA-side test already showed D501 is not backwards (REVB 20); 2b and 2d say whether D+ rises at all and
where D-'s high comes from.  Probes away afterwards.

## 3. The microSD card (solved 2026-12-24; [`figs/microsd_tails.png`](figs/microsd_tails.png))

**It works on board A: two cards, native SD mode on four lines at 25 and 50 MHz, and SPI mode.**  The fault was the bring-up
gateware's: the synthesis had tied DAT0-DAT2 to 0 (BRINGUP_LOG 2026-12-24 20:45).  `bringup.bit` 20261224 is mended and in board A's
flash.  What follows is kept for board B: the same visit (`python3 bringup/sdvisit.py --skip-reader --boards B`, after its FB6241
rework) and the checks behind it.  The paragraphs up to "The short visit" are the state before that evening.

A new card has been in J504 since the morning of 2026-11-16 and answered nothing: the bring-up's SPI-mode check got no
answer to CMD0 (five runs, 2026-11-16 and 17), and a pin-level probe that evening got none in native SD mode either.
**The design was gone through on 2026-12-23 and no fault was found in it** (the list is in BRINGUP_LOG, that date):

* **The card was in properly.**  The photos of 2026-11-16 08:45 show its label out (so its contacts face the board) and
  its end 2.6-2.7 mm past the long edge of the socket's mouth: the locked position on HRO's drawing of the TF-01A is
  2.65 mm.  "Not seated" and "upside down" are out for that morning; the card may have been moved since.
* **The socket is the right way round and its pads carry the right lines**: the drawing's pad order (CD, 8 ... 1, pin 1
  at the latch side), the footprint, the board file's pads, the photo's nine tails and the card's own pin order agree.
* **The copper is whole**: each of the six lines runs unbroken from its tail to its FPGA ball; tail 4 reaches the +3V3
  plane and tail 6 the ground plane; KiCad's DRC has 0 unconnected, and JLCPCB flying-probed the bare board.
* **The FPGA's side is right**: the six balls are bank 3 at 3.3 V, the bit stream puts the ports on them, and the
  bytes it sends are the standard ones (CMD0 = 40 00 00 00 00 95, at 390 kHz, after 80 clocks).

**The card is good** (2026-12-24 20:29, in a reader on bell: 15.6 GB, every read clean, on four data lines).  It holds a PYNQ 3.1
system, so it is not the blank card the log took it for: **write nothing to it** until Jason says so again.

What nothing has proved yet: **J504's nine solder joints and its
eight springs**, and the FPGA's **solder balls** for CLK (T15) and CMD (P12).  The card needs VDD, VSS, CLK and CMD
all four to say anything in either mode, so one bad joint among tails 3, 4, 5, 6 is enough.  The probe design of
2026-11-16 was not kept, so its result cannot be checked; and "the FPGA's pins read back what they drive" is the pin
seen from inside the FPGA: it does not show that a level reached the socket.

### The short visit (Prompt 222, 2026-12-24): one command, then only your hands

**Steps 1 and 2 are done for board A's card (2026-12-24 20:32): start at step 3 with `python3 bringup/sdvisit.py --skip-reader`**, which
remembers what the reader found.

Bring: the card that was in board A, a second microSD card if there is one, a USB card reader, the USB-A-to-C cable with D+ and D-
swapped.  Nothing else is cabled to a board.  In a terminal on bell: **`python3 bringup/sdvisit.py`**.  It sees each step happen,
says the next one (with a beep) and keeps everything in `bringup/data/sdvisit_<date>_<time>/`.  Nothing needs typing; Enter
means "go on without waiting", Ctrl-C ends it with a summary.  Nothing is written to a card or to a flash.

| | your hands | the script | a pass |
|---|---|---|---|
| 1 | the card out of board A's J504 microSD (push it in 1 mm, let go), into the reader, the reader into bell | the card's size, partition table, files if it is mounted, kernel errors; unmounts it | "ok card 1: the reader sees ... GB".  **Nothing seen: that card is dead, and it may be the whole story** |
| 2 | the second card the same way (or skip) | the same | the same |
| 3 | board A, **J504 empty**: J501 USB PROG -> bell with the swapped cable | IDCODE; `sdprobe.bit` into the FPGA; the six lines measured with no card | "ok lines", rise times of 300-600 ns |
| 4 | the card into J504: label out, contacts toward the board, until it clicks | sees it by the lines' load; then every check of 3d, and that it is the card the reader saw; if it answers, also the bring-up design's own check (the one that failed in November) | "SO the card and all its lines work", then "the bring-up design's own check: the card answers" |
| 5 | only if it says **PRESS**: a gentle push on the card, the socket's lid, each tail | shows the six lines live, CARD or open | "FOUND ... only while it was pressed" names the joint or the spring |
| 6 | the card out; the second card in (or skip); then unplug board A | the same checks | the same |
| 7 | **board B only if it has had the FB6241 rework**: steps 3-6 on it; else Enter or Ctrl-C | the same | the same |

**Board B cannot be tested as it comes out of its bag.**  Its FT2232H has the fault board A had: 1.8 V on VPHY and VPLL, which need
3.0-3.6 V (REVB 12; board A read 1.78 V and never attached until it was reworked).  The swapped cable mends only the other
fault (REVB 13).  First, with a soldering iron and hot air: `figs/rework_ftdi.png` job 1 (FB6241 off whole; a wire from R6222's right
end to FB6241's LEFT pad only; the two ohm checks before power).  Board B has never been powered either: its first power
belongs on the current-limited supply (BRINGUP.md, visit 1A).  Its flash is blank, which the script does not mind.
Board B by itself, later: `python3 bringup/sdvisit.py --skip-reader --boards B`.

What the results mean:

| board A says | then |
|---|---|
| all right with a card the reader read | the socket, the solder and the gateware are good; November's silence was that card or how it sat |
| a line "rises no later with the card in" | that line is open at J504: its tail's joint or its spring; step 5 says whether pressing mends it.  Reflow the tail, or a new socket |
| every line loaded, still silent, with a card the reader read | VDD or VSS: 3c with the Fluke, board still powered: tail 4 3.3 V, tail 6 0 V.  Both right: a second card, then board B (a fault of every board, or of this one?) |
| the probe works and the bring-up design's check fails | the fault is in that design, not on the board (so it was, 2026-12-24) |

The checks one by one, for when a step needs repeating by hand:

| step | you do | expect | if not |
|---|---|---|---|
| 3a | the card out of J504 (push it in 1 mm and let go: it springs out) and into a card reader on any PC | the PC shows a disk | **the card is dead**: go on with another one |
| 3b | the card (or the new one) back into J504: label out, its gold contacts toward the board and going in first, pushed until it clicks and stays, its end about 2.6 mm out of the socket as in the picture; board A on J501 USB PROG; then `python3 bringup/bench.py v1b --only sd` | the card answers CMD0 and CMD8, its CID reads back with a right CRC: **done** | its row says how many CMD0 went out, what DAT0 did and what the pins read at rest: go on |
| 3c | board A still powered.  The Fluke 45 on volts, black on the body of an SMA jack or a J602 RAILS GND pin (**not J504's metal shell: it is connected to nothing**), red on **J504 tail 4** (VDD), then **tail 6** (VSS).  The picture numbers the nine tails as the card's pins: tail 9 is the one nearest the printed word "microSD", tail 1 the one at the R6505 end, so tail 4 is the sixth from "microSD" and tail 6 the fourth | 3.3 V, then 0.000 V | tail 4 not at 3.3 V: its joint.  (With the flash's bring-up design running, tails 1, 2, 3, 7, 8 read 3.3 V and tail 5 CLK 0 V) |
| 3d | **the probe design** (no instrument; the session runs it, you move the card twice).  `openFPGALoader -c ft2232 gateware/bringup/build/sdprobe.bit` (into the FPGA only: LED0 beats); the card **out**; `python3 gateware/bringup/host/sdprobe.py out --save bringup/data/sdprobe_out.json`; the card back **in**; `python3 gateware/bringup/host/sdprobe.py in --against bringup/data/sdprobe_out.json`.  Afterwards SW303 PROG brings the bring-up design back from the flash | "ok lines"; rise times of 300-600 ns on the five 47 k lines; "the card loads CLK, CMD, DAT0, DAT1, DAT2, DAT3"; the card ready in native SD mode with its CID; **"ok four data lines at 25 MHz ... the CRC-16 right on DAT0, DAT1, DAT2 and DAT3"** (the design's own SD host, since 2026-12-24: the card's size, block 0 and eight more blocks read on all four data lines, each line's CRC by itself; 50 MHz is a bonus and may say "neither sampling point reads clean" on a sound board); and 01 to CMD0 in SPI mode | its last line (SO ...) names the tail of J504, the FPGA ball or the resistor; a data line that fails is named by its CRC.  **This design has run in simulation only** (`gateware/bringup/README.md`): where it blames a joint, 3e is the proof.  Once a card answers, `python3 gateware/bringup/host/sdprobe.py card` runs the host alone: take the card out and push it back in first (the `in` run ends with an SPI check, and a card stays in SPI mode until it loses its power) |
| 3e | board A **unpowered** (both USB-C out), the Fluke on ohms, its probes touched together first for the leads' own reading: (1) tail 6 to an SMA jack's body; (2) tail 4 to the pad of R6503 that is not ringed (+3V3); (3) tail 3 (CMD) to R6503's ringed pad; (4) tail 7 (DAT0) to R6504's ringed pad; (5) tail 2 (DAT3) to R6502's ringed pad; (6) red on tail 4, black on tail 3, then on tail 7, then on tail 5 (CLK).  Press on the top of each tail, where it leaves the socket, not on its solder: a probe on the pad reads a good line whatever the joint | (1)-(5) the leads' reading, within 1 ohm; (6) kilohms or more (the 47 k pull-ups; CLK has none) | higher: that tail's joint.  Under 100 ohm in (6): a solder bridge (the DAT0 track passes between tails 4 and 5, and CMD's via sits 0.2 mm from tail 4's pad) |
| 3f | only if a card that a PC reads is still silent and 3c-3e found nothing: a 10x probe on a free channel of the scope (`bench_claims.py list`; the step reads nothing from the scope), its ground on an SMA jack's body, its tip HELD on tail 5 (CLK) while `python3 bringup/bench.py step sd_scope` runs (the bring-up design; a minute); again on tail 3 (CMD), tail 7 (DAT0) | CLK: bursts of 49 kHz, 0 to 3.3 V.  CMD: high, with low bits in each burst.  DAT0: low bits after each command if the card answers | no CLK or no CMD at the tail: that ball of the FPGA (T15, P12) or its track.  CLK and CMD both there and DAT0 never low with a good card: a spring inside J504 (the socket replaced, hot air) |

The test doesn't write the card.  The tutorial's Linux (below) would like the card next: it is free to be overwritten.
The socket's drawing is `datasheets/TF-01A_C91145.pdf` (`python3 tools/jlc_datasheet.py C91145` fetches it).

## 4. Gigabit all the way to the PC (Jason, 2026-11-17)

**Done 2026-11-17 11:04-11:07: it works at full rate both ways and both at once (BRINGUP_LOG).**  The path:
board A -> the Netgear ProSafe -> the MikroTik CRS510's **sfp28-2** (an ADVA 1000BASE-T SFP, which the switch only
links with `/interface ethernet set sfp28-2 auto-negotiation=no speed=1Gbps` on RouterOS) -> qsfp28-1-1 -> bell's
100G port.  The 96 Mbit/s cap before was the old path through the router.  What follows is the plan as written.

**What is known (2026-11-16 night):**
- **bell is not the problem.** Its 192.168.8.207 is the ConnectX-5 at 100 Gbit/s, and the route to the board goes out
  of it. iperf3 between bell and szilard (192.168.8.180) gives 21.2 Gbit/s, and bell's card drops nothing
  (`rx_discards_phy` and `rx_out_of_buffer` 0).
- **The board is not the problem.**
  - Board A's PHY links at 1000 full, and the port it is plugged into advertises 1000BASE-T.
  - With `udp_awg.bit` at D = 0 the packet numbers advanced at the full 97,656 a second, and the board's own overrun
    count stayed 0 at every D (23:12).
  - The PC side takes every packet at 25 MS/s a channel: the tutorial's `iiod_bridge.py` with `fake_udp_awg.c`, 250 M
    pairs, none missing; GNU Radio both channels at 25.05 MS/s.
- **So the cap is on board A's branch.** About 10,900 packets a second (96 Mbit/s) arrive at bell whatever the board
  sends. One link or port between the box board A's cable plugs into and the fast switches runs at 100 Mbit/s, or a
  router's ports are in the path. The DHCP router at 192.168.8.1 is a GL.iNet (by its MAC's maker).

| from | to | cable |
|---|---|---|
| J401 **RJ45** | a gigabit port that reaches the fast switches without a 100 Mbit/s link | Ethernet (cat 5e or better) |

Then, in the tutorial repo's `src/verilog`:

```
make load-udp_awg
python3 iiod_bridge.py &
iio_attr -u ip:127.0.0.1 -d ecp5-adc sampling_frequency 25000000
python3 gr_iio_rate.py --rate 25e6 --seconds 10
```

And the other way, both DACs as a stream (non-cyclic) through GNU Radio's stock IIO sink, sent to the board alone
now that it answers ARP:

```
python3 gr_iio_tx_rate.py --rate 6250000 --seconds 10 --buffer 262144
```

Pass for the stream: the bridge's line "the board's ring ran dry 0 times while it played", at every rate up to
25 MS/s (`--rate 25000000`): the sender in C keeps one core spinning from 6.25 MS/s up, and on bell against the fake
board it never ran dry (the tutorial's E.09).

**Pass for the ADCs:** GNU Radio reports 25 MS/s a channel. The bridge's last line, when the stream stops, says **0 missing from
the numbering**, 0 dropped by a full ring, and 0 overruns. (If some go missing, `sudo sysctl -w
net.core.rmem_max=67108864` is the paste-block for you. It is 50 MB now, which held 10 s at full rate on bell.)

## 5. A monitor on mini-HDMI (stage 7's hdmi, 5 minutes)

| from | to | cable |
|---|---|---|
| J503 **mini-HDMI** | a monitor's HDMI input | mini-HDMI to HDMI |

First, unpowered, the Fluke's continuity check of the cable as BRINGUP.md's `hdmi` step says (pin 18 to F501, pin 17 to
GND).  Then `bench.py step hdmi`: the test pattern on the monitor.

## 6. Board B (visit 4)

Visits 0 and 1 on board B with `--board B` (BRINGUP.md), then configuration 0 on board B and the tutorial's
`dev/tools/boardtest/all.py`: every lesson on a second board in about a minute.

## 7. Tonight's instruments in these configurations (no extra cabling)

Late on 2026-11-16 the tutorial repo gained four instruments made of the board (its `dev/IDEAS.md` lists twenty): a
multichannel analyzer (`mca.sv`), the Allan deviation of the board's oscillators (`adev.py`), the two channels'
cross-spectrum (`xspec.py`), and **the board as an IIO device** (`iiod_bridge.py`: libiio's `iio_info`, `iio_readdev`,
and GNU Radio's IIO blocks, as for a PlutoSDR).  While a configuration above is cabled, the session can also run:

| configuration | what it adds | the PC runs (tutorial repo, `src/verilog`) |
|---|---|---|
| 1, step 1d (the SDG's CH2 at 10 MHz on CLK IN) | a **third oscillator** for the Allan deviation: TCXO, the Si5351's crystal and the SDG's reference, three pairs counted at once, which tells which one steps (tonight's record steps by about 0.1 ppm) | `adev.py` on `fastclk.bit` (counts CLK IN beside CLK0), 15 minutes |
| 1 (the SDG's CH1 on ADC A) | the generator seen through IIO in **GNU Radio Companion** (a live scope and spectrum, both channels) | `make load-udp_awg`, `python3 iiod_bridge.py &`, `gnuradio-companion ecp5_iio_scope.grc` |
| 1, with a BNC tee (the SDG's **noise** waveform into ADC A and ADC B at once) | the **cross-spectrum** of a common signal: the shared noise stands out of each ADC's own as the averages grow (idea 1; then the board's own resistors, idea 14, at visit 3) | `xspec.py` on `fast.bit` |
| 4 (gigabit to the PC) | the IIO stream at the board's full rate (both ADCs at 25 MS/s into GNU Radio), not the 1.5625 MS/s a 100 Mbit hop allows | the same as above, with `sampling_frequency=25000000` |
| 3 (a microSD that answers) | Linux could keep its root file system on the card instead of in RAM | (the tutorial's `src/linux`, once it boots over the network) |
| 0 (as left) | tonight's later instruments, already run on board A, to repeat at will: a **phasemeter** (1.17, `phasemeter.py`: 1.6 urad/rtHz between the channels), a **carry-chain TDC** (1.18, `tdc.py` on `tdc.bit`: 21 ps codes, CLK OUT -> CLK IN), a **TRNG** (1.19, `trng.py`: 1.5 Mbit/s from the ADCs' noise), an **SDR receiver** (1.16, `ddc_test.py` on `ddc_awg.bit`), the DACs as a **stream** (E.09) | as each page says; the IIO ones need `make load-udp_awg` (or `ddc_awg`) and the bridge |
