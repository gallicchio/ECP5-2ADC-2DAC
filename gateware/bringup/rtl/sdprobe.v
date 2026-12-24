// ECP5-2ADC-2DAC rev A: a probe for the microSD socket (J504), for the card that does not answer (bringup/CONFIGS.md
// section 3).  It replaces the scratch design `sdbang` of 2026-11-16, which was never kept.  The PC reaches it over
// the FT2232H's serial channel with the bring-up design's register bus (rtl/regbus.v, 1 Mbaud); host/sdprobe.py
// drives it.  Nothing but the socket's six lines, the LEDs and the serial channel is used; the converters are held
// quiet as in rtl/blink.v.  Load it into the FPGA only (never the flash: the flash keeps the bring-up design).
//
// What it can do that the bring-up design's SPI check cannot:
//   * every line driven or released one at a time and all six read back: a line stuck low or high, two lines
//     bridged;
//   * the time each line takes to rise through its pull-up after being held low, in 10 ns steps: no pull-up seen
//     (an FPGA ball that does not reach the board), and the few picofarads a card adds to a line that reaches it;
//   * any sequence of levels on the six lines at a steady rate, the lines sampled at every step: the card's wake-up
//     in native SD mode (the answer comes back on CMD, which the bring-up design always drives) and in SPI mode,
//     at 100 kHz, inside the SD specification's 100-400 kHz.
// Pin settings (sdprobe_extra.lpf): no pull inside the FPGA on CMD and DAT0-3, so what pulls them up is the board's
// 47 k (R6501-R6505); a pull-up inside the FPGA on CLK, which has none on the board.
//
// One clock, 100 MHz from the PLL (pll_sdprobe, below), for the bus and everything else: the design meets 116 MHz.
// The lines, in every register: bit 0 CLK, 1 CMD, 2 DAT0, 3 DAT1, 4 DAT2, 5 DAT3.
//
// Register map (32-bit registers, 7-bit addresses; host/sdprobe.py has the same table):
//   00 ID        ro  0x5D9B0BE1
//   01 VERSION   ro  BUILD_ID
//   02 SCRATCH   rw
//   03 PINS      rw  [5:0] the levels the FPGA would drive, [13:8] which lines it drives (0 = released);
//                    reads add [21:16] the six pins as they are and [24] the PLL's lock
//   04 RISE      rw  write [2:0] a line, [31:16] clock cycles to hold it low first, less one: the line is driven low,
//                    released, and the cycles counted until it reads high.  Read [19:0] that count (RISE_OWN of them
//                    are the design's own), [30] it never rose (10.5 ms), [31] busy.
//   05 PAT_ADDR  rw  [11:0] where the next write of PAT_DATA goes
//   06 PAT_DATA  wo  one step of the pattern, [5:0] levels and [13:8] drives as in PINS; the address steps on
//   07 RUN       rw  write [11:0] the first step, [27:16] the last: the pattern plays, the pins stored at the end of
//                    each step; then the lines go back to PINS.  Read [0] busy, [27:16] the step it is at.
//   08 STEP      rw  [15:0] clock cycles a step lasts, less one (499: 5 us, so a clock made of two steps is 100 kHz)
//   7E DUMP_LEN  rw  words a read of 7F streams
//   7F DUMP      ro  the pins stored by RUN, from step 0: [5:0]
`default_nettype none

module sdprobe #(parameter BUILD_ID = 32'h20261223, UART_DIV = 100) (
    input  wire       clk_tcxo,
    input  wire       uart_rx,
    output wire       uart_tx,
    output wire       led0, led1, led2, led3, led4, led5, led6, led7,
    inout  wire       sd_clk, sd_cmd,
    inout  wire [3:0] sd_d,
    output wire       adc_pdwn_a, adc_pdwn_b, adc_dcs, adc_dfs, dac_mode, dac_sleep, eth_rst_n, usb_pullup
);
    assign adc_pdwn_a = 1'b1; assign adc_pdwn_b = 1'b1; assign adc_dcs = 1'b0; assign adc_dfs = 1'b0;
    assign dac_mode = 1'b1; assign dac_sleep = 1'b1; assign eth_rst_n = 1'b1; assign usb_pullup = 1'b0;

    wire clk, pll_lock;
    pll_sdprobe pll (.clkin(clk_tcxo), .clk100(clk), .locked(pll_lock));

    // ---- the register bus -------------------------------------------------------------------------------
    wire [7:0] rx_data, tx_data; wire rx_valid, tx_start, tx_busy;
    uart_rx #(.DIV(UART_DIV)) urx (.clk(clk), .rx(uart_rx), .data(rx_data), .valid(rx_valid));
    uart_tx #(.DIV(UART_DIV)) utx (.clk(clk), .data(tx_data), .start(tx_start), .busy(tx_busy), .tx(uart_tx));
    wire [6:0]  addr; wire [31:0] wdata; wire we; reg [31:0] rdata;
    wire [15:0] dump_addr; reg [31:0] dump_data = 0; wire bus_active;
    reg  [15:0] dump_len = 0;
    regbus bus (.clk(clk), .rx_data(rx_data), .rx_valid(rx_valid), .tx_data(tx_data), .tx_start(tx_start), .tx_busy(tx_busy),
                .addr(addr), .wdata(wdata), .we(we), .rdata(rdata), .dump_len(dump_len), .dump_addr(dump_addr), .dump_data(dump_data),
                .active(bus_active));

    // ---- the six lines ----------------------------------------------------------------------------------
    reg [5:0] o = 6'h3f, oe = 6'h00;                       // what the pads get
    assign sd_clk  = oe[0] ? o[0] : 1'bz;
    assign sd_cmd  = oe[1] ? o[1] : 1'bz;
    assign sd_d[0] = oe[2] ? o[2] : 1'bz;
    assign sd_d[1] = oe[3] ? o[3] : 1'bz;
    assign sd_d[2] = oe[4] ? o[4] : 1'bz;
    assign sd_d[3] = oe[5] ? o[5] : 1'bz;
    reg [5:0] pin_m = 6'h3f, pin_s = 6'h3f;                // the pins, through two flops
    always @(posedge clk) begin pin_m <= {sd_d[3], sd_d[2], sd_d[1], sd_d[0], sd_cmd, sd_clk}; pin_s <= pin_m; end

    reg [31:0] scratch = 0;
    reg [5:0]  st_o = 6'h3f, st_oe = 6'h00;                // PINS

    // ---- the rise timer ---------------------------------------------------------------------------------
    localparam R_IDLE = 2'd0, R_LOW = 2'd1, R_WAIT = 2'd2;
    reg [1:0]  rs = R_IDLE;
    reg [2:0]  rline = 0;
    reg [15:0] rhold = 0;
    reg [19:0] rcnt = 0;
    reg        rtmo = 0;
    wire       rise_go = we && addr == 7'h04 && rs == R_IDLE;
    always @(posedge clk) case (rs)
        R_IDLE: if (rise_go) begin rline <= wdata[2:0] > 3'd5 ? 3'd0 : wdata[2:0]; rhold <= wdata[31:16]; rcnt <= 0; rtmo <= 1'b0; rs <= R_LOW; end
        R_LOW:  if (rcnt[15:0] == rhold) begin rcnt <= 0; rs <= R_WAIT; end else rcnt <= rcnt + 1'b1;
        R_WAIT: if (pin_s[rline]) rs <= R_IDLE;
                else if (&rcnt) begin rtmo <= 1'b1; rs <= R_IDLE; end
                else rcnt <= rcnt + 1'b1;
        default: rs <= R_IDLE;
    endcase

    // ---- the pattern player -----------------------------------------------------------------------------
    reg [11:0] pat_mem [0:4095];
    reg [5:0]  cap_mem [0:4095];
    reg [11:0] pat_q = 0, pat_wa = 0, step = 0, last = 0;
    reg [5:0]  cap_q = 0;
    reg [15:0] step_div = 16'd499, dcnt = 0;
    reg        run_busy = 0, run_d = 0;
    wire       run_go = we && addr == 7'h07 && !run_busy;
    wire       step_end = run_busy && dcnt == step_div;
    always @(posedge clk) begin
        if (we && addr == 7'h06) pat_mem[pat_wa] <= {wdata[13:8], wdata[5:0]};
        pat_q <= pat_mem[step];
        if (step_end) cap_mem[step] <= pin_s;
        cap_q <= cap_mem[dump_addr[11:0]];
        dump_data <= {26'b0, cap_q};
    end
    always @(posedge clk) begin
        run_d <= run_busy;                                 // the pattern's word is one cycle behind `step`
        if (run_go) begin step <= wdata[11:0]; last <= wdata[27:16]; dcnt <= 0; run_busy <= 1'b1; end
        else if (run_busy) begin
            if (step_end) begin
                dcnt <= 0;
                if (step == last) run_busy <= 1'b0; else step <= step + 1'b1;
            end else dcnt <= dcnt + 1'b1;
        end
    end

    // ---- the pads: the pattern while it plays, else PINS; the rise timer takes its one line -------------------
    always @(posedge clk) begin
        o  <= run_d ? pat_q[5:0]  : st_o;
        oe <= run_d ? pat_q[11:6] : st_oe;
        if (rs == R_LOW)  begin o[rline] <= 1'b0; oe[rline] <= 1'b1; end
        if (rs == R_WAIT) oe[rline] <= 1'b0;
    end

    // ---- the registers ----------------------------------------------------------------------------------
    always @(posedge clk) if (we) case (addr)
        7'h02: scratch <= wdata;
        7'h03: begin st_o <= wdata[5:0]; st_oe <= wdata[13:8]; end
        7'h05: pat_wa <= wdata[11:0];
        7'h06: pat_wa <= pat_wa + 1'b1;
        7'h08: step_div <= wdata[15:0];
        7'h7e: dump_len <= wdata[15:0];
        default: ;
    endcase
    always @(*) case (addr)
        7'h00: rdata = 32'h5D9B0BE1;
        7'h01: rdata = BUILD_ID;
        7'h02: rdata = scratch;
        7'h03: rdata = {7'b0, pll_lock, 2'b0, pin_s, 2'b0, st_oe, 2'b0, st_o};
        7'h04: rdata = {rs != R_IDLE, rtmo, 10'b0, rcnt};
        7'h05: rdata = {20'b0, pat_wa};
        7'h07: rdata = {4'b0, step, 15'b0, run_busy};
        7'h08: rdata = {16'b0, step_div};
        7'h7e: rdata = {16'b0, dump_len};
        default: rdata = 32'h0;
    endcase

    // ---- the LEDs: LED0 beats (this design is loaded), LED1 the PLL's lock, LED2 the bus, LED3 a pattern or a timer --
    reg [26:0] beat = 0;
    always @(posedge clk) beat <= beat + 1'b1;
    reg [22:0] act_stretch = 0;
    always @(posedge clk) if (bus_active) act_stretch <= {23{1'b1}}; else if (act_stretch != 0) act_stretch <= act_stretch - 1'b1;
    assign led0 = beat[26];
    assign led1 = pll_lock;
    assign led2 = act_stretch != 0;
    assign led3 = run_busy || rs != R_IDLE;
    assign {led7, led6, led5, led4} = 4'b0000;
endmodule
`default_nettype wire

