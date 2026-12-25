"""REVB 20: hold USB USER's lines in each state for 3 s and print what bell's kernel logged meanwhile.
Run from the repository's top folder; board on USB PROG, bring-up design running, USB USER cabled to the PC."""
import sys, time, subprocess, datetime
sys.path.insert(0, 'gateware/bringup/host'); sys.path.insert(0, 'bringup')
import ecp5bu
b = ecp5bu.Board(sys.argv[1] if len(sys.argv) > 1 else 'auto') if hasattr(ecp5bu, 'Board') else None
def klog(t0):
    o = subprocess.run(['journalctl', '-k', '--no-pager', '-o', 'short-precise', '--since', t0.strftime('%Y-%m-%d %H:%M:%S')], capture_output=True, text=True).stdout
    return [l for l in o.splitlines() if 'usb' in l.lower() and l.split()[2] >= t0.strftime('%H:%M:%S.%f')]
def phase(name, on, off, secs=3.0):
    b.usb_drive(clear=True); time.sleep(0.05); t0 = datetime.datetime.now(); on(); time.sleep(0.02)
    first = b.usb_lines(); n = [0, 0, 0, 0]; end = time.time() + secs
    while time.time() < end:
        l = b.usb_lines(); n[(l['dp'] << 1) | l['dn']] += 1
    a = b.usb_lines(); off(); time.sleep(0.8)
    print('%-34s at once D+%d D-%d; polled (D+D-) 00:%d 01:%d 10:%d 11:%d; se0 %d ms, edges %d/%d' % (name, first['dp'], first['dn'], *n, a['se0_ms'], a['dp_edges'], a['dn_edges']))
    for l in klog(t0): print('      ', l.split()[2], l.split('kernel: ')[-1][:110])
g, d = (lambda v: b.gpio(usb_pullup=v)), b.usb_drive
g(0); d()
phase('nothing driven', lambda: None, lambda: None)
phase('pull-up on D+ (H13)', lambda: g(1), lambda: g(0))
phase('D- driven high', lambda: d(dn=1), lambda: d())
phase('D+ driven high', lambda: d(dp=1), lambda: d())
phase('pull-up on, D- driven low', lambda: (g(1), d(dn=0)), lambda: (g(0), d()))
phase('both driven low', lambda: d(dp=0, dn=0), lambda: d())
g(0); d()
