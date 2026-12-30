"""The soak: the whole SDRAM and the Ethernet data path tested for hours while other loads are switched on and off.

    python3 bringup/soak.py --hours 11 --out bringup/data/board_A/soak_20261230      # claim ECP5-2ADC-2DAC@A first
    python3 bringup/soak.py --sim [--plant sdram|eth]                                # the simulated board, a minute; a planted fault must be found

It runs on the bring-up design in the flash; nothing is loaded and nothing is written but registers.  A cycle:
  * all 16 M words of the SDRAM written with one of seven patterns and read back (the board's count of both, 2 x 2^24, wraps to 0 in its 25 bits).  Meanwhile, in turn, the converters go to
    sleep and wake, HDMI's lines start and stop, and bursts of 1514-byte frames go round through the PHY's own loopback;
  * in every second cycle the PHY is put into hardware reset and released during the SDRAM test: the largest step this design can
    give the 3.3 V rail.  A weak test of REVB 41: an error would point at the supplies, no error proves nothing about their loops.
Frames are addressed to the board itself, so a switch would drop them, and none is sent unless the PHY says that its loopback is on.
Every cycle is a line of OUT.jsonl; OUT.json is the sum so far.  Ctrl-C or SIGTERM ends it in order, the board left as found."""
import argparse, json, os, signal, struct, sys, time, zlib
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(H, '../gateware/bringup/host'))
ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument('--hours', type=float, default=0.02); ap.add_argument('--sim', action='store_true'); ap.add_argument('--plant', choices=('sdram', 'eth'))
ap.add_argument('--out', default=None); a = ap.parse_args()
if a.plant and not a.sim: ap.error('--plant is for --sim')
if a.sim: from cosim import SimBoard as Board
else: from ecp5bu import Board
out = a.out or (os.path.join('/tmp', 'soak_sim') if a.sim else ap.error('--out is needed on the bench'))
WORDS, BURST, PAY = (512, 3, 18) if a.sim else (1 << 24, 500, 1472)
stop = []
for s in (signal.SIGINT, signal.SIGTERM): signal.signal(s, lambda *_: stop.append(1))


def own_frame(b):
    f = bytearray(b.eth_frame(PAY)[:-4]); f[0:6] = f[6:12]                                 # to itself: destination = source
    return bytes(f) + struct.pack('<I', zlib.crc32(bytes(f)) & 0xFFFFFFFF)


def loopback(b):
    """The PHY into its loopback; True when it says so.  After a reset it wants 30 ms before its registers are read."""
    for _ in range(5):
        if b.phy_id()[0] == 0x001C and b.phy_loopback(True) & 0x4000: b.wait(0.5); return True
        b.wait(0.1)
    return False


def burst(b, c):
    if b.mdio_read(1, 0) & 0x4000 == 0: c['no_loopback'] += 1; return
    b.eth_clear(); b.eth_send(BURST); b.wait(0.02); n = b.eth_counts()
    c['frames'] += BURST; c['frames_good'] += n['rx_good']; c['frames_bad'] += n['rx_bad']