// 25 MHz to 100 MHz, as `ecppll -i 25 -o 100` writes it (VCO 600 MHz, feedback from CLKOP).
module pll_sdprobe (input clkin, output clk100, output locked);
(* FREQUENCY_PIN_CLKI="25" *)
(* FREQUENCY_PIN_CLKOP="100" *)
(* ICP_CURRENT="12" *) (* LPF_RESISTOR="8" *) (* MFG_ENABLE_FILTEROPAMP="1" *) (* MFG_GMCREF_SEL="2" *)
EHXPLLL #(
        .PLLRST_ENA("DISABLED"),
        .INTFB_WAKE("DISABLED"),
        .STDBY_ENABLE("DISABLED"),
        .DPHASE_SOURCE("DISABLED"),
        .OUTDIVIDER_MUXA("DIVA"),
        .OUTDIVIDER_MUXB("DIVB"),
        .OUTDIVIDER_MUXC("DIVC"),
        .OUTDIVIDER_MUXD("DIVD"),
        .CLKI_DIV(1),
        .CLKOP_ENABLE("ENABLED"),
        .CLKOP_DIV(6),
        .CLKOP_CPHASE(2),
        .CLKOP_FPHASE(0),
        .FEEDBK_PATH("CLKOP"),
        .CLKFB_DIV(4)
    ) pll_i (
        .RST(1'b0),
        .STDBY(1'b0),
        .CLKI(clkin),
        .CLKOP(clk100),
        .CLKFB(clk100),
        .PHASESEL0(1'b0),
        .PHASESEL1(1'b0),
        .PHASEDIR(1'b1),
        .PHASESTEP(1'b1),
        .PHASELOADREG(1'b1),
        .PLLWAKESYNC(1'b0),
        .ENCLKOP(1'b0),
        .LOCK(locked)
    );
endmodule
