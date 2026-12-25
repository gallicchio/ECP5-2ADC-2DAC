"""REVB 20: how long after the pull-up goes on does D+ read high, after a short and a long rest?  Same conditions as usbuser.py."""
import sys, time
sys.path.insert(0, 'gateware/bringup/host')
import ecp5bu
b = ecp5bu.Board('auto')
b.gpio(usb_pullup=0); b.usb_drive()
for rest in (0.1, 0.1, 0.5, 1, 2, 3, 3, 5, 0.1, 5):
    for how in ('pull-up', 'D+ driven'):
        time.sleep(rest); b.usb_drive(clear=True); t = time.perf_counter()
        b.gpio(usb_pullup=1) if how == 'pull-up' else b.usb_drive(dp=1)
        rise = None; seq = []
        while time.perf_counter() - t < 0.45:
            l = b.usb_lines(); now = (time.perf_counter() - t) * 1e3; s = '%d%d' % (l['dp'], l['dn'])
            if not seq or seq[-1][1] != s: seq.append((round(now, 1), s))
            if l['dp'] and rise is None: rise = now
        b.gpio(usb_pullup=0); b.usb_drive()
        print('rest %.1f s, %-9s D+ first read high at %s ms; (ms, D+D-) %s' % (rest, how, 'never' if rise is None else '%.1f' % rise, seq[:7]))