def cycle(b, k, lat):
    c = dict(k=k, t=round(time.time(), 1), pattern=k % 7, frames=0, frames_good=0, frames_bad=0, no_loopback=0, steps=0, phy_reset=False)
    ctl = (c['pattern'] << 4) | ((lat + (1 if a.plant == 'sdram' and k == 1 else 0) * 3) << 8) | (1 << 12)
    b.wr('SDRAM_LEN', WORDS); b.wr('SDRAM_CTRL', ctl | 1); b.t.sleep(0.002); t0 = b.t.time(); i = 0
    while True:
        s = b.rd('SDRAM_STAT'); busy = not (s & 4 and not s & 2)
        if not busy and i >= 6: break
        if b.t.time() - t0 > 90: b.wr('SDRAM_CTRL', ctl | 2); raise IOError('SDRAM test not done after 90 s')
        on = i & 1
        if i % 6 < 2: b.gpio(pdwn_a=not on, pdwn_b=not on, dac_sleep=not on)
        elif i % 6 < 4: b.hdmi(on=not on, pattern=3)
        elif i % 6 == 4: burst(b, c)
        elif k % 2 and not c['phy_reset']:
            b.gpio(eth_rst_n=0); b.wait(0.05); b.gpio(eth_rst_n=1); b.wait(0.1); c['phy_reset'] = True
            c['phy_back'] = loopback(b)
        i += 1; c['steps'] += 1
    c.update(words=b.rd('SDRAM_WORDS'), sdram_errors=b.rd('SDRAM_ERR'), seconds=round(b.t.time() - t0, 2), pll=b.status()['pll_lock'])
    if c['sdram_errors']: c.update(first_addr=b.rd('SDRAM_ERR_ADDR'), first_data='%08x' % b.rd('SDRAM_ERR_DATA'))
    if a.plant == 'eth' and k == 1: c['frames_good'] -= 1
    c['ok'] = c['sdram_errors'] == 0 and c['words'] == 2 * WORDS % (1 << 25) and c['frames_good'] == c['frames'] > 0 and not c['frames_bad'] and not c['no_loopback'] and c['pll'] and c.get('phy_back', True)
    return c


t0 = time.time(); T = dict(started=time.strftime('%Y-%m-%d %H:%M:%S'), cycles=0, words=0, sdram_errors=0, frames=0, frames_lost_or_bad=0, phy_resets=0, steps=0, bus_faults=0, bad_cycles=[])
with Board() as b, open(out + '.jsonl', 'a') as log:
    T['version'] = b.ident()['version']; g0 = b.gpio(); h0 = b.hdmi()
    if a.sim: lat = 3
    else:
        good = [l for l, e in b.sdram_scan().items() if e == 0]; assert good, 'no read latency of the SDRAM works'; lat = good[len(good) // 2]
    T['read_latency'] = lat; T['loopback_at_start'] = loopback(b); b.eth_load(own_frame(b)); k = 0
    try:
        while not stop and (k < 3 if a.sim else time.time() - t0 < 3600 * a.hours):
            try: c = cycle(b, k, lat)
            except (IOError, OSError) as e:
                c = dict(k=k, t=round(time.time(), 1), fault=str(e)[:200], ok=False); T['bus_faults'] += 1
                if T['bus_faults'] > 20: T['ended'] = 'more than 20 bus faults'; stop.append(1)
                else:
                    time.sleep(2)
                    try: b.resync(); loopback(b)
                    except (IOError, OSError): pass
            log.write(json.dumps(c) + '\n'); log.flush(); k += 1
            T['cycles'] = k; T['words'] += WORDS if 'words' in c else 0; T['sdram_errors'] += c.get('sdram_errors', 0); T['frames'] += c.get('frames', 0); T['steps'] += c.get('steps', 0)
            T['frames_lost_or_bad'] += c.get('frames', 0) - c.get('frames_good', 0); T['phy_resets'] += int(c.get('phy_reset', False)); T['hours'] = round((time.time() - t0) / 3600, 3)
            if not c['ok'] and len(T['bad_cycles']) < 50: T['bad_cycles'].append(c)
            json.dump(T, open(out + '.json.new', 'w'), indent=1); os.replace(out + '.json.new', out + '.json')
            if not c['ok'] or k <= 3 or k % 100 == 0: print(time.strftime('%H:%M:%S'), 'cycle', k, 'ok' if c['ok'] else 'FAULT ' + json.dumps(c), flush=True)
    finally:
        b.gpio(eth_rst_n=1, pdwn_a=g0['pdwn_a'], pdwn_b=g0['pdwn_b'], dac_sleep=g0['dac_sleep']); b.hdmi(on=h0['on'], pattern=h0['pattern']); b.phy_loopback(False)
print(json.dumps({k: v for k, v in T.items() if k != 'bad_cycles'})); print('PASS' if T['cycles'] and not T['bad_cycles'] else 'FAIL: %d bad cycles, %s' % (len(T['bad_cycles']), out + '.json'))
sys.exit(0 if T['cycles'] and not T['bad_cycles'] else 1)
