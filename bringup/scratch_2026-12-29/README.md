# 2026-12-29, board A: do lines in the ADCs' noise come from the Ethernet chip?

`phylines.py` averages the spectra of both ADCs (25 MS/s, 8192 samples, DACs at mid-scale, 3.05 kHz a bin) with the RTL8211F running, link up, and held in
reset, in turn.  Results in `phylines.json` and `.npz` (17:09-17:10, 80 captures a state).  What it says is in `../BRINGUP_LOG.md`, 2026-12-29.  `--sim` runs it
on the simulated board with short records.
