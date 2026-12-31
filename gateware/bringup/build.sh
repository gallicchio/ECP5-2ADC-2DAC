#!/bin/sh
# Synthesise, place, route and pack one of the bring-up designs against a board's generated LPF (BOARD=A, the default, or B).
#   ./build.sh blink      -> build/blink.bit    (rtl/blink.v: LEDs, CLK OUT, a serial greeting)
#   ./build.sh bringup    -> build/bringup.bit  (rtl/top.v: the register bus and every engine)
#   ./build.sh sdprobe    -> build/sdprobe.bit  (rtl/sdprobe.v: the microSD socket's six lines; FPGA only, never the flash)
# The tools are the oss-cad-suite's; set OSS_CAD_SUITE if yours is elsewhere.  Load a bitstream with
#   openFPGALoader -c ft2232 build/bringup.bit          (into the FPGA, until the next power cycle)
#   openFPGALoader -c ft2232 -f build/bringup.bit       (into the flash: it boots by itself from then on)
set -e
cd "$(dirname "$0")"
OSS=${OSS_CAD_SUITE:-$HOME/mudd/133electronics/icepi-zero-dac-adc/tools/oss-cad-suite}
PATH="$OSS/bin:$PATH"; export PATH
LPF=build/$1.lpf
# Which board: rev A's pins (../../revA/, the two boards on the bench) unless BOARD=B says rev B's (../, the current design).
# Their Pmod, LED and card-detect balls differ; a bitstream for the one on the other drives the wrong Pmod pins.
case "${BOARD:-A}" in
  A) PINS=../../revA/ecp5_2adc_2dac.lpf; SIZE=25k ;;      # LFE5U-25F
  B) PINS=../ecp5_2adc_2dac.lpf; SIZE=45k ;;              # LFE5U-45F: a bitstream for the one is refused by the other
  *) echo "BOARD is A or B"; exit 2 ;;
esac
mkdir -p build
case "$1" in
  blink)   TOP=blink;  SRC="rtl/blink.v rtl/uart.v"; cp $PINS $LPF ;;
  bringup) TOP=top;    SRC="rtl/top.v rtl/uart.v rtl/regbus.v rtl/cdc.v rtl/clkcount.v rtl/adc_capture.v rtl/dac_gen.v rtl/sdram_test.v rtl/pll_sys.v rtl/periph.v rtl/eth_test.v rtl/hdmi_test.v"
           [ -f rtl/tmds_enc.v ] && SRC="$SRC rtl/tmds_enc.v"
           cat $PINS bringup_extra.lpf > $LPF ;;      # the board's constraints, then this design's pulls
  sdprobe) TOP=sdprobe; SRC="rtl/sdprobe.v rtl/sd_host.v rtl/sd_stream.v rtl/uart.v rtl/regbus.v"
           cat $PINS sdprobe_extra.lpf > $LPF ;;      # no pull inside the FPGA on CMD and DAT0-3; one on CLK
  *) echo "usage: $0 blink|bringup|sdprobe"; exit 2 ;;
esac
NAME=${1}
BUILD_ID=$(date +%Y%m%d)
cd rtl   # $readmemh("sine_lut.hex") is relative to the working directory
CHPARAM=""; [ "$TOP" = top ] || [ "$TOP" = sdprobe ] && CHPARAM="chparam -set BUILD_ID 32'h$BUILD_ID $TOP;"
yosys -q -l ../build/$NAME.yosys.log -p "read_verilog -defer $(for f in $SRC; do echo ../$f; done | tr '\n' ' '); $CHPARAM synth_ecp5 -top $TOP -json ../build/$NAME.json" || { tail -30 ../build/$NAME.yosys.log; exit 1; }
cd ..
# A wire nothing drives is constant in the chip while the simulation looks right (a name read inside another module does it).
! grep "has no driver" build/$NAME.yosys.log || exit 1
# An inout pin the synthesis tied to a constant is driven, and its readers are cut off (the microSD's DAT0, November 2026).
python3 - build/$NAME.json $TOP <<'PY' || exit 1
import json, sys
m = json.load(open(sys.argv[1]))['modules'][sys.argv[2]]
bad = [p for p, v in m['ports'].items() if v['direction'] == 'inout' and any(isinstance(b, str) for b in v['bits'])]
if bad: sys.exit('inout pins tied to a constant by the synthesis: %s (only read, or assigned plain z?  Use BB cells with T = 1, as rtl/top.v does for sd_d)' % ', '.join(bad))
PY
# nextpnr's result moves some 10 % from seed to seed, and the design has two 125 MHz domains since 2026-11-15:
# try seeds, four side by side, until every clock meets its constraint; the lowest that does is kept.  If none of eight does,
# build the last one and say so.
OK=0
place() { nextpnr-ecp5 --$SIZE --package CABGA256 --speed 6 --json build/$NAME.json --lpf $LPF --textcfg build/$NAME.s$1.config \
    --lpf-allow-unconstrained --seed $1 > build/$NAME.s$1.log 2>&1; }
for BATCH in "1 2 3 4" "5 6 7 8"; do
    PIDS=""
    for SEED in $BATCH; do rm -f build/$NAME.s$SEED.ok; { place $SEED && touch build/$NAME.s$SEED.ok; } & PIDS="$PIDS $!"; done
    wait $PIDS || true
    for SEED in $BATCH; do
        grep -q "Max frequency for clock" build/$NAME.s$SEED.log || { tail -40 build/$NAME.s$SEED.log; exit 1; }     # not a timing failure
        if [ -f build/$NAME.s$SEED.ok ]; then OK=1; break; fi
        echo "seed $SEED: $(grep -E 'Max frequency for clock.*FAIL' build/$NAME.s$SEED.log | tail -3 | sed 's/^Info: *//' | tr '\n' ';')"
    done
    [ $OK = 1 ] && break
done
[ $OK = 1 ] && { mv build/$NAME.s$SEED.config build/$NAME.config; mv build/$NAME.s$SEED.log build/$NAME.pnr.log; }
rm -f build/$NAME.s[1-8].config build/$NAME.s[1-8].log build/$NAME.s[1-8].ok
if [ $OK = 0 ]; then
    echo "NO SEED MET TIMING: building seed 8 anyway (--timing-allow-fail); read build/$NAME.pnr.log before trusting this bitstream"
    nextpnr-ecp5 --$SIZE --package CABGA256 --speed 6 --json build/$NAME.json --lpf $LPF --textcfg build/$NAME.config \
        --lpf-allow-unconstrained --timing-allow-fail --seed 8 > build/$NAME.pnr.log 2>&1 || { tail -40 build/$NAME.pnr.log; exit 1; }
fi
ecppack --compress build/$NAME.config build/$NAME.bit
echo "seed $SEED"
grep -E "Max frequency for clock|Info: Device utilisation|LUT4:|TRELLIS_IO:|DP16KD:|EHXPLLL:|MULT18X18D:" build/$NAME.pnr.log | sed 's/^Info: *//' | tail -24
grep -ci "warning" build/$NAME.pnr.log | sed 's/^/warnings: /'
ls -la build/$NAME.bit
