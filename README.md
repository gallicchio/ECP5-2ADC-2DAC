# ECP5-2ADC-2DAC

**Completely Open: Schematic, PCB, FPGA, Verilog, RISC-V processor, Linux, Ethernet, 2 ADCs, 2 DACs**

<a href="photos/20261118_113014.jpg"><img src="docs/images/photos/bench_2026-11-18.jpg" alt="Board A running on the bench, cabled by SMA to the AMOD-P board of passive building blocks; its eight red rail LEDs, a white user LED, the RGB LED (blue) and the Ethernet link LED (green) are lit"></a>

**Board A at work, 2026-11-18**, measuring the passive circuits on the AMOD-P board (left).
- **Cabling:** DAC 1 OUT drives a circuit and ADC A IN reads it back, over the SMA cables. The clock loops from CLK OUT back to CLK IN.
- **LEDs:** all eight red rail LEDs are lit, and so are a white user LED, the RGB LED (blue) and the Ethernet link LED (green).
- **Results:** every measurement so far is in [`bringup/BRINGUP_LOG.md`](bringup/BRINGUP_LOG.md).

> [!WARNING]
> ## The files here are rev B. It is drawn and checked, but nobody has built one yet.
> The photographs and measurements on this page are of **rev A**, which mostly works, but only after soldering:
> its programming port is dead until two things are changed. Rev B fixes that and the other faults listed below.
> Rev A's files are in [`revA/`](revA/README.md): do not order from them.

<a href="photos/20261116_084449.jpg"><img src="docs/images/photos/front.jpg" alt="The front of the rev A board: six SMA jacks on the left, the ECP5 and the converters in the middle, Ethernet, USB-C, HDMI and Pmods on the right"></a>

<p><a href="photos/20261116_084512.jpg"><img src="docs/images/photos/detail_analog.jpg" alt="Close-up of the analog edge: SMA jacks and the ADC and DAC front ends" width="32%"></a> <a href="photos/20261116_084517.jpg"><img src="docs/images/photos/detail_fpga.jpg" alt="Close-up of the centre: the ECP5, the SDRAM and the two converters" width="32%"></a> <a href="photos/20261116_084523.jpg"><img src="docs/images/photos/detail_digital.jpg" alt="Close-up of the digital end: Ethernet, USB-C, mini-HDMI and the Pmods" width="32%"></a></p>

Rev A as delivered. The back is [here](photos/20261116_084538.jpg). Rev B as drawn in KiCad:

<p><a href="docs/images/render-iso.png"><img src="docs/images/render-iso.png" alt="3D render of the board" width="32%"></a> <a href="docs/images/render-top.png"><img src="docs/images/render-top.png" alt="Render of the front" width="32%"></a> <a href="docs/images/render-bottom.png"><img src="docs/images/render-bottom.png" alt="Render of the back" width="32%"></a></p>

Click any image to open it at full size.

## What it is for

