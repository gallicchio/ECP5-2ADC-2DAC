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
//     at 100 kHz, inside the SD specification's 100-400 kHz;
//   * (2026-12-24) a real host for the card in native SD mode (rtl/sd_host.v): commands with their CRC-7, blocks
//     read and written on one data line or on all four with a CRC-16 per line, the card's clock up to 25 and
//     50 MHz and the sampling point adjustable: every one of the six lines carrying data at speed, and which
//     data line fails if one does.
// Pin settings (sdprobe_extra.lpf): no pull inside the FPGA on CMD and DAT0-3, so what pulls them up is the board's
// 47 k (R6501-R6505); a pull-up inside the FPGA on CLK, which has none on the board.
//
// One clock, 100 MHz from the PLL (pll_sdprobe, below), for the bus and everything else.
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
//   10 HOST_CTL  rw  [0] the host has the six lines (CLK runs; PINS, RISE and RUN are then without effect), [1] four
//                    data lines, [6:4] the sampling point (cycles after CLK rises), [15:8] CLK's half period in
//                    cycles less one (124: 400 kHz, 1: 25 MHz, 0: 50 MHz), [25:16] bytes in a data block (1-512)
//   11 HOST_ARG  rw  the next command's argument
//   12 HOST_CMD  wo  sends a command: [5:0] its index, [7:6] the response (0 none, 1 48 bits, 2 136 bits), [8] wait
//                    while DAT0 is low after it, [10:9] data (0 none, 1 read a block into RBUF, 2 write WBUF)
//   13 HOST_STAT ro  [0] busy, [1] no response, [2] the response's CRC-7 wrong, [3] the data never came (or DAT0
//                    stayed low), [7:4] a read's CRC-16 wrong on DAT0-3, [10:8] the card's verdict on a write (010
//                    taken), [11] an end bit wrong, [12] DAT0 as it reads now
//   14-18 HOST_RESP  ro  the response: 14 its last 32 bits (a 48-bit one: CRC and end bit in [7:0], the 32-bit
//                    value in 15's [7:0] and 14's [31:8]), up to 18's [7:0] for the first 8 of 136
//   19 WBUF_ADDR rw  [6:0] the word of the write buffer the next write of 1A goes to
//   1A WBUF_DATA wo  four bytes of the block to write, the first in [7:0]; the address steps on
//   20-3F        the recorder's writing tried on the card (rtl/sd_stream.v; 2026-12-25).  IT OVERWRITES THE CARD.
//   20 ST_CTL    rw  write [0] start, [1] stop after the block now going out; read [0] it runs, [1] it has ended, [6:4] what went
//                    wrong (0 nothing; rtl/sd_stream.v has the list), [10:8] the verdict if that was it
//   21 ST_FIRST  rw  the first block (SDHC and SDXC: a block address)      22 ST_COUNT  rw  how many blocks
//   23 ST_CHUNK  rw  blocks to a CMD25 (0: all in one)                     24 ST_PERIOD rw  cycles between two blocks of data (0: no wait)
//   25 ST_THRESH rw  pauses of so many cycles or more are logged           26 ST_SEL    rw  [9:0] the entry 30, 31 and 32 show
//   27 ST_WRITTEN 28 ST_TICKS (128 cycles each) 29 ST_LEVEL 2A ST_MAXLEVEL 2B ST_MAXBLK 2C ST_MAXBLK_AT 2D ST_MAXSTOP 2E ST_MAXSTOP_AT
//   2F ST_NOVER  ro  as rtl/sd_stream.v names them
//   30 ST_HIST   ro  histogram bucket SEL (0-127)      31 ST_LOG_AT, 32 ST_LOG_LEN  ro  log entry SEL: [31] after CMD12, [30:0] the block; cycles
//   33 ST_NCMDS  ro  CMD25s sent                       34 ST_STATUS ro  the card's status in the last response
//   1B DUMP_SEL  rw  what 7F streams: 0 the pins stored by RUN, 1 the read buffer (four bytes a word, the first in [7:0])
//   7E DUMP_LEN  rw  words a read of 7F streams
//   7F DUMP      ro  the pins stored by RUN, from step 0: [5:0]; or the read buffer (DUMP_SEL)
`default_nettype none

module sdprobe #(parameter BUILD_ID = 32'h20261225, UART_DIV = 100, HOST_TMO_BITS = 26) (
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
    reg         dump_sel = 0;                              // what the dump streams: the pins a pattern stored, or the host's read buffer
    reg  [31:0] rb_q = 0;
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
        dump_data <= dump_sel ? rb_q : {26'b0, cap_q};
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

    // ---- the host for native SD mode (rtl/sd_host.v), its read buffer and its write buffer ---------------------
    reg         h_en = 0, h_wide = 0;
    reg  [2:0]  h_phase = 3'd1;
    reg  [7:0]  h_div = 8'd124;
    reg  [9:0]  h_blen = 10'd512;
    reg  [31:0] h_arg = 0;
    wire        h_busy, h_cmd_tmo, h_cmd_crc, h_dat_tmo, h_end_bad;
    wire [3:0]  h_dat_crc;
    wire [2:0]  h_wstat;
    wire [135:0] h_resp;
    wire        rb_we;
    wire [8:0]  rb_addr, wb_addr;
    // the recorder's writing (rtl/sd_stream.v): while it runs, the host is its own
    reg  [31:0] s_first = 0, s_count = 0, s_chunk = 0, s_period = 0, s_thresh = 32'd1000000;
    reg  [9:0]  s_sel = 0;
    wire        s_run, s_done, s_go, s_rbusy, s_more, s_blk_ok, h_blk_done;
    wire [2:0]  s_why, s_why_v;
    wire [5:0]  s_index;
    wire [1:0]  s_dmode;
    wire [31:0] s_arg, s_status, s_written, s_ticks, s_level, s_maxlevel, s_maxblk, s_maxblk_at, s_maxstop, s_maxstop_at, s_nover, s_ncmds;
    wire [31:0] s_hist, s_log_at, s_log_len;
    wire [HOST_TMO_BITS+1:0] h_busy_len;
    wire [7:0]  s_wb;
    wire [7:0]  rb_data;
    wire        h_clk_o, h_cmd_o, h_cmd_oe;
    wire [3:0]  h_dat_o, h_dat_oe;
    reg  [7:0]  wb_q = 0, wb_data = 0;                      // the byte at wb_addr, two cycles after wb_addr: the block RAM's
                                                            // own output takes 6 ns, so a plain register follows it
    sd_host #(.TMO_BITS(HOST_TMO_BITS)) host (
        .clk(clk), .en(h_en), .div(h_div), .phase(h_phase), .wide(h_wide), .blen(h_blen),
        .go(s_run ? s_go : we && addr == 7'h12), .index(s_run ? s_index : wdata[5:0]), .arg(s_run ? s_arg : h_arg),
        .rtype(s_run ? 2'd1 : wdata[7:6]), .rbusy(s_run ? s_rbusy : wdata[8]), .dmode(s_run ? s_dmode : wdata[10:9]),
        .patient(s_run), .more(s_run && s_more), .blk_ok(s_blk_ok), .blk_done(h_blk_done), .busy_len(h_busy_len),
        .busy(h_busy), .cmd_tmo(h_cmd_tmo), .cmd_crc_bad(h_cmd_crc), .dat_tmo(h_dat_tmo), .dat_crc_bad(h_dat_crc),
        .dat_end_bad(h_end_bad), .wr_status(h_wstat), .resp(h_resp),
        .rb_we(rb_we), .rb_addr(rb_addr), .rb_data(rb_data), .wb_addr(wb_addr), .wb_data(s_run ? s_wb : wb_data),
        .clk_o(h_clk_o), .cmd_o(h_cmd_o), .cmd_oe(h_cmd_oe), .dat_o(h_dat_o), .dat_oe(h_dat_oe),
        .cmd_i(pin_s[1]), .dat_i(pin_s[5:2]));
    sd_stream stream (
        .clk(clk), .go(we && addr == 7'h20 && wdata[0] && h_en && !h_busy), .stop(we && addr == 7'h20 && wdata[1]),
        .first(s_first), .count(s_count), .chunk(s_chunk), .period(s_period), .thresh(s_thresh),
        .run(s_run), .done(s_done), .why(s_why), .why_v(s_why_v), .status(s_status), .written(s_written), .level(s_level),
        .max_level(s_maxlevel), .ticks(s_ticks), .max_blk(s_maxblk), .max_blk_at(s_maxblk_at), .max_stop(s_maxstop),
        .max_stop_at(s_maxstop_at), .n_over(s_nover), .n_cmds(s_ncmds), .sel(s_sel), .hist_q(s_hist), .log_at_q(s_log_at),
        .log_len_q(s_log_len), .h_go(s_go), .h_index(s_index), .h_arg(s_arg), .h_rbusy(s_rbusy), .h_dmode(s_dmode),
        .h_busy(h_busy), .h_cmd_tmo(h_cmd_tmo), .h_cmd_crc(h_cmd_crc), .h_dat_tmo(h_dat_tmo), .h_end_bad(h_end_bad), .h_wstat(h_wstat),
        .h_status(h_resp[39:8]), .h_blk_done(h_blk_done), .h_busy_len({{(30-HOST_TMO_BITS){1'b0}}, h_busy_len}), .h_more(s_more), .h_blk_ok(s_blk_ok),
        .wb_addr(wb_addr), .wb_data(s_wb));
    reg [7:0]  rbuf0 [0:127], rbuf1 [0:127], rbuf2 [0:127], rbuf3 [0:127];   // a block read: byte k in rbuf(k mod 4)
    reg [7:0]  wbuf [0:511];                                                 // a block to write
    reg [6:0]  wb_wa = 0;                                                    // the bus gives four bytes at a time:
    reg [31:0] wb_word = 0;                                                  // they go in one a cycle
    reg [1:0]  wb_n = 0;
    reg        wb_act = 0;
    always @(posedge clk) begin
        if (rb_we && rb_addr[1:0] == 2'd0) rbuf0[rb_addr[8:2]] <= rb_data;
        if (rb_we && rb_addr[1:0] == 2'd1) rbuf1[rb_addr[8:2]] <= rb_data;
        if (rb_we && rb_addr[1:0] == 2'd2) rbuf2[rb_addr[8:2]] <= rb_data;
        if (rb_we && rb_addr[1:0] == 2'd3) rbuf3[rb_addr[8:2]] <= rb_data;
        rb_q <= {rbuf3[dump_addr[6:0]], rbuf2[dump_addr[6:0]], rbuf1[dump_addr[6:0]], rbuf0[dump_addr[6:0]]};
        if (wb_act) wbuf[{wb_wa, wb_n}] <= wb_word[7:0];
        wb_q <= wbuf[wb_addr];
        wb_data <= wb_q;
    end
    always @(posedge clk) begin
        if (we && addr == 7'h19) wb_wa <= wdata[6:0];
        if (we && addr == 7'h1a) begin wb_word <= wdata; wb_n <= 0; wb_act <= 1'b1; end
        else if (wb_act) begin
            wb_word <= {8'h00, wb_word[31:8]}; wb_n <= wb_n + 1'b1;
            if (wb_n == 2'd3) begin wb_act <= 1'b0; wb_wa <= wb_wa + 1'b1; end
        end
    end

    // ---- the pads: the host if it has them; else the pattern while it plays, else PINS; the rise timer takes its
    //      one line ------------------------------------------------------------------------------------------------
    always @(posedge clk) begin
        o  <= run_d ? pat_q[5:0]  : st_o;
        oe <= run_d ? pat_q[11:6] : st_oe;
        if (rs == R_LOW)  begin o[rline] <= 1'b0; oe[rline] <= 1'b1; end
        if (rs == R_WAIT) oe[rline] <= 1'b0;
        if (h_en) begin o <= {h_dat_o, h_cmd_o, h_clk_o}; oe <= {h_dat_oe, h_cmd_oe, 1'b1}; end
    end

    // ---- the registers ----------------------------------------------------------------------------------
    always @(posedge clk) if (we) case (addr)
        7'h02: scratch <= wdata;
        7'h03: begin st_o <= wdata[5:0]; st_oe <= wdata[13:8]; end
        7'h05: pat_wa <= wdata[11:0];
        7'h06: pat_wa <= pat_wa + 1'b1;
        7'h08: step_div <= wdata[15:0];
        7'h10: begin h_en <= wdata[0]; h_wide <= wdata[1]; h_phase <= wdata[6:4]; h_div <= wdata[15:8]; h_blen <= wdata[25:16]; end
        7'h11: h_arg <= wdata;
        7'h1b: dump_sel <= wdata[0];
        7'h21: s_first <= wdata;
        7'h22: s_count <= wdata;
        7'h23: s_chunk <= wdata;
        7'h24: s_period <= wdata;
        7'h25: s_thresh <= wdata;
        7'h26: s_sel <= wdata[9:0];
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
        7'h10: rdata = {6'b0, h_blen, h_div, 1'b0, h_phase, 2'b0, h_wide, h_en};
        7'h11: rdata = h_arg;
        7'h13: rdata = {19'b0, pin_s[2], h_end_bad, h_wstat, h_dat_crc, h_dat_tmo, h_cmd_crc, h_cmd_tmo, h_busy};
        7'h14: rdata = h_resp[31:0];
        7'h15: rdata = h_resp[63:32];
        7'h16: rdata = h_resp[95:64];
        7'h17: rdata = h_resp[127:96];
        7'h18: rdata = {24'b0, h_resp[135:128]};
        7'h19: rdata = {25'b0, wb_wa};
        7'h1b: rdata = {31'b0, dump_sel};
        7'h20: rdata = {21'b0, s_why_v, 1'b0, s_why, 2'b0, s_done, s_run};
        7'h21: rdata = s_first;
        7'h22: rdata = s_count;
        7'h23: rdata = s_chunk;
        7'h24: rdata = s_period;
        7'h25: rdata = s_thresh;
        7'h26: rdata = {22'b0, s_sel};
        7'h27: rdata = s_written;
        7'h28: rdata = s_ticks;
        7'h29: rdata = s_level;
        7'h2a: rdata = s_maxlevel;
        7'h2b: rdata = s_maxblk;
        7'h2c: rdata = s_maxblk_at;
        7'h2d: rdata = s_maxstop;
        7'h2e: rdata = s_maxstop_at;
        7'h2f: rdata = s_nover;
        7'h30: rdata = s_hist;
        7'h31: rdata = s_log_at;
        7'h32: rdata = s_log_len;
        7'h33: rdata = s_ncmds;
        7'h34: rdata = s_status;
        7'h7e: rdata = {16'b0, dump_len};
        default: rdata = 32'h0;
    endcase

    // ---- the LEDs: LED0 beats (this design is loaded), LED1 the PLL's lock, LED2 the bus, LED3 a pattern, a timer or a command, LED4 the host --
    reg [26:0] beat = 0;
    always @(posedge clk) beat <= beat + 1'b1;
    reg [22:0] act_stretch = 0;
    always @(posedge clk) if (bus_active) act_stretch <= {23{1'b1}}; else if (act_stretch != 0) act_stretch <= act_stretch - 1'b1;
    assign led0 = beat[26];
    assign led1 = pll_lock;
    assign led2 = act_stretch != 0;
    assign led3 = run_busy || rs != R_IDLE || h_busy;
    assign led4 = h_en;                                     // LED4: the host has the lines
    assign {led7, led6, led5} = 3'b000;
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
