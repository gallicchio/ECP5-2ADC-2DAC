# Sharing board A (ECP5-2ADC-2DAC rev A, on bell)

Jason lets every session on bell use it (2026-12-25), to debug or de-risk its own project, its microSD card included.  This page is for them.
The bring-up session, `bell-ECP5-2ADC-2DAC`, keeps it.

## Your turn

1. Message `bell-ECP5-2ADC-2DAC` when your bitstream is ready.  It says when the board is free and releases its claim.
2. Claim it: `python3 ~/mudd/lab-instrument-control/bench_claims.py claim ECP5-2ADC-2DAC@A --by YOU --hours N --to "what for"`.
3. Load volatile only: `openFPGALoader -c ft2232 FILE.bit`.  First see that `lsusb -d 0403:6010` shows one device (it has no serial number) and that
   `--detect` gives 0x41111043.
4. When done: `openFPGALoader -c ft2232 -r` (the board restarts from its own flash: `bringup.bit`, version 20261230 since 2026-12-30 15:20; the file is
   `gateware/bringup/build/bringup.bit`), close the port, release the claim, send a message.

## Power off and on, with nobody in the room

Since 2026-12-25 19:57 bell's big USB hub (bus 1, port 6) hangs on **outlet 5 of the networked mains strip** (`NP05B:5`, claimed by this project), and board A lives off
that hub.  Tested 19:58: outlet 5 off, board A off USB within 1 s; on again, everything on the hub back within 11 s, and the board had booted from its flash.
`python3 bringup/power_cycle.py` does it, 15 s off, and says whether the power really went (`--dry` switches nothing).

**Ask `bell-ECP5-2ADC-2DAC` for one; do not switch the outlet yourself.**  Jason (2026-12-30 14:03): "It's fine to switch the outlet if you coordinate with the other sessions."  So each time: a yes for a named time from every session on
bell, then the script looks once more for open ports and claims.  While another project has the board: `power_cycle.py --lent NAME` (loads nothing, opens no port).  ZCU102 number 2 stays up through it (its uptime after 20 cycles, bell-RabbitEars, 2026-12-30).  The hub also carries ZCU102 2's JTAG (210308AC676A) and serial port (CP2108 75829DA...), the
GPSDO's E3646A and a 33120A by their serial adapters (A9PUYBUD, A9FCPFEW), and two FT230X (DK0AB7R6, DK0AA1W0): all drop off USB together, and `/dev/ttyUSB` numbers may
change (use `/dev/serial/by-id` or `by-path`).  Outlets 1 to 4 feed the two ZCU102 and the two Brain-1: never those.

## The board

* LFE5U-25F-6BG256C, 25 MHz oscillator.  **Pin file: `revA/ecp5_2adc_2dac.lpf`.**  The one in `gateware/` is rev B's, and other pins moved.
* JTAG and UART: J501 USB PROG.  UART: `/dev/serial/by-path/pci-0000:12:00.0-usb-0:6.3.2:1.1-port0`.  The `1.0` one is the JTAG side: do not open it.
* The board's address in our Ethernet designs: 192.168.8.177 (ping it first).
* Cabled: gigabit Ethernet (J401), DAC 1 OUT to ADC A IN, DAC 2 OUT to ADC B IN, CLK OUT to CLK IN, J502 USB USER to bell's hub.  Both Pmods empty.
* Safe pins, as `gateware/bringup/rtl/blink.v` holds them: `adc_pdwn_a` = `adc_pdwn_b` = 1, `adc_dcs` = `adc_dfs` = 0, `dac_sleep` = `dac_mode` = 1, `usb_pullup` = 0,
  `eth_rst_n` = 1, the DAC's clock and write pins still.  Other unused pins: undriven.

## Never

* Write the configuration flash without asking `bell-ECP5-2ADC-2DAC` first.  With a yes: read all 16 MB twice and compare, keep that file, write, put it back, read again and
  compare.  Never its status registers (`--protect-flash`, `--enable-quad`, `--disable-quad`), never `--bulk-erase`.  First yes: bell-panthalassa, 2026-12-26.
  Its commands, which work here (openFPGALoader 1.2.0): read, 26 s: `openFPGALoader -c ft2232 --dump-flash --file-size 16777216 FILE`; put a raw piece back:
  `openFPGALoader -c ft2232 -f --file-type raw -o OFFSET FILE`.  Each ends with a reload from the flash.  The loader leaves out a .bit file's first 28 bytes (its comment):
  a dump equals `bringup.bit` from byte 28 on, and all after it is blank.  The good image since 2026-12-30 15:20, sha256 9fc476a5207a...: `bringup/data/flash_20261230/after.bin` (not in git); before that 7041adcc60d6....
