# Scratch of 2026-12-25 (board A)

Run from the repository's top folder, with the bring-up design running and J204 -> J101, J205 -> J102 fitted.

* `grid.py`, `grid.npz`: REVB 27. Each ADC channel's error against both channels' levels (11 x 11), and how fast it follows.
* `dcline.py`, `hold.py`: the DC line with both DACs stepped **together**, which hides REVB 27; and levels held for 15 s.
* `tapb.py`: DAC 2 stepped, read by ADC B and by the scope's CH4 on J108 TAP B.
* `ethlong.py`: 458,745 frames from the board to this PC alone, each one compared.
* `usbuser.py`, `usbrise.py`: REVB 20. USB USER's lines held in each state against bell's kernel log, and how fast D+ rises.
* `sdwrite.json`: the five writing runs of `../sdwrite.py` on the card in J504, 19:59-20:20: each run's numbers, its histogram of pauses (bucket k starts at
  (4 + k % 4) * 2^(k // 4 - 2) cycles of 10 ns) and its 20 longest logged pauses (in seconds).
