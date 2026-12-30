"""Do the lines in the ADCs' noise come from the Ethernet PHY?  Captures of both ADCs (25 MS/s, 8192 samples, DACs at
mid-scale), the PHY running with its link up and held in reset (eth_rst_n), in turn; the power spectra averaged.
    python3 phylines.py [--rounds 5] [--caps 16] [--sim]      -> phylines.npz, phylines.json beside this file"""
import argparse, json, os, sys, time
import numpy as np
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(H, '../../gateware/bringup/host'))
ap = argparse.ArgumentParser(); ap.add_argument('--rounds', type=int, default=5); ap.add_argument('--caps', type=int, default=16)
ap.add_argument('--sim', action='store_true'); ap.add_argument('--out', default=os.path.join(H, 'phylines')); a = ap.parse_args()
if a.sim:
    from cosim import SimBoard as Board
else:
    from ecp5bu import Board
N, FS = (256 if a.sim else 8192), 25e6                    # (short in the RTL simulation, which plays every bit of the serial port)
win = np.hanning(N); amp = 2 / win.sum()                        # |rfft| * amp = codes peak of a tone in the middle of a bin
S = {s: np.zeros((2, N // 2 + 1)) for s in ('run', 'reset')}; X = {s: np.zeros(N // 2 + 1, complex) for s in S}; n = {s: 0 for s in S}; rms = {s: [] for s in S}
t0 = time.time(); links = []
with Board() as b:
    if not a.sim: assert b.ident() if callable(b.ident) else True
    b.adc_config(rate=FS)
    for d in (1, 2): b.dac(d, 'dc', code=8192)
    try:
        for r in range(a.rounds):
            for s in ('run', 'reset') if r % 2 == 0 else ('reset', 'run'):
                b.gpio(eth_rst_n=(s == 'run')); time.sleep(0.3)
                if s == 'run' and not a.sim:
                    t = time.time()
                    while not b.phy_status()['link_now']:
                        assert time.time() - t < 12, 'no link'
                        time.sleep(0.1)
                    links.append(round(time.time() - t + 0.3, 2)); time.sleep(0.2)
                for k in range(a.caps):
                    _, ca, cb, _ = b.capture(N)
                    F = [np.fft.rfft((c - c.mean()) * win) * amp for c in (ca, cb)]
                    S[s] += np.abs(F) ** 2; X[s] += F[0] * np.conj(F[1]); n[s] += 1; rms[s].append((ca.std(), cb.std()))
    finally:
        b.gpio(eth_rst_n=1)
f = np.fft.rfftfreq(N, 1 / FS); out = {'started': time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(t0)), 'seconds': round(time.time() - t0, 1), 'captures': n, 'link_after_s': links, 'lines': []}
for s in S: S[s] /= n[s]; X[s] /= n[s]
def local(y, w=40):                                             # the median of the bins round each one, itself left out by the median
    p = np.pad(y, w, mode='reflect'); return np.median(np.lib.stride_tricks.sliding_window_view(p, 2 * w + 1), axis=1)
R = {s: np.array([S[s][c] / local(S[s][c]) for c in (0, 1)]) for s in S}
for s in S: print(s, 'n', n[s], 'rms A %.3f B %.3f' % tuple(np.mean(rms[s], 0)), 'floor per bin, codes peak: A %.4f B %.4f' % tuple(np.sqrt(np.median(S[s], 1))))
lim = 1 + 6 / np.sqrt(min(n.values())); band = (f > 9e3) & (f < 12.45e6)
hit = sorted({int(i) for s in S for c in (0, 1) for i in np.nonzero((R[s][c] > lim) & band)[0]})
grp = [];
for i in hit:
    if grp and i - grp[-1][-1] <= 2: grp[-1].append(i)
    else: grp.append([i])
print('links after', links, '| lines: over the bins beside them by more than %.2f dB (6 sigma), power ratio in dB: run A B, reset A B; codes peak' % (10 * np.log10(lim)))
for g in grp:
    i = max(g, key=lambda j: max(R[s][c][j] for s in S for c in (0, 1)))
    d = [float(10 * np.log10(R[s][c][i])) for s in ('run', 'reset') for c in (0, 1)]
    e = [float(np.sqrt(max(0, S[s][c][i] - local(S[s][c])[i]))) for s in ('run', 'reset') for c in (0, 1)]
    out['lines'].append({'khz': round(f[i] / 1e3, 1), 'db_runA_runB_resetA_resetB': [round(x, 1) for x in d], 'codes_peak': [round(x, 4) for x in e]})
    print('%9.1f kHz  %5.1f %5.1f   %5.1f %5.1f   | %.3f %.3f  %.3f %.3f' % ((f[i] / 1e3,) + tuple(d) + tuple(e)))
np.savez_compressed(a.out + '.npz', f=f, **{'S_' + s: S[s] for s in S}, **{'X_' + s: X[s] for s in X}); json.dump(out, open(a.out + '.json', 'w'), indent=1)
print('%.0f s' % (time.time() - t0))