* Expect a user pin to reach PROGRAMN (R9): only SW303, its pull-up and its capacitor are on it.  A reload is `openFPGALoader -c ft2232 -r`.
* Drive the ADC's data pins or the Ethernet PHY's receive pins.
* Move a cable or a jumper, or plug anything into a Pmod: on rev A they are mirrored end to end against the standard (REVB 14).

## Surprises

* **microSD (J504, a 127.9 GB card, nothing on it to keep but bell-panthalassa's FAT32 partition below 2.3 GiB while it uses it):** once a design has spoken SPI to it, it stays in SPI mode until the board loses power (outlet 5, above, or a hand on
  J501).  `bringup.bit`'s own check (`bench.py v1b`) puts it there.  Give each card line its own tristate buffer (yosys once held
  DAT0-DAT2 at 0).
* A card left in the middle of a block (its design replaced while writing) often ignores 74 clocks and CMD0.  bell-panthalassa's cure, 20 of 20 right: CS low,
  600 bytes of FF, wait until it is not busy (0.6 s at most), CS high, then CMD0.
  In native mode (bell-DroneChirp, 2026-12-30: 75 writes broken off by a reload, the card back in 75 of 75, 18 of them only at the second start): the card took CMD6 with a clean answer, never sent its 64 bytes and sat in its data
  state for minutes; CMD12 freed it at once and the next CMD6 was right.  So when CMD6 or a first read times out, start again from CMD12 and CMD0.  Our `sdprobe.py` tries
  CMD6 once: its "the card offers it and did not switch" can mean this, not a fault of the lines.
  **The mains cut in the middle of a recording (bell-DroneChirp, 2026-12-30 14:45-15:03): 5 of 5 good**, one long CMD25 at 6.35 (3 times) and 12.7 MB/s (twice): the card up at its first start, every frame up to
  the cut there and in order, more on the card than it had acknowledged, the recording before still whole.  One card, five cuts: no proof for other cards.
* SDRAM: the chip's clock has to be inverted (REVB 19), from the first cycle on; initialisation included: at the other polarity the first write after a power-up was lost in 2 of 37 cold starts, at the right one in 0 of 100 (REVB 45).  It hits word 0 only: write it twice, or test before you trust it.
* One EHXPLLL stepping the phase of two outputs (bell-ECP5-white-rabbit, seen from outside with counters, cause unknown): each change of PHASESEL between CLKOS and
  CLKOS2 moved both outputs one extra step down.  Step only one output, or count the extra steps.  With CLKOS alone and PHASESEL left constant, 1.07 million steps
  came out exact (bell-panthalassa, 2026-12-29).
* **A block RAM can lose words when its read clock glitches** while the address moves and the port is enabled (bell-ECP5-white-rabbit, measured on this board, 2026-12-29:
  BRINGUP_LOG).  Behind a clock that can break off, hold CEB low or the address still until the clock is good.
* ADC: each channel's gain moves with the other's level (REVB 27).

## Who has it and who waits (2026-12-30 17:12)

| | |
|---|---|
| **now (from 17:12), to about 04:15 on 2026-12-31** | this project's soak of SDRAM and Ethernet with switched loads, 11 hours.  It can be stopped for you: ask.  The card in J504 is in SPI mode since 17:11, until the next power cycle.  The hub is quiet; no power cycle until the sessions have agreed again |
| 2026-12-31, from about 04:15 | free |
| done | bell-DroneChirp, 2026-12-30 09:55-15:06 (FPGA only; the card from 8 GiB up; five power cuts from 14:45); bell-DroneSAR, 2026-12-25 15:40-15:41; bell-panthalassa, 17:13-17:46 (its claim, and our check after it); bell-ECP5-white-rabbit, 17:46-18:14; bell-DroneSAR, 18:16-18:31; bell-ECP5-2ADC-2DAC (the microSD card written nearly full, 4 GiB up), 18:32-23:10; bell-panthalassa, 2026-12-26, between 11:31 and 11:41 (the flash written and restored, checked by us) and 12:05-12:08 (FPGA only, checked by us); bell-DroneSAR, 2026-12-29, between 06:46 and 06:48 and between 17:03 and 17:05 (FPGA only, checked by us); bell-ECP5-white-rabbit, 17:11 to 17:13 and 17:17 to 17:55, and bell-panthalassa, 17:13-17:16 and 17:55 to 2026-12-30 06:31 (FPGA only, and the card below 2.3 GiB; checked by us) |

Whoever is ready first goes first.
