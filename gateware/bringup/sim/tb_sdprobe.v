// The microSD probe (rtl/sdprobe.v) with the socket, its pull-ups and a card around it, driven live by its own
// Python (host/sdprobe.py --sim) through two named pipes, as sim/tb_cosim.v is (S xx, R n, W n, T, F, K id v, E).
// The world around the six lines, each a knob (K id value):
//   1  a card in the socket (0, 1)
//   2  lines that do not reach the card: a tail's solder joint or a spring (a mask: 1 CLK, 2 CMD, 4 DAT0, 8 DAT1,
//      16 DAT2, 32 DAT3)
//   3  FPGA balls that do not reach the board (the same mask): no pull-up and no card on that pin
//   4  a solder bridge: 1 CMD to VDD, 2 DAT0 to CLK, 3 DAT0 to VDD, 4 CMD to GND
//   5  the card has its supply (1) or not (0: an open VDD or VSS tail; it loads the lines and says nothing)
//   6  pull-up resistors missing (the mask; CLK's is inside the FPGA and cannot be)
//   7  a line's capacitance without a card, pF (12)        8  what a card's pin adds, pF (7)
//   9  how long after the clock's edge the card's lines have their new levels, ns (12; the SD specification allows
//      up to 14); from 1 ns after the edge until then they hold garbage, so a host that samples there reads wrong
//  10  the card is already in SPI mode (1), as the bring-up design's check leaves it
//  11  an old card (1): 2 GB, SD 1.0: no answer to CMD8 or CMD6, byte addresses, a version 1 CSD
//  12, 13  only with the card model from elsewhere (EXTCARD, below): it sends a wrong CRC-16, a wrong CRC-7
//  14, 15  pull-ups inside the card, kilohms (0: none): on CMD, DAT0, DAT1 and DAT2; on DAT3.  Measured on board A, 2026-12-24:
//      one card about 37 on all of them, another 50 on DAT3 alone (the specification's card-detect pull-up)
//  17, 18  writing many blocks: every n-th block (17; 0: none) is followed by a long busy of so many microseconds (18)
//  19  the n-th block of a many-block write gets the verdict 101 (0: none)      20  after the n-th, DAT0 never comes back (0: none)
//  21  the busy after a verdict starts so many clocks late (0)
//  22  the card is up already: selected, four lines, high speed (a netlist simulation has no time for the start-up)
//  16  the card keeps the mode it came up in (1): once ready in native mode, a CMD0 with DAT3 low gets no answer until its
//      supply has gone (two cards of two makers, board A, 2026-12-24)
// A released line that was low rises after 0.6 R C (the time an RC takes to reach the input's threshold, about
// 1.5 V of 3.3 V): R is the board's 47 k, or 60 k for the pull-up inside the FPGA on CLK; a ball that does not
// reach the board has 4 pF.  The card is in native SD mode (sd_native_model, below) until a CMD0 finds DAT3 low:
// from then on it is in SPI mode (models2.v's sd_spi_model) until its supply goes, as a real card is.
// The UART runs at 100 MHz / UART_DIV (6: 16.7 Mbaud) to keep runs short.
`timescale 1ns/1ps
module tb_sdprobe;
    integer wk, wj;
    parameter UART_DIV = 6;
    localparam real BIT = UART_DIV * 10.0;
    reg clk_tcxo = 0; always #20 clk_tcxo = ~clk_tcxo;

    integer k_card = 0, k_open = 0, k_ball = 0, k_bridge = 0, k_power = 1, k_nopull = 0;
    real    k_cb = 12.0, k_cc = 7.0, k_pull = 0.0, k_pull3 = 0.0;

    reg uart_rx = 1; wire uart_tx;
    wire [7:0] leds;
    wire [5:0] p;                                          // the FPGA's six pins: CLK, CMD, DAT0, DAT1, DAT2, DAT3
`ifdef GATES                                                // the netlist yosys made of it (UART_DIV 6, HOST_TMO_BITS 16 set there)
    sdprobe dut (
`else
    sdprobe #(.UART_DIV(UART_DIV), .HOST_TMO_BITS(16)) dut (
`endif
        .clk_tcxo(clk_tcxo), .uart_rx(uart_rx), .uart_tx(uart_tx),
        .led0(leds[0]), .led1(leds[1]), .led2(leds[2]), .led3(leds[3]), .led4(leds[4]), .led5(leds[5]), .led6(leds[6]), .led7(leds[7]),
        .sd_clk(p[0]), .sd_cmd(p[1]), .sd_d(p[5:2]),
        .adc_pdwn_a(), .adc_pdwn_b(), .adc_dcs(), .adc_dfs(), .dac_mode(), .dac_sleep(), .eth_rst_n(), .usb_pullup());

    // ---- each line's own level when nothing drives it: its pull-up and its capacitance ---------------------------
    reg  [5:0] node = 6'h3f;
    assign (pull1, pull0) p = node;
    wire [5:0] f_oe = dut.oe, f_o = dut.o;
    real rise_at [0:5];
    integer k;
    function has_pullup(input integer i);
        has_pullup = (i == 0) ? 1'b1 : !(k_ball[i] || k_nopull[i]);
    endfunction
    function real t_rise(input integer i); real c, rp, r; begin
        c = k_ball[i] ? 4.0 : k_cb + ((k_card != 0 && !k_open[i]) ? k_cc : 0.0);
        r  = (i == 0) ? 60.0 : 47.0;
        rp = (i == 0 || k_card == 0 || k_power == 0 || k_open[i] || k_ball[i]) ? 0.0 : (i == 5) ? k_pull3 : k_pull;
        if (rp > 0.0) r = r * rp / (r + rp);               // the card's own pull-up beside the board's
        t_rise = 0.6 * r * c;                              // kilohms x picofarads = nanoseconds
    end endfunction
    // The FPGA's drive is followed at once.  A line released while low rises t_rise later, if it has a pull-up (a
    // later release moves rise_at on, and the earlier tick then finds it is too soon); with none it reads low.
    reg [5:0] tick = 0;
    initial for (k = 0; k < 6; k = k + 1) rise_at[k] = 0;
    genvar g;
    generate for (g = 0; g < 6; g = g + 1) begin : ln
        always @(f_oe[g] or f_o[g]) if (f_oe[g]) node[g] = f_o[g];
        always @(negedge f_oe[g]) begin
            if (!has_pullup(g)) node[g] = 1'b0;
            else if (node[g] === 1'b0) begin
                rise_at[g] = $realtime + t_rise(g);
                tick[g] <= #(t_rise(g)) ~tick[g];
            end
        end
        always @(tick[g]) if (!f_oe[g] && node[g] === 1'b0 && has_pullup(g) && $realtime >= rise_at[g] - 0.01) node[g] = 1'b1;
    end endgenerate
    task settle; integer j; begin                          // after a knob moved: what the released lines read
        for (j = 0; j < 6; j = j + 1) if (!f_oe[j]) node[j] = has_pullup(j);
    end endtask
    // solder bridges
    assign (supply1, highz0) p[1] = (k_bridge == 1) ? 1'b1 : 1'bz;
    tranif1 br_d0_clk (p[0], p[2], k_bridge == 2);
    assign (supply1, highz0) p[2] = (k_bridge == 3) ? 1'b1 : 1'bz;
    assign (highz1, supply0) p[1] = (k_bridge == 4) ? 1'b0 : 1'bz;

    // ---- the card behind the socket's springs ----------------------------------------------------------------------
    wire [5:0] cut = k_open[5:0] | k_ball[5:0];             // lines that do not get from the FPGA to the card
    wire powered = k_card != 0 && k_power != 0;
    wire c_clk  = cut[0] ? 1'b0 : p[0];
    wire c_cmd, c_dat0, c_dat1, c_dat2, c_dat3;             // the card's own pins: high when nothing reaches them
    pullup (weak1) u_cmd (c_cmd);   pullup (weak1) u_d0 (c_dat0); pullup (weak1) u_d1 (c_dat1);
    pullup (weak1) u_d2  (c_dat2);  pullup (weak1) u_d3 (c_dat3);
    tranif0 s_cmd  (p[1], c_cmd,  cut[1]);
    tranif0 s_dat0 (p[2], c_dat0, cut[2]);
    tranif0 s_dat1 (p[3], c_dat1, cut[3]);
    tranif0 s_dat2 (p[4], c_dat2, cut[4]);
    tranif0 s_dat3 (p[5], c_dat3, cut[5]);
`ifdef EXTCARD
    // A card model from elsewhere in place of this file's, to try the host against something its author did not
    // write (host/sdprobe.py --sim --ext DIR): sdModel.v of the opencores "SD card controller", which is not in this
    // repository (gateware/bringup/README.md says where it is).  It is an SD 1.0 card with byte addresses that
    // sends and takes data on four lines only, and changes its lines as CLK falls, with no delay.  Knobs 12 and 13
    // make it send a wrong CRC-16 (and find one in what it is sent) and a wrong CRC-7.
    // Its clock is held low for the first microsecond: the line's x -> 1 at time 0 is a clock edge to it, before its
    // own start values have settled, and leaves its state machine in a state (0) it has no way out of.
    reg  e_on = 0;
    initial #1000 e_on = 1;
    wire e_clk = e_on & c_clk;
    sdModel #(.ramdisk(`EXT_RAMDISK), .log_file(`EXT_LOG)) ecard (.sdClk(e_clk), .cmd(c_cmd), .dat({c_dat3, c_dat2, c_dat1, c_dat0}));
`else
    sd_native_model ncard (.present(powered), .clk(c_clk), .cmd(c_cmd), .dat({c_dat3, c_dat2, c_dat1, c_dat0}));
    // the SPI side of the card listens whenever DAT3 is low, except while a block is on the data lines
    sd_spi_model    scard (.present(powered && !ncard.dbusy && !(ncard.lock && ncard.up)), .sck(c_clk), .cs_n(c_dat3), .mosi(c_cmd), .miso(c_dat0));
`endif

    // ---- the PC's UART: a sender, and a receiver that queues what the board says ---------------------------------
    realtime t_sent = 0;
    task send_byte(input [7:0] bb); integer j; begin
        if ($realtime - t_sent < BIT) #(BIT - ($realtime - t_sent));
        uart_rx = 0; #(BIT);
        for (j = 0; j < 8; j = j + 1) begin uart_rx = bb[j]; #(BIT); end
        uart_rx = 1; t_sent = $realtime;
    end endtask
    reg [7:0] rxq [0:65535]; integer wp = 0, rp = 0; reg [7:0] rb; integer i;
    always begin
        @(negedge uart_tx); #(BIT * 1.5);
        for (i = 0; i < 8; i = i + 1) begin rb[i] = (uart_tx === 1'b1); #(BIT); end
        rxq[wp % 65536] = rb; wp = wp + 1;
    end

    // ---- the command loop ------------------------------------------------------------------------------------------
    integer fi, fo, r, n, b, got, waited, id; real val;
    reg [8*8:1] kind;
    reg [8*400:1] cmd_path, resp_path;
    initial begin
        if (!$value$plusargs("cmd=%s", cmd_path) || !$value$plusargs("resp=%s", resp_path)) begin
            $display("tb_sdprobe: run it through host/sdprobe.py --sim (+cmd=PIPE +resp=PIPE)"); $finish;
        end
        fi = $fopen(cmd_path, "r"); fo = $fopen(resp_path, "w");
        #2000;
        forever begin
            r = $fscanf(fi, "%s", kind);
            if (r != 1) begin $display("tb_sdprobe: the command pipe closed at %t", $time); $finish; end
            case (kind[8:1])
            "S": begin r = $fscanf(fi, "%h", b); send_byte(b); end
            "W": begin r = $fscanf(fi, "%d", n); #(n); end
            "T": begin $fwrite(fo, "%0.0f\n", $realtime); $fflush(fo); end
            "F": rp = wp;
            "R": begin
                r = $fscanf(fi, "%d", n);
                got = 0; waited = 0;
                while (got < n && waited < 20000) begin
                    if (rp != wp) begin $fwrite(fo, "%02x\n", rxq[rp % 65536]); rp = rp + 1; got = got + 1; waited = 0; end
                    else begin #(BIT * 5); waited = waited + 1; end
                end
                if (got < n) $fwrite(fo, "TO\n");
                $fflush(fo);
            end
            "K": begin
                r = $fscanf(fi, "%d %f", id, val);
                case (id)
                1: k_card = val;  2: k_open = val;  3: k_ball = val;  4: k_bridge = val;  5: k_power = val;  6: k_nopull = val;
                7: k_cb = val;    8: k_cc = val;    14: k_pull = val;    15: k_pull3 = val;
`ifdef EXTCARD
                12: ecard.add_wrong_data_crc = (val != 0);          13: ecard.add_wrong_cmd_crc = (val != 0);
`else
                9: ncard.t_out = val;   10: ncard.spi = (val != 0);   11: ncard.old = (val != 0);    16: ncard.lock = (val != 0);
                17: ncard.stall_n = val;   18: ncard.stall_us = val;   19: ncard.bad_n = val;   20: ncard.hang_n = val;   21: ncard.late = val;
                22: begin ncard.sel = (val != 0); ncard.wide = ncard.sel; ncard.hs = ncard.sel; ncard.up = ncard.sel; end
`endif
                default: $display("tb_sdprobe: no knob %0d", id);
                endcase
                settle;
            end
            "E": begin
`ifdef EXTCARD
                $display("tb_sdprobe: ended at %t; the card was the model from elsewhere (its own log: %s)", $time, `EXT_LOG);
`else
                for (wk = 0; wk < 64; wk = wk + 1) if (ncard.w_lba[wk] != 32'hffffffff) begin      // what the card holds of what was written
                    $write("tb_sdprobe: holds %0d ", ncard.w_lba[wk]);
                    for (wj = 0; wj < 512; wj = wj + 1) $write("%02x", ncard.wmem[wk * 512 + wj]);
                    $write("\n");
                end
                $display("tb_sdprobe: many-block writes: blocks %0d, the host spoke while the card was busy %0d times, pause cycles by the card's count: longest %0.0f ns",
                         ncard.m_blocks, ncard.m_rude, ncard.m_longest);
                $display("tb_sdprobe: ended at %t; native commands %0d (CRC errors %0d, unknown %0d), blocks read %0d, written %0d (CRC wrong %0d); SPI commands %0d (CRC errors %0d, unknown %0d)",
                         $time, ncard.cmds, ncard.crc_errors, ncard.bad_cmds, ncard.rd_blocks, ncard.wr_blocks, ncard.wr_crc_bad,
                         scard.cmds, scard.crc_errors, scard.bad_cmds);
`endif
                $fclose(fo); $finish;
            end
            default: begin $display("tb_sdprobe: unknown command %s", kind); $finish; end
            endcase
        end
    end
endmodule

// A microSD card in native SD mode, as far as the probe and its host (rtl/sd_host.v) go.  An SDHC card of 7.4 GB:
//   CMD0 (no answer; with DAT3 low the card goes to SPI mode and this model falls silent until its supply goes),
//   CMD8 (R7), CMD55 (R1), ACMD41 (R3; ready on the third try), CMD2 (R2, the CID: maker 03, "SD", "SIMSD"),
//   CMD3 (R6: the address aaaa), CMD9 (R2, the CSD), CMD7 (R1 and busy on DAT0 for a while), CMD13, CMD16,
//   ACMD6 (one data line or four), ACMD51 (the SCR, 8 bytes), CMD6 (the 64-byte switch status; function 1 of
//   group 1 is high speed: from the end of that block the card's lines change after the RISING edge),
//   CMD17 (a block: block 0 is a partition table ending 55 aa, the others a pattern of their number; an even block
//   starts ten clocks after the command, under its own response, an odd one two hundred clocks after),
//   CMD25 and CMD12 (blocks written one after another; the last 64 written read back; stalls and faults by the knobs),
//   CMD24 (a block written: its CRC-16 checked on every line used, the verdict 010 or 101 on DAT0 two clocks after
//   the end bit, then busy for forty clocks; the last block written reads back).
// A command with a wrong CRC-7 gets no answer, as a real card gives none.  The lines are sampled on CLK's rising
// edge; the answer starts four clocks after the command's last bit; whatever the card drives has its new level
// t_out after CLK's falling edge (high speed: its rising edge) and is garbage from t_hold after that edge until then.
module sd_native_model (input present, input clk, inout cmd, inout [3:0] dat);
    real t_out = 12.0, t_hold = 1.0;
    reg c_drive = 0, c_q = 1;
    reg [3:0] d_drive = 0, d_q = 4'hf;
    assign cmd = (present && c_drive) ? c_q : 1'bz;
    assign dat[0] = (present && d_drive[0]) ? d_q[0] : 1'bz;
    assign dat[1] = (present && d_drive[1]) ? d_q[1] : 1'bz;
    assign dat[2] = (present && d_drive[2]) ? d_q[2] : 1'bz;
    assign dat[3] = (present && d_drive[3]) ? d_q[3] : 1'bz;

    reg [47:0]  sh = {48{1'b1}};
    reg [135:0] resp = 0;
    integer nbits = 0, rlen = 0, rpos = 0, gap = 0, tries = 0, cmds = 0, crc_errors = 0, bad_cmds = 0;
    integer rd_blocks = 0, wr_blocks = 0, wr_crc_bad = 0;
    reg rx = 0, app = 0, spi = 0, wide = 0, hs = 0, hs_next = 0, sel = 0, old = 0, lock = 0, up = 0;
    wire [15:0]  rca = 16'haaaa;
    wire [119:0] cid = {8'h03, "SD", "SIMSD", 8'h10, 32'h12345678, 4'h0, 12'h16b};
    // CSD version 2: 25 MHz, classes 5b5, 512-byte blocks, C_SIZE 15159 ((15159 + 1) x 512 kB = 7.4 GB)
    wire [119:0] csd = {8'h40, 8'h0e, 8'h00, 8'h32, 12'h5b5, 4'h9, 4'h0, 6'h00, 22'd15159, 1'b0, 1'b1, 7'h7f, 7'h00,
                        1'b0, 2'b00, 3'b010, 4'h9, 1'b0, 5'h00, 8'h00};
    // an old card's CSD, version 1: 1024-byte blocks, C_SIZE 3771, multiplier 7 (3772 x 512 x 1024 bytes = 2.0 GB)
    wire [119:0] csd1 = {2'b00, 6'h00, 8'h26, 8'h00, 8'h32, 12'h5b5, 4'ha, 4'b1000, 2'b00, 12'd3771, 12'hfff, 3'd7, 1'b1, 7'h7f, 7'h00,
                         1'b0, 2'b00, 3'b100, 4'ha, 1'b0, 5'h00, 8'h00};
    wire [31:0] ocr = old ? 32'h80ff8000 : 32'hc0ff8000;
    // what goes out on the data lines: one entry an edge
    reg [3:0] dq [0:4400];
    integer dlen = 0, dpos = 0, dgap = 0;
    reg [3:0] dmask = 4'h1;
    reg [7:0] blk [0:511], wtmp [0:511], wmem [0:64*512-1];     // the last blocks written, by their number modulo 64
    reg [31:0] w_lba [0:63], wr_lba = 0;
    integer    wi; initial for (wi = 0; wi < 64; wi = wi + 1) w_lba[wi] = 32'hffffffff;
    // many blocks to a command
    reg        multi = 0;
    integer    stall_n = 0, bad_n = 0, hang_n = 0, late = 0, m_blocks = 0, m_rude = 0, m_this = 0;
    real       stall_us = 0.0, m_longest = 0.0, m_t0 = 0.0;
    reg        hold = 0;                                    // a long busy: DAT0 low until `hold` goes
    reg [15:0] qc0, qc1, qc2, qc3, wg0, wg1, wg2, wg3;
    integer wr_state = 0, wr_n = 0;
    reg [3:0] whi;
    reg [7:0] wsh;
    wire dbusy = dlen != 0 || wr_state != 0;                // a block is on the data lines, or one is awaited

    function [6:0] crc7(input [119:0] d, input integer n); integer j; reg [6:0] c; reg x; begin
        c = 0;
        for (j = n - 1; j >= 0; j = j - 1) begin x = d[j] ^ c[6]; c = {c[5:0], 1'b0}; if (x) c = c ^ 7'h09; end
        crc7 = c;
    end endfunction
    function [15:0] crc16n(input [15:0] c, input d); reg x; begin
        x = d ^ c[15]; crc16n = {c[14:0], 1'b0} ^ (x ? 16'h1021 : 16'h0000);
    end endfunction
    function [7:0] mbr(input integer k); begin              // one FAT32 partition from block 8192, and 55 aa
        case (k)
        450: mbr = 8'h0c;  455: mbr = 8'h20;  459: mbr = 8'he0;  460: mbr = 8'hec;  510: mbr = 8'h55;  511: mbr = 8'haa;
        default: mbr = 8'h00;
        endcase
    end endfunction
    task answer48(input [39:0] body, input has_crc); begin
        resp = 0; resp[47:0] = {body, has_crc ? crc7({80'b0, body}, 40) : 7'h7f, 1'b1}; rlen = 48; rpos = 0; gap = 4;
    end endtask
    task answer136(input [119:0] body); begin
        resp = {2'b00, 6'h3f, body, crc7(body, 120), 1'b1}; rlen = 136; rpos = 0; gap = 4;
    end endtask
    // kind 0: a block of the card; 1: the SCR (SD 3.0, one and four data lines); 2: the switch status
    task load(input integer kind, input [31:0] a); integer k; begin
        for (k = 0; k < 512; k = k + 1) case (kind)
            0: blk[k] = (a == w_lba[a[5:0]]) ? wmem[{a[5:0], k[8:0]}] : (a == 0) ? mbr(k) : (a * 7 + k * 13 + (k >> 8) * 5);
            1: blk[k] = (k == 0) ? (old ? 8'h00 : 8'h02) : (k == 1) ? (old ? 8'ha5 : 8'h35) : (k == 2 && !old) ? 8'h80 : 8'h00;
            default: blk[k] = (k == 1) ? 8'h64 : (k == 2 || k == 4 || k == 6 || k == 8 || k == 10 || k == 12) ? 8'h80 :
                              (k == 3 || k == 5 || k == 7 || k == 9 || k == 11) ? 8'h01 : (k == 13) ? 8'h03 :
                              (k == 16) ? (a[3:0] == 4'h1 ? 8'h01 : 8'h00) : 8'h00;
        endcase
    end endtask
    task queue(input integer nbytes, input integer g); integer k, j, n; reg [7:0] b; reg [3:0] nb; begin
        n = 0; qc0 = 0; qc1 = 0; qc2 = 0; qc3 = 0;
        dq[n] = wide ? 4'h0 : 4'he; n = n + 1;              // the start bit
        for (k = 0; k < nbytes; k = k + 1) begin
            b = blk[k];
            if (wide) begin
                for (j = 1; j >= 0; j = j - 1) begin
                    nb = j ? b[7:4] : b[3:0]; dq[n] = nb; n = n + 1;
                    qc0 = crc16n(qc0, nb[0]); qc1 = crc16n(qc1, nb[1]); qc2 = crc16n(qc2, nb[2]); qc3 = crc16n(qc3, nb[3]);
                end
            end else for (j = 7; j >= 0; j = j - 1) begin dq[n] = {3'b111, b[j]}; n = n + 1; qc0 = crc16n(qc0, b[j]); end
        end
        for (k = 15; k >= 0; k = k - 1) begin dq[n] = wide ? {qc3[k], qc2[k], qc1[k], qc0[k]} : {3'b111, qc0[k]}; n = n + 1; end
        dq[n] = 4'hf; n = n + 1;                            // the end bit
        dlen = n; dpos = 0; dgap = g; dmask = wide ? 4'hf : 4'h1;
    end endtask
    task queue_low(input integer first, input [2:0] token, input integer n_busy, input integer g); integer n, k; begin
        n = 0;                                              // DAT0 alone: a write's verdict if `first`, then busy, then high
        if (first) begin
            dq[n] = 4'he; n = n + 1;
            for (k = 2; k >= 0; k = k - 1) begin dq[n] = {3'b111, token[k]}; n = n + 1; end
            dq[n] = 4'hf; n = n + 1;
        end
        for (k = 0; k < late && first && multi; k = k + 1) begin dq[n] = 4'hf; n = n + 1; end
        for (k = 0; k < n_busy; k = k + 1) begin dq[n] = 4'he; n = n + 1; end
        dq[n] = 4'hf; n = n + 1;
        dlen = n; dpos = 0; dgap = g; dmask = 4'h1;
    end endtask
    task decode; reg [5:0] c; reg [31:0] arg; begin
        c = sh[45:40]; arg = sh[39:8];
        if (!sh[46] || !sh[0] || crc7({80'b0, sh[47:8]}, 40) != sh[7:1]) crc_errors = crc_errors + 1;
        else begin
            cmds = cmds + 1;
            if (app && c == 41) begin
                tries = tries + 1;
                answer48({2'b00, 6'h3f, (tries >= 3 ? ocr : 32'h00ff8000)}, 1'b0);
            end else if (app && c == 6) begin
                wide = arg[1:0] == 2'b10; answer48({2'b00, 6'd6, 32'h00000920}, 1'b1);
            end else if (app && c == 51) begin
                answer48({2'b00, 6'd51, 32'h00000920}, 1'b1); load(1, 0); queue(8, 60);
            end else case (c)
                0:  begin tries = 0; wide = 0; hs = 0; hs_next = 0; sel = 0; if (dat[3] === 1'b0 && !(lock && up)) spi = 1; end
                8:  if (!old) answer48({2'b00, 6'd8, 20'b0, arg[11:0]}, 1'b1);
                55: answer48({2'b00, 6'd55, 32'h00000120}, 1'b1);
                2:  begin up = 1; answer136(cid); end
                3:  answer48({2'b00, 6'd3, rca, 16'h0500}, 1'b1);
                9:  if (arg[31:16] == rca) answer136(old ? csd1 : csd);
                7:  if (arg[31:16] == rca) begin sel = 1; answer48({2'b00, 6'd7, 32'h00000700}, 1'b1); queue_low(0, 3'b000, 72, 2); end
                    else sel = 0;
                13: if (arg[31:16] == rca) answer48({2'b00, 6'd13, 32'h00000900}, 1'b1);
                16: answer48({2'b00, 6'd16, 32'h00000900}, 1'b1);
                6:  if (sel && !old) begin
                        answer48({2'b00, 6'd6, 32'h00000900}, 1'b1); load(2, arg); queue(64, 60);
                        if (arg[31] && arg[3:0] == 4'h1) hs_next = 1;
                    end
                17: if (sel) begin
                        if (old) arg = arg >> 9;            // byte addresses
                        answer48({2'b00, 6'd17, 32'h00000900}, 1'b1); load(0, arg); queue(512, arg[0] ? 200 : 10);
                        rd_blocks = rd_blocks + 1;
                    end
                25: if (sel) begin answer48({2'b00, 6'd25, 32'h00000900}, 1'b1); wr_lba = old ? arg >> 9 : arg; wr_state = 1; multi = 1; end
                12: if (sel) begin answer48({2'b00, 6'd12, 32'h00000c00}, 1'b1); wr_state = 0; if (multi) queue_low(0, 3'b000, 300, 2); multi = 0; end
                24: if (sel) begin answer48({2'b00, 6'd24, 32'h00000900}, 1'b1); wr_lba = old ? arg >> 9 : arg; wr_state = 1; end
                default: bad_cmds = bad_cmds + 1;
            endcase
            app = (c == 55);
        end
    end endtask
    always @(negedge present) begin
        spi = 0; wide = 0; hs = 0; hs_next = 0; sel = 0; app = 0; rx = 0; rlen = 0; dlen = 0; wr_state = 0; tries = 0; up = 0; multi = 0; hold = 0;
        c_drive = 0; d_drive = 0;
    end
    always @(posedge clk) if (present && !spi && !c_drive && rlen == 0) begin
        if (!rx) begin
            if (cmd === 1'b0) begin rx = 1; sh = {48{1'b0}}; nbits = 1; end
        end else begin
            sh = {sh[46:0], cmd === 1'b1}; nbits = nbits + 1;
            if (nbits == 48) begin rx = 0; decode; end
        end
    end
    // a block the host writes
    always @(posedge clk) if (present && wr_state != 0) case (wr_state)
        1: if (rlen == 0 && dat[0] === 1'b0) begin wr_state = 2; wr_n = 0; qc0 = 0; qc1 = 0; qc2 = 0; qc3 = 0; end
        2: begin
            qc0 = crc16n(qc0, dat[0] === 1'b1);
            if (wide) begin
                qc1 = crc16n(qc1, dat[1] === 1'b1); qc2 = crc16n(qc2, dat[2] === 1'b1); qc3 = crc16n(qc3, dat[3] === 1'b1);
                if (wr_n % 2 == 0) whi = dat; else wtmp[wr_n / 2] = {whi, dat};
                wr_n = wr_n + 1;
                if (wr_n == 1024) begin wr_state = 3; wr_n = 0; end
            end else begin
                wsh = {wsh[6:0], dat[0] === 1'b1};
                if (wr_n % 8 == 7) wtmp[wr_n / 8] = wsh;
                wr_n = wr_n + 1;
                if (wr_n == 4096) begin wr_state = 3; wr_n = 0; end
            end
        end
        3: begin
            wg0 = {wg0[14:0], dat[0] === 1'b1}; wg1 = {wg1[14:0], dat[1] === 1'b1};
            wg2 = {wg2[14:0], dat[2] === 1'b1}; wg3 = {wg3[14:0], dat[3] === 1'b1};
            wr_n = wr_n + 1;
            if (wr_n == 16) wr_state = 4;
        end
        4: begin : verdict                                  // the end bit: the verdict two clocks on, then busy
            integer k; reg ok;
            ok = wg0 == qc0 && (!wide || (wg1 == qc1 && wg2 == qc2 && wg3 == qc3));
            if (multi) begin m_this = m_blocks + 1; if (m_this == bad_n) ok = 0; end
            if (ok) begin
                for (k = 0; k < 512; k = k + 1) wmem[{wr_lba[5:0], k[8:0]}] = wtmp[k];
                w_lba[wr_lba[5:0]] = wr_lba; wr_blocks = wr_blocks + 1;
                if (multi) begin m_blocks = m_blocks + 1; wr_lba = wr_lba + 1; end
            end else wr_crc_bad = wr_crc_bad + 1;
            if (multi && ok && m_this == hang_n) hold = 1;
            else if (multi && ok && stall_n != 0 && m_this % stall_n == 0) begin hold = 1; hold <= #(stall_us * 1000.0) 1'b0; end
            wr_state = multi ? 5 : 0;
            queue_low(1, ok ? 3'b010 : 3'b101, 40, 2);
        end
        5: begin                                            // busy; then, a clock or two later, the next block may come
            if (dat[1] === 1'b0 && wide) m_rude = m_rude + 1;
            if (dlen == 0) begin
                if ($realtime - m_t0 > m_longest) m_longest = $realtime - m_t0;
                wr_state = 6; wr_n = 0;
            end
        end
        6: begin
            if (dat[0] === 1'b0) m_rude = m_rude + 1;       // Nwr: two clocks at least between busy and the next start bit
            wr_n = wr_n + 1; if (wr_n == 2) begin wr_state = 1; wr_n = 0; end
        end
        default: wr_state = 0;
    endcase
    // what the card drives: the response on CMD, a block (or busy) on the data lines
    wire oedge = hs ? clk : ~clk;
    always @(posedge oedge) if (present) begin
        if (rlen != 0) begin
            if (gap > 0) gap = gap - 1;
            else if (rpos < rlen) begin c_drive <= #(t_out) 1'b1; c_q <= #(t_hold) $random; c_q <= #(t_out) resp[rlen - 1 - rpos]; rpos = rpos + 1; end
            else begin c_drive <= #(t_out) 1'b0; rlen = 0; end
        end
        if (dlen != 0) begin
            if (dgap > 0) dgap = dgap - 1;
            else if (hold && dpos == dlen - 1) begin end    // the busy goes on
            else if (dpos < dlen) begin if (dpos == 5 + late) m_t0 = $realtime; d_drive <= #(t_out) dmask; d_q <= #(t_hold) $random; d_q <= #(t_out) dq[dpos]; dpos = dpos + 1; end
            else begin
                d_drive <= #(t_out) 4'h0; dlen = 0;
                if (hs_next) begin hs = 1; hs_next = 0; end
            end
        end
    end
endmodule
