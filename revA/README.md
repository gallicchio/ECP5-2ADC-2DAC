# Rev A, as ordered

The two boards on the bench (A and B) are this board.  Everything outside this folder is rev B.

| file | what |
|---|---|
| `ECP5-2ADC-2DAC_revA.kicad_pcb` | the board file |
| `ECP5-2ADC-2DAC_revA_schematic.pdf` | the schematic |
| `render-top.png`, `render-bottom.png` | KiCad's renders; `bringup/make_figs.py` draws the bench pictures on the first |
| `ecp5_2adc_2dac.lpf`, `ecp5_2adc_2dac_litex.py` | rev A's FPGA pins; `gateware/bringup/build.sh` uses them unless told `BOARD=B` |
| `build/` | the netlist, the placement, the pin plan and the LCSC codes |
| `release/` | what was uploaded to JLCPCB for the order of 2026-10-09 (commit eb611a0) |

**Do not order from `release/`.**  Rev A's faults and the two changes each board needs are in [`../bringup/REVB.md`](../bringup/REVB.md).

**Build a design again for rev B.**  Rev B moved LED0, 1, 6 and 7 and all the Pmod pins but PMODB_0 and PMODB_6, and added card detect on P11.
The tutorial's `board/make_lpf.py` writes "rev A" into its header whatever it is given: for rev A give it `revA/ecp5_2adc_2dac.lpf`, not `gateware/`'s.
The converters, clocks, memory, Ethernet, HDMI, microSD and USB pins are where they were.