A better version of the [Icepi Zero DAC/ADC tutorials](https://github.com/gallicchio/icepi-zero-dac-adc), on a
board made for them:

- **Two synchronized channels** in and two out, for things like I/Q. One dual ADC, one dual DAC.
- **Gigabit Ethernet**, so samples stream to a laptop at hundreds of megabits a second.
- **Nothing closed** between the laptop and the converters' pins. No vendor tool, no licence, no account.

![Block diagram: two ADC inputs and two DAC outputs on SMA jacks, the ECP5 in the middle, Ethernet, USB, memory and the other ports](docs/images/readme_blocks.svg)

| | |
|---|---|
| FPGA | Lattice ECP5, LFE5U-45F: 44k LUTs, 72 multipliers, 1.9 Mbit of block RAM (rev A: LFE5U-25F, 24k, 28 and 1 Mbit) |
| Inputs | 2 x 12 bits, 65 MS/s (AD9238), DC-coupled, ±1 V, gain 1, 10 or 100, 50 Ω or high impedance |
| Outputs | 2 x 14 bits, 125 MS/s (AD9767), DC-coupled, ±1 V into 50 Ω |
| Clocks | 25 MHz TCXO, Si5351, clock in and clock out on SMA |
| Memory | 32 MB SDRAM, 16 MB flash, microSD |
| Ports | gigabit Ethernet, USB-C (JTAG and serial), a second USB-C, mini-HDMI, two Pmods |
| Extras | an LED driver and a photodiode receiver, for optics; a noise source |
| Board | 158 x 119 mm, 6 layers, one 5 V USB-C, about 3 W |

## Status of rev A

Two boards were assembled. One of them, board A, has been in use since 2026-11-16.

| | status | detail |
|---|---|---|
| Power: every rail from one USB-C | **works** | |
| USB port for programming and serial | **dead as built** | works after the two changes below |
| Boot from flash | **works** | |
| 32 MB SDRAM | **works** | with its clock inverted in the FPGA; no error over the whole memory at 62.5 MHz |
| Clocks | **work** | the Si5351 to 225 MHz |
| ADC, both channels | **works** | clean to 87.5 MS/s; about 10.5 effective bits on small signals; large signals distort above about 2 MHz |
| DAC, both channels | **works** | clean at 187.5 MS/s |
| Gigabit Ethernet | **works** | both ADCs at 25 MS/s into GNU Radio: 858 Mbit/s, no packet lost |
| RISC-V Linux | **boots** | LiteX with a VexRiscv core at 50 MHz, Linux 6.12, loaded over the network |
| Second USB-C, the FPGA's own | unreliable | a PC did not see it at full speed in November; it has since 2026-12-25, now and then slowly. Cause not found |
| microSD | works | two cards read on four lines at 25 and 50 MHz, every CRC right (2026-12-24); November's silence was our gateware |
| Pmod sockets | wrong | mirrored against the Pmod standard; rev B follows it |
| LED driver | **works** | 20.0 mA out at J210 LED EXT (2026-12-25), measured with a jumper in place of the LED |
| On-board red LED | dead as built | its footprint is backwards; rev B has another part |
| Photodiode receiver | **works** | sees room light and a person's shadow; the path from LED to photodiode not tried yet |
| HDMI | not tested yet | |
| The second assembled board | not powered yet | |

Signals near full scale read up to 4 % low when the other ADC channel is idle: the ADC's reference mode pin is wired wrong
(found 2026-12-25; two wires on the back should mend rev A, and rev B has it right). The record: [`bringup/STATUS.md`](bringup/STATUS.md),
[`bringup/BRINGUP_LOG.md`](bringup/BRINGUP_LOG.md).

### What rev A needs before it works

| fault | change |
|---|---|
| Two supply pins of the USB chip (FT2232H) get 1.8 V. They need 3.3 V. | Remove ferrite bead FB6241. Solder a wire from +3V3 to its **left pad only**. |
| The USB data lines D+ and D- are swapped at the chip. | Use a USB cable with those two wires crossed. |

![Where the two changes are on the board](bringup/figs/rework_ftdi.png)

Either fault alone keeps the board off the PC. A wire across both pads of FB6241 puts 3.3 V on the chip's 1.8 V
core. Every fault and its fix for rev B: [`bringup/REVB.md`](bringup/REVB.md).

## What rev B changes

| | rev A | rev B |
|---|---|---|
| Programming port | dead without rework | the USB chip's 3.3 V pins get 3.3 V; D+ and D- the right way round |
| ADC reference | each channel's gain shifts with the other's level, up to 88 codes of 4096 | each channel has its own reference (the mode pin goes to ground). Not yet measured: test this first |
| Second USB-C | did not attach in November; attaches since 2026-12-25, now and then slowly | a plain 1.5 kΩ pull-up in place of a diode and 1 kΩ. Rev A's fault was never found, so test this too |
| Pmod sockets | mirrored | the standard's order. **A plug made for rev A's order does not fit rev B pin for pin** |
| microSD | works | adds card detect, a series resistor on the clock and four test pads (clock, command, data 0, ground) |
| LED driver | drew no current | a new range (22 mA at full scale) and a steadier loop. Rev A's circuit measured good on 2026-12-25; why its LED stayed dark in November is not known |
| On-board red LED | backwards | another part, the right way round |
| ADC preamps, photodiode | the two channels share supply noise | each preamp, and the photodiode, has its own filter on -4.2 V |
| CLK IN | miscounts slow, small sine waves | hysteresis |
| Ethernet chip's reset at power-up | about 4.4 ms by its parts' values; its maker asks for 10 | about 20 ms |
| Labels | RAILS and the bench input easy to misread | each rail's name beside its pin; +5V and GND in large type |

The FPGA is the same chip in a faster grade, because that is the one JLCPCB has in stock. The converters, the clock generator,
the SDRAM and Ethernet keep their parts and their FPGA pins, so the large-signal distortion above 2 MHz is still there.

## What "completely open" means here

| layer | what | built with |
|---|---|---|
| Schematic, PCB | a KiCad 10 project, generated by Python in `gen/` and `pcb/` | KiCad |
| FPGA | Lattice ECP5 | Yosys, nextpnr, Project Trellis, openFPGALoader |
| Verilog | the bring-up designs in [`gateware/bringup/`](gateware/bringup/README.md) | |
| RISC-V processor | VexRiscv in a LiteX system; the board's platform file is [`gateware/litex/`](gateware/litex/) | LiteX |
| Linux | 6.12, with a driver for the converters | Buildroot |
| Ethernet | RTL8211F PHY; UDP in Verilog, or LiteEth | |

The chips themselves are ordinary closed silicon with public data sheets.

Against a Red Pitaya STEMlab 125-14:

| | Red Pitaya | this board |
|---|---|---|
| Inputs | 2 x 14 bits, 125 MS/s | 2 x 12 bits, 65 MS/s |
| Outputs | 2 x 14 bits, 125 MS/s | 2 x 14 bits, 125 MS/s |
| FPGA and its tools | Xilinx Zynq: Vivado | Lattice ECP5: Yosys and nextpnr |
| Processor | ARM cores in the Zynq | a RISC-V core you can read, in the FPGA |
| Memory | 512 MB | 32 MB |

Fewer bits in and a slower processor; nothing you cannot open.

## What is here

| path | what |
|---|---|
| `*.kicad_sch`, `ECP5-2ADC-2DAC.kicad_pcb` | the KiCad 10 project; the schematic as [PDF](docs/images/ECP5-2ADC-2DAC_schematic.pdf) |
| [`mfg/release/`](mfg/release/) | rev B for JLCPCB: Gerbers, BOM, placement, and the order form's answers in [`FABRICATION_NOTES.txt`](mfg/release/FABRICATION_NOTES.txt) |
| [`revA/`](revA/README.md) | rev A: the board file, the schematic, its FPGA pins and what was uploaded to JLCPCB |
| [`gateware/`](gateware/bringup/README.md) | the pin constraints, the bring-up Verilog and its bitstreams, the LiteX platform file |
| [`bringup/`](bringup/README.md) | the bench programs, the log of every measurement, the list for rev B |
| `gen/`, `pcb/`, `mfg/`, `tools/`, `sim/` | the scripts that generate and check the design (`python3 build.py`) |
| [`docs/DESIGN.md`](docs/DESIGN.md) | the design and its reasons, build by build |
| [`design_review/`](design_review/README.md) | six reviews before the order, and [what was done about them](DESIGN_REVIEW_RESPONSE.md) |
| [`photos/`](photos/README.md) | the board as delivered |

## How it was made

Jason Gallicchio designed this with Claude (Anthropic's Fable 5.1, Opus 5.5 and, for rev B, Opus 5.6, in Claude Code).

| | dates | days |
|---|---|---|
| Design, to the order at JLCPCB | 2026-10-01 to 2026-10-09 | 9 |
| Boards delivered | 2026-11-05 | |
| Bring-up and debugging so far | 2026-11-16 to 2026-11-18, 2026-12-23 to 2026-12-26 | 7 |
| Rev B: schematic, board and release, not ordered yet | 2026-12-25, corrected 2026-12-26 and 2026-12-29 | 3 |

Every prompt and every response is kept: [`CLAUDE_CODE_CHAT.md`](CLAUDE_CODE_CHAT.md).

The board grew up in a private repository of the research group. Its commits are here; vendor datasheets are
not. Commit hashes quoted in the documents are the old ones: [`docs/COMMIT_MAP.tsv`](docs/COMMIT_MAP.tsv).

## Design rules

The documents and code here cite `CLAUDE_PCB.md` by section number. That file is now
[ai-pcb-design](https://github.com/gallicchio/ai-pcb-design), a public guide to the lessons of
these boards; its [LEGACY.md](https://github.com/gallicchio/ai-pcb-design/blob/main/LEGACY.md)
says where each old section went.

## Licence

Hardware under CERN-OHL-P-2.0, software under MIT: [`LICENSE`](LICENSE).
