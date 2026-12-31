# Bring-up gateware for ECP5-2ADC-2DAC rev A

Two bitstreams and a Python driver, so the first board can be exercised block by block from the PC over the
FT2232H's serial channel, with no SoC, no LiteX and no Ethernet stack needed.  Written 2026-11-05, the day before the
boards were unwrapped, and debugged against the RTL in iverilog (`make sim`, `make test`); extended 2026-11-15 so that
every connector has a test (the RGMII data path, the microSD socket, USB USER's lines, HDMI) and so that the bench
procedures themselves run against the simulated board (`make cosim`, `bringup/bench.py --sim`).  Nothing here has yet
run on a board.  The procedure that uses it is [`../../BRINGUP.md`](../../BRINGUP.md).

| file | what |
|---|---|
| `rtl/blink.v` | **The first bitstream** (`build/blink.bit`, 100 kB): no PLL, no bus.  LED0-7 chase (one step per 0.67 s), BTN1 lights all eight, BTN0 reverses, the RGB LED cycles, CLK OUT carries the 25 MHz TCXO, the serial channel prints `ECP5-2ADC-2DAC blink <n>` once a second at **115200** baud.  ADC powered down, DAC asleep, PHY out of reset. |
| `rtl/top.v` | **The bring-up design** (`build/bringup.bit`, 200 kB): a register bus over the UART at **1 Mbaud**, clocked by the TCXO alone; a PLL to 50 MHz for the converters and the SDRAM.  The register map is at the top of the file and in `host/ecp5bu.py`. |
| `rtl/uart.v`, `rtl/regbus.v` | 8N1 UART; the protocol: command byte (bit 7 write, 6:0 register), 4 data bytes LSB first; a read answers 4 bytes; a read of 0x7F streams the capture memory.  A half-sent write times out after 40 ms; five 0x00 bytes resynchronise.  A 64-byte FIFO takes bytes that arrive while a reply is going out. |
| `rtl/clkcount.v` | A frequency counter per clock input (CLK IN, the three Si5351 outputs, the PHY's RXC, the PLL, the TCXO itself): edges per 1 s gate, read in Hz; a dead clock reads 0 and its sequence number stops. |
| `rtl/adc_capture.v` | The AD9238: the sample clock (clk_s itself = 50 MS/s, or a toggle every `div` cycles: 25 MS/s at 1), the data latched `phase` cycles after our rising edge (2 nominal; scan it), 8192 samples of both channels into memory, decimation, running min/max/mean/out-of-range per window. |
| `rtl/dac_gen.v` | One AD9767 port: its clock (WRT and CLK tied, as the datasheet allows), data updated at the clock's falling edge, an NCO (sine from `sine_lut.hex`, sawtooth, square, triangle) or a DC code, amplitude shift and offset. |
| `rtl/sdram_test.v` | The W9825G6KH: JEDEC init, CL 2, one word per access with auto-precharge, a refresh every 6 us; writes `pattern(addr)` to N words then reads them back, counting mismatches; the read latency is a register (3 in simulation: scan 1..7 on the board). |
| `rtl/pll_sys.v` | The one PLL: 25 MHz to 125 MHz (RGMII transmit, the HDMI serialiser), 50 MHz (converters, SDRAM) and 25 MHz (HDMI pixels), phase-aligned, from a 500 MHz VCO.  Written by hand: `ecppll` fits only its first output exactly (it gave 52.08 or 150 MHz for the others). |
| `rtl/eth_test.v` | **The RGMII data path** at gigabit: a frame the PC writes into a 2048-byte buffer (destination address through FCS) is sent N times with preamble and SFD; the receiver counts frames, checks each one's CRC-32 in hardware and keeps the first for the PC to read back.  With the PHY in its own loopback (BMCR bit 14) it needs no cable.  `sim/tb_eth.v`, `sim/rgmii_phy_model.v`. |
| `rtl/hdmi_test.v` | **An HDMI test picture**, 640 x 480 at 59.5 Hz from the 25 MHz pixel clock: a one-pixel white border, eight colour bars, a grey ramp, a moving block (or all white, all black, a checkerboard).  `sim/tb_hdmi.v` decodes the TMDS bits back into the picture. |
| `rtl/periph.v` | `spi_byte`: one SPI byte to the microSD socket (the card in SPI mode: CLK, CMD = data in, DAT0 = data out, DAT3 = chip select).  `usb_mon`: USB USER's D+ and D- as plain pins: edges counted, the time spent in a bus reset. |
| `bringup_extra.lpf` | Pin pulls of this design only, appended to the generated LPF by `build.sh`: no pull on USB USER's lines (the generated file pulls them up: rev B list row 7), pull-ups on the card's data lines and the DDC lines, pull-downs on hot-plug detect and the Pmods. |
| `sim/tb_cosim.v`, `host/cosim.py` | **The co-simulation**: the board and a bench around it (the three self-test SMA cables or a generator, the SDRAM, the Si5351, the PHY, a microSD card, a USB host, a monitor's EDID, a Pmod loop), driven live by `host/ecp5bu.py` through two named pipes.  `SimBoard` is `Board` on it; `world()` moves the simulated cables and jumpers.  The simulated UART runs at 6.25 Mbaud, the counters' gate is 1 ms, and waits are shortened a thousand times. |
| `sim/` | `tb_top.v`: 60 self-checking checks of everything above through the UART, with models of the ADC (sine and ramp), the DAC (a monitor that checks setup), the SDRAM, an I2C slave (the Si5351) and an MDIO slave (the PHY ID).  `tb_file.v` is the same board driven by a command file.  `tb_sdram.v`, `tb_blink.v`, `tb_uart.v`: unit tests. |
| `host/ecp5bu.py` | The driver: `Board('/dev/ttyUSB1')`, `ident()`, `leds()`, `clocks()`, `capture()`, `adc_stats()`, `dac()`, `si5351_set()`, `phy_id()`, `sdram_test()`, `sdram_scan()`, and a command line.  I2C and MDIO are bit-banged through the GPIO register (about 50 us a bit over the UART: a Si5351 image takes a second). |
| `host/si5351.py` | The Si5351 arithmetic (from the GPSDO board's driver, which ran on real parts). |
| `host/test_sim.py` | `make test`: the Python driver's own bytes through `tb_file.v`, replies checked (17 checks, PASS). |
| `build.sh`, `Makefile` | `./build.sh blink|bringup|sdprobe` builds for rev A, the boards on the bench (pins from `../../revA/`); **`BOARD=B ./build.sh ...` builds for rev B** (its pins and its larger FPGA; over the same file names in `build/`) (tries placer seeds until every clock meets its constraint); `make sim`, `make test`, `make sim-blink`, `make sim-eth`, `make sim-hdmi`, `make cosim`.  Tools: the oss-cad-suite (`OSS_CAD_SUITE`). |

## Loading

```sh
openFPGALoader --detect -c ft2232                # the ECP5's IDCODE (0x41111043 for rev A's LFE5U-25F, 0x41112043 for rev B's LFE5U-45F)
openFPGALoader -c ft2232 build/blink.bit         # into the FPGA (SRAM): until the next power cycle
openFPGALoader -c ft2232 build/bringup.bit
openFPGALoader -c ft2232 -f build/bringup.bit    # into the flash: the board boots it by itself (CFG = master SPI)
python3 host/ecp5bu.py ident                     # the serial channel is the second ttyUSB the FT2232H makes
```

The FT2232H enumerates as 0403:6010 with two interfaces: A is the JTAG (openFPGALoader takes it from the
`ftdi_sio` driver while it runs), B the serial channel (`/dev/ttyUSB1` when nothing else is plugged in; check with
`ls /dev/serial/by-id/`).  openFPGALoader needs USB permission on 0403:6010: a udev rule giving it to
the user's group (on bell the `openocd` package's `60-openocd.rules` does; the oss-cad-suite ships none), or run it as root.

**Input-only bits of an inout port** (`sd_d[2:0]`) are `BB` cells with T = 1 in `rtl/top.v`: left alone or assigned plain z, yosys ties them to 0
and the FPGA drives them (the silent microSD of November 2026).  `build.sh` stops on it.

## The microSD probe (`sdprobe`)

A second small design, made for a card that did not answer (`bringup/CONFIGS.md` section 3; it does now): `rtl/sdprobe.v`,
`rtl/sd_host.v`, `sdprobe_extra.lpf`, `host/sdprobe.py`, `sim/tb_sdprobe.v`; `./build.sh sdprobe` makes
`build/sdprobe.bit` (one 100 MHz clock; 108 MHz reached with the host in, 2026-12-24).  It replaces the scratch
design of 2026-11-16 that was never kept.  It has the bring-up
design's register bus and its own ID, and uses nothing but the socket's six lines, the serial channel and four LEDs
(LED0 beats while it is loaded).  **Load it into the FPGA only**: the flash keeps the bring-up design, which comes
back at the next power cycle or press of SW303 PROG.

```sh
openFPGALoader -c ft2232 build/sdprobe.bit
python3 host/sdprobe.py out --save ../../bringup/data/sdprobe_out.json      # the card OUT of J504
python3 host/sdprobe.py in --against ../../bringup/data/sdprobe_out.json    # the card IN
python3 host/sdprobe.py card                                                # a card that answers, taken out and pushed back in: only the host (its data lines at 25 and 50 MHz)
python3 host/sdprobe.py --sim                                               # no board: the RTL with a socket and a card, 17 worlds (2 minutes)
python3 host/sdprobe.py --sim --stream                                      # the recorder's writing against the simulated card, 11 ways (a minute)
python3 host/sdprobe.py --sim --ext DIR                                     # the host against a card model by other people, in DIR (below; 15 seconds)
python3 host/sdprobe.py --sim --gates                                       # the same against the netlist yosys makes of the RTL (slower)

`rtl/sd_stream.v` (2026-12-25) writes as a recorder would: many blocks to one CMD25, the data arriving at a steady rate, every pause of the card timed
(a histogram, the longest, a log of 1024).  `../../bringup/sdwrite.py` runs it on the card in J504 and **overwrites part of that card**: it asks for the card's
serial number and refuses any other.


| check | what it does | what it can find |
|---|---|---|
| lines | all six released and read, then each driven low in turn and all six read | a line stuck low, a line the FPGA cannot pull low (bridged to +3V3), two lines bridged |
| rise | each line held low, released, the time until it reads high counted in 10 ns steps: through the board's 47 k that is about 28 ns per pF (CLK has no resistor on the board and uses the pull-up inside the FPGA) | a line that never rises has no pull-up on it: its FPGA ball does not reach the board.  A card adds 5-10 pF to every line that reaches it, so `in` against `out` says, line by line, whether the tail's solder and the spring carry it to the card |
| native | the card's wake-up in native SD mode at 100 kHz: CMD0, CMD8, CMD55 + ACMD41 until ready, CMD2 (the CID) | needs CLK, CMD, VDD and VSS only: the answers come back on CMD (which the bring-up design always drives, so it cannot do this) |
| host | (2026-12-24, between native and spi) a real host in the FPGA, `rtl/sd_host.v`: the card brought to its transfer state at 400 kHz (CMD0, CMD8, ACMD41, CMD2, CMD3, CMD9, CMD7), its SCR and block 0 read on DAT0 alone, then four data lines (ACMD6): block 0 at each sampling point at 25 MHz, eight more blocks, then 50 MHz if the card has high speed (CMD6) | every one of the six lines carrying data at speed: a CRC-16 is checked on each data line by itself, so a line that does not carry the card's data is named; which sampling points read clean (the width of the eye in 10 ns steps); the card's identity and size |
| spi | CMD0 and CMD8 in SPI mode at 100 kHz | needs DAT3 (chip select) and DAT0 (the answer) as well |

`verdict()` turns the five into sentences that name J504's tail, the FPGA ball and the resistor.  Nothing is written to
the card unless `--write-back` is given: then the host writes the card's last block with the bytes it has just read
from it (the card's own verdict on the write, 010, says its CRC-16 came right on all four lines).  A card that has once answered in SPI mode stays in SPI mode until its power is cycled, so `in` tries native
mode first; a card the bring-up design has already woken will answer `spi` and not `native`.

**Simulated only so far (2026-12-24): board A was not on the bench.**  `--sim` runs the same Python against the RTL
with a socket, its pull-ups and capacitances, and a card that speaks both modes: an empty socket, a good card, a card
without its supply, CLK, CMD, DAT0, DAT2 or DAT3 open at the socket, CMD's ball open, CMD bridged to +3V3, DAT0
bridged to CLK, a pull-up missing, a fast card, a card left in SPI mode, an old 2 GB card (byte addresses, no
CMD8, no high speed), and `card` alone on a dead and on a good card; each world's verdict is checked (17 worlds,
0 failed).  The simulated card is an SDHC card with data: blocks
on one line or four with a CRC-16 per line, a block that starts under its own response, the bus-width and
high-speed switches, a write with its verdict and busy; its lines hold garbage from 1 ns after the clock's edge
until they settle (12 ns), so a sampling point inside that window reads wrong, as on a real card.  With `--gates`
the design is the netlist of yosys's `synth_ecp5` (`sim/ecp5_gate_models.v` has the block RAM yosys ships only as
a black box): the empty socket, the good card and `card --write-back` pass on it as on the RTL (2026-12-24, 41
minutes for the three on a busy bench PC; `--only "good card"` picks them).

**The simulated card and the host have one author, so a misreading of the SD specification could be in both.**
What stands against that: the frames and CRCs were checked against the specification's own examples (CMD0
`40 00 00 00 00 95`, CMD8 `48 00 00 01 aa 87`, CMD17 of block 0 ending `55`; the CRC-16 of 512 bytes of ff is
7fa1), and **the host works a card model by other people** (`bench/verilog/sdModel.v` of
github.com/mczerski/SD-card-controller, the opencores SD card controller, unmodified; `--sim --ext DIR`, 2026-12-24:
24 checks, 0 failed).  They are: the card brought up on CLK and CMD (its CID's 136 bits as the model holds them), blocks
read on four lines at 25 and 50 MHz at every sampling point with the bytes of the model's disk, blocks written that the
model finds right (010) and that read back, and a wrong CRC-7 or CRC-16 noticed each way.  Four faults planted in
`rtl/sd_host.v` (either CRC's polynomial, two lines' CRCs swapped in a write, a byte's nibbles swapped in a read) each
fail it.  **Not covered by it**, so still resting on our own card alone: data on one line, CMD8, CMD6 (high speed),
CMD13, ACMD51, and any output delay (the model has none).

The model is not in this repository (LGPL): DIR needs its `sdModel.v` and, from `rtl/verilog/`, `sd_crc_7.v` and
`sd_crc_16.v`.  Things about it worth knowing: a clock edge at time 0 leaves its state machine stuck, so
`sim/tb_sdprobe.v` holds its clock low for the first microsecond; no CMD8 (an SD 1.0 card), byte addresses, data on four lines
only, no CMD6, CMD13 or ACMD51, its OCR's ready bit upside down (set for 63 clocks after CMD0, clear after), and
three switches that make it send a wrong CRC (`add_wrong_data_crc`, `add_wrong_cmd_crc`, `add_wrong_cmd_indx`).  What only the board can say: the real rise times (the
47 k lines should come out at 10-20 pF, 300-600 ns), how much a real card adds, and whether a pin with no pull-up at
all reads low or drifts high by its own leakage (the timer then shows a rise far slower than 47 k would give).  For
the host: which sampling points read clean with the pins' own delays in the loop (in simulation 0 to 20 ns after
CLK rises at 25 MHz; at 50 MHz there are only two points 10 ns apart, so high speed may read "no point clean" on a
board that is sound: 25 MHz is the test, 50 MHz a bonus); a real card's timing (how long it takes to be ready, how
long before a block starts); an old SDSC card (byte addresses, no CMD8: written for, not simulated).

### `rtl/sd_host.v` by itself

The host uses nothing of the probe and can be lifted into another design (a recorder to the card, a boot loader).
One command at a time: 48 bits out with their CRC-7, no response or 48 or 136 bits back with its CRC-7 checked, and
with it one block of 1 to 512 bytes read or written on one data line or four, a CRC-16 per line.  Its clock is the
design's clock divided (`div`); the lines are read `phase` cycles after CLK rises, and what the host itself drives
is masked out of what it reads cycle by cycle, so the sampling point may lie a whole clock late.  The top of the
file says how the pins must be registered around it; `sdprobe.v`'s registers 10-1B are an example of its use and
`host/sdprobe.py`'s `Probe.card_up()` of the order of commands a card wants.

## What the simulation says about timing

* The DAC data change at the falling edge of WRT/CLK; the monitor saw 20 ns of setup and hold at 25 MS/s and 10 ns
  at 50 MS/s, which is what the AD9767 wants (2 / 1.5 ns).
* The ADC capture is right at `phase` 1 or 2 with the model's tPD of 3.5 ns; the real tPD is 2-6 ns plus the
  clock's trip out and the data's trip back (about 2 ns each way): phase 2 nominal at 25 MS/s.
* The SDRAM reads back with a read latency of **3** cycles in simulation (CL 2 plus the input register);
  on the board the latency scan (`host/ecp5bu.py sdram scan`) settles it, and `pol` inverts the SDRAM clock if
  the write side turns out marginal.
* DAC 2's clock pins (M9, P8) are in bank 8, whose I/O cells have no DDR register (ecppack refused the ODDRX1F
  there), so that clock goes out through the fabric with one register of delay to match the others.
* nextpnr (the build of 2026-11-15, seed 1): every clock meets timing: the RGMII transmit clock 198 MHz and the
  PHY's receive clock 234 MHz against 125, clk_s 69 MHz against 50, the TCXO domain 104 MHz against 25, the pixel
  clock 119 MHz against 25.  nextpnr does not check the one synchronous crossing, the HDMI words from the pixel clock
  into the 125 MHz serialiser, which needs under 8 ns: its "Max delay posedge hdmi.clk_pix -> posedge eth.clk125" line
  reads 2.03 ns.  `build.sh` tries seeds until every clock passes.
* The RGMII engine alone reaches 224-261 MHz in both domains over four seeds (`build/eth_check/`).  Its first form met 125 MHz alone and
  98-117 MHz inside this design (an arithmetic compare into a clock enable, and an inferred block RAM whose output
  register yosys does not use: the transmit buffer is now a hand-instantiated DP16KD with `REGMODE_B = "OUTREG"`).

## What only the board can settle

| what | where it shows | the knob |
|---|---|---|
| the SDRAM's read latency (3 in simulation) and clock polarity | `sdram scan` | registers (`rdlat`, `pol`) |
| the ADC's capture phase (2 in simulation) | `bench.py v1b`, `phase` | a register (`adc_config(phase=, negedge=)`) |
| the RGMII receive sampling: each input goes through a DELAYG (`SCLK_CENTERED`, about 1 ns) before its IDDRX1F, because the PHY's RXDLY leaves 1.2-2.0 ns of hold and a plain input register on this FPGA needs 3.3 ns (data sheet table 3.22) | `eth_loop`: bad frames | `eth_test`'s parameter `RX_DELAY` ("NONE", or "USER_DEFINED" with `RX_DELAY_TAPS` 0-127 of 25 ps): one build per setting |
| which IDDRX1F output is the first nibble of a byte (written from memory of LiteEth's ECP5 PHY, not checked against silicon) | `eth_loop`: every frame bad; the raw capture shows the nibbles shifted | one register in `eth_test.v` |
| the transmit buffer's registered output (checked against a simulation model and the bitstream's configuration only) | frames arrive shifted by one byte | `TX_RAM_OUTREG = 0` |
| the RGMII transmit pins' slew (FAST here; the generated LPF leaves the default, SLOW) | `eth_loop`: bad frames | six lines of `bringup_extra.lpf` |
| the HDMI pins' drive (4 mA, as the LiteX platform file says) and the order of the DDR bits (D0 first, as the demo design and the simulation model have it) | no picture, or a monitor that will not lock | `bringup_extra.lpf`; `hdmi_test.v` |
| whether a DDR output register on the SDRAM clock, the converter clocks and DAC 2's fabric-routed clock behave as simulated | stages 5-7 | `dac_config(pol=)`, `sdram_test(pol=)` |
