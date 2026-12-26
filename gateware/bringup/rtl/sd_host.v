// A host for an SD card in native SD mode: one command at a time, with its response and one block of data.
// Written 2026-12-24 for rtl/sdprobe.v (the microSD socket J504 of ECP5-2ADC-2DAC rev A); it uses nothing of that
// design and can be lifted out.  host/sdprobe.py (`Probe.card`) brings a card up through it.
//
//   * the card's clock is this module's clock divided: `div` is its half period in cycles, less one (at 100 MHz:
//     124 = 400 kHz for the card's start, 1 = 25 MHz, 0 = 50 MHz); it runs for as long as `en` is high;
//   * a command (`go`): 48 bits on CMD with their CRC-7, changed on CLK's falling edges; then no response, 48 bits
//     or 136 bits, its CRC-7 checked (a response without one, R3, reads "wrong": the caller knows which those are);
//   * with it, one block of `blen` bytes read (the card may start it while its response is still coming) or
//     written, on DAT0 alone or on all four lines (`wide`), with a CRC-16 on every line: a read reports the lines
//     whose CRC is wrong one by one, which is how a data line that does not reach the card shows; a write sends
//     the block two clocks after the response, then takes the card's three-bit verdict and waits while DAT0 is low;
//   * many blocks written by one command (`dmode` 3, for CMD25; 2026-12-25): after each block's verdict and busy
//     `blk_done` pulses and `busy_len` holds how long the card held DAT0 low, in cycles; then, if `more` is high, the next
//     block goes out as soon as `blk_ok` allows it (the data may not be there yet; CLK keeps running).  A verdict that is
//     not 010 ends it.  The caller sends CMD12 afterwards.  A card may be slow to pull DAT0 low, so at least eight
//     clocks pass after the verdict before a high DAT0 counts: that is the shortest `busy_len`;
//   * `rbusy`: after the response, wait while the card holds DAT0 low (R1b: CMD7, CMD12);
//   * `phase`: when the lines are read, in cycles after the one in which CLK rises at the pin.  A card in default
//     speed changes its lines up to 14 ns after CLK falls, one in high speed up to 14 ns after it rises; the
//     caller scans `phase` and keeps what reads clean.
//
// Timing, as the top must wire it: clk_o, cmd_o/cmd_oe and dat_o/dat_oe each go through ONE more register to the
// pins, and cmd_i/dat_i are the pins through TWO registers.  The lines are then read `phase` cycles after CLK's
// rising edge leaves the last register (less the pads' own delays).  What this module itself drives is masked
// out of what it reads cycle by cycle, so the sampling point may lie later than a whole clock.
// After everything a command asked for is done, `busy` stays high for eight more clocks (the gap a card wants
// before the next command).  A wait for the card ends after 2^TMO_BITS cycles (`dat_tmo`), four times that if
// `patient` was high at `go` (2.7 s at 100 MHz); no response within 255 clocks sets `cmd_tmo`.
`default_nettype none

module sd_host #(parameter TMO_BITS = 26) (
    input  wire         clk,
    input  wire         en,
    input  wire [7:0]   div,
    input  wire [2:0]   phase,
    input  wire         wide,
    input  wire [9:0]   blen,            // bytes in a block: 1 to 512
    input  wire         go,              // one cycle: start the command below (ignored while busy)
    input  wire [5:0]   index,
    input  wire [31:0]  arg,
    input  wire [1:0]   rtype,           // 0 no response, 1 48 bits, 2 136 bits
    input  wire         rbusy,           // wait while DAT0 is low after the response
    input  wire [1:0]   dmode,           // 0 no data, 1 read a block, 2 write a block, 3 write blocks while `more`
    input  wire         patient,         // wait four times as long for the card
    input  wire         more,            // dmode 3: another block follows the one now ending (looked at as its busy ends)
    input  wire         blk_ok,          // dmode 3: the next block may go out
    output reg          blk_done = 0,    // dmode 3: one cycle, a block's busy has ended (wr_status and busy_len are its own)
    output reg [TMO_BITS+1:0] busy_len = 0,   // cycles the card was last busy
    output wire         busy,
    output reg          cmd_tmo = 0,     // no response
    output reg          cmd_crc_bad = 0, // the response's CRC-7 is wrong
    output reg          dat_tmo = 0,     // the card never started its data, or never let DAT0 go
    output reg  [3:0]   dat_crc_bad = 0, // a read: the CRC-16 is wrong on DAT0..DAT3
    output reg          dat_end_bad = 0, // the end bit of the data (or of the write's verdict) is not 1
    output reg  [2:0]   wr_status = 0,   // a write: the card's verdict, 010 taken, 101 its CRC wrong, 110 write error
    output reg  [135:0] resp = 0,        // the response as it came, the last bit in bit 0
    // a read's bytes, as they come
    output reg          rb_we = 0,
    output reg  [8:0]   rb_addr = 0,
    output reg  [7:0]   rb_data = 0,
    // a write's bytes: wb_data is the byte at wb_addr, at most three cycles after wb_addr changes (the next byte is
    // asked for four cycles before it is used, at the fastest clock)
    output wire [8:0]   wb_addr,
    input  wire [7:0]   wb_data,
    // the lines
    output reg          clk_o = 0,
    output reg          cmd_o = 1,
    output reg          cmd_oe = 0,
    output reg  [3:0]   dat_o = 4'hf,
    output reg  [3:0]   dat_oe = 4'h0,
    input  wire         cmd_i,
    input  wire [3:0]   dat_i
);
    function [6:0] crc7n(input [6:0] c, input d); reg x; begin
        x = d ^ c[6]; crc7n = {c[5:0], 1'b0} ^ (x ? 7'h09 : 7'h00);
    end endfunction
    function [15:0] crc16n(input [15:0] c, input d); reg x; begin
        x = d ^ c[15]; crc16n = {c[14:0], 1'b0} ^ (x ? 16'h1021 : 16'h0000);
    end endfunction

    // ---- the card's clock, and the two moments everything else moves at ---------------------------------------
    reg  [7:0] cnt = 0;
    reg        tick = 0;                                    // cnt >= div, worked out a cycle ahead
    always @(posedge clk) tick <= (!en || tick) ? div == 0 : {1'b0, cnt} + 9'd1 >= {1'b0, div};
    wire       rise = en && tick && !clk_o;                 // CLK goes high after this cycle
    wire       fall = en && tick &&  clk_o;                 // CLK goes low after this cycle: the host's lines change with it
    always @(posedge clk) begin
        if (!en) begin cnt <= 0; clk_o <= 1'b0; end
        else if (tick) begin cnt <= 0; clk_o <= ~clk_o; end
        else cnt <= cnt + 1'b1;
    end
    // `rise` in cycle c: clk_o is high in c+1, the pin from c+2; the pin as it was at the start of cycle c+2+phase
    // is in cmd_i/dat_i during cycle c+3+phase.
    reg  [9:0] sr = 0;
    always @(posedge clk) sr <= {sr[8:0], rise};
    wire       samp = sr[4'd2 + {1'b0, phase}];
    // what cmd_i/dat_i show in a cycle is the pin of three cycles before: was the host driving it then?
    reg  [2:0] cmd_oe_d = 0, dat_oe_d = 0;
    always @(posedge clk) begin cmd_oe_d <= {cmd_oe_d[1:0], cmd_oe}; dat_oe_d <= {dat_oe_d[1:0], dat_oe[0]}; end
    wire       cmd_own = cmd_oe | (|cmd_oe_d);
    wire       dat_own = dat_oe[0] | (|dat_oe_d);

    // ---- one command ------------------------------------------------------------------------------------------
    reg        run = 0, pend = 0;
    reg  [1:0] q_rtype = 0, q_dmode = 0;
    reg        q_rbusy = 0, q_patient = 0;
    wire       multi = q_dmode == 2'd3;
    reg  [5:0] tj = 0;                                      // the bit of the command that goes out next
    reg [38:0] tsh = 0;
    reg  [6:0] tcrc = 0, rcrc = 0;
    localparam C_IDLE = 3'd0, C_TX = 3'd1, C_WAIT = 3'd2, C_RESP = 3'd3, C_DONE = 3'd4;
    reg  [2:0] cs = C_IDLE;
    reg  [7:0] cn = 0;
    wire       r136 = q_rtype == 2'd2;
    wire [7:0] rlast = r136 ? 8'd135 : 8'd47;

    localparam D_IDLE = 4'd0, D_RWAIT = 4'd1, D_RDATA = 4'd2, D_RCRC = 4'd3, D_REND = 4'd4,
               D_WGAP = 4'd5, D_WDATA = 4'd6, D_WCRC = 4'd7, D_WEND = 4'd8, D_WREL = 4'd9,
               D_SWAIT = 4'd10, D_STAT = 4'd11, D_BUSY = 4'd12, D_DONE = 4'd13, D_HOLD = 4'd14;
    reg  [3:0] ds = D_IDLE;
    reg  [9:0] bcnt = 0;                                    // bytes of the block done (a write: begun)
    reg  [2:0] bitn = 0;                                    // the bit within the byte (four lines: bit 0 is the nibble)
    reg  [7:0] dsh = 0;
    reg  [4:0] dn = 0;
    reg  [3:0] stsh = 0;
    reg [15:0] c0 = 0, c1 = 0, c2 = 0, c3 = 0;
    reg [TMO_BITS+1:0] tmo = 0;
    reg  [3:0] tail = 0;
    assign busy = run;
    assign wb_addr = bcnt[8:0];
    wire [3:0] wnib = bitn[0] ? dsh[3:0] : wb_data[7:4];    // a write's next nibble, or bit
    wire       wbit = (bitn == 3'd0) ? wb_data[7] : dsh[7];
    wire       dwait = ds == D_RWAIT || ds == D_SWAIT || ds == D_BUSY;
    wire [9:0] bnext = bcnt + 1'b1;

    always @(posedge clk) begin
        rb_we <= 1'b0; blk_done <= 1'b0;
        if (!en) begin
            run <= 1'b0; pend <= 1'b0; cs <= C_IDLE; ds <= D_IDLE; tail <= 0;
            cmd_oe <= 1'b0; cmd_o <= 1'b1; dat_oe <= 4'h0; dat_o <= 4'hf;
        end else begin
            if (go && !run) begin
                run <= 1'b1; pend <= 1'b1;
                q_rtype <= rtype; q_rbusy <= rbusy; q_dmode <= dmode; q_patient <= patient;
                tsh <= {1'b1, index, arg};
                cmd_tmo <= 1'b0; cmd_crc_bad <= 1'b0; dat_tmo <= 1'b0; dat_crc_bad <= 4'h0; dat_end_bad <= 1'b0;
                wr_status <= 3'b000; resp <= 136'b0; bcnt <= 0;
            end

            // ---- CLK falls: the host's lines change ------------------------------------------------------------
            if (fall) begin
                if (pend) begin                             // the start bit
                    pend <= 1'b0; cs <= C_TX; ds <= D_IDLE; tj <= 6'd1; tcrc <= 0;
                    cmd_oe <= 1'b1; cmd_o <= 1'b0;
                end else if (cs == C_TX) begin
                    tj <= tj + 1'b1;
                    if (tj <= 6'd39) begin cmd_o <= tsh[38]; tsh <= {tsh[37:0], 1'b0}; tcrc <= crc7n(tcrc, tsh[38]); end
                    else if (tj <= 6'd46) begin cmd_o <= tcrc[6]; tcrc <= {tcrc[5:0], 1'b0}; end
                    else if (tj == 6'd47) cmd_o <= 1'b1;    // the end bit
                    else begin                              // CMD let go, high
                        cmd_oe <= 1'b0; cn <= 0;
                        cs <= (q_rtype == 2'd0) ? C_DONE : C_WAIT;
                        if (q_dmode == 2'd1) begin ds <= D_RWAIT; tmo <= 0; end
                    end
                end
                case (ds)                                   // a write's block
                D_HOLD: if (blk_ok) begin ds <= D_WGAP; dn <= 0; end
                D_WGAP: begin
                    dn <= dn + 1'b1;
                    if (dn == 5'd3) begin                   // the start bit
                        ds <= D_WDATA; bitn <= 0; c0 <= 0; c1 <= 0; c2 <= 0; c3 <= 0;
                        dat_oe <= wide ? 4'hf : 4'h1; dat_o <= wide ? 4'h0 : 4'he;
                    end
                end
                D_WDATA: if (wide) begin
                    dat_o <= wnib;
                    c0 <= crc16n(c0, wnib[0]); c1 <= crc16n(c1, wnib[1]); c2 <= crc16n(c2, wnib[2]); c3 <= crc16n(c3, wnib[3]);
                    bitn[0] <= ~bitn[0];
                    if (!bitn[0]) begin dsh[3:0] <= wb_data[3:0]; bcnt <= bnext; end
                    else if (bcnt == blen) begin ds <= D_WCRC; dn <= 0; end
                end else begin
                    dat_o <= {3'b111, wbit};
                    c0 <= crc16n(c0, wbit);
                    bitn <= bitn + 1'b1;
                    dsh <= (bitn == 3'd0) ? {wb_data[6:0], 1'b0} : {dsh[6:0], 1'b0};
                    if (bitn == 3'd0) bcnt <= bnext;
                    if (bitn == 3'd7 && bcnt == blen) begin ds <= D_WCRC; dn <= 0; end
                end
                D_WCRC: begin
                    dat_o <= wide ? {c3[15], c2[15], c1[15], c0[15]} : {3'b111, c0[15]};
                    c0 <= {c0[14:0], 1'b0}; c1 <= {c1[14:0], 1'b0}; c2 <= {c2[14:0], 1'b0}; c3 <= {c3[14:0], 1'b0};
                    dn <= dn + 1'b1;
                    if (dn == 5'd15) ds <= D_WEND;
                end
                D_WEND: begin dat_o <= 4'hf; ds <= D_WREL; end                    // the end bit
                D_WREL: begin dat_oe <= 4'h0; ds <= D_SWAIT; tmo <= 0; end        // let go: the card's verdict comes on DAT0
                default: ;
                endcase
            end

            // ---- the lines are read ------------------------------------------------------------------------------
            if (samp) begin
                case (cs)
                C_WAIT:
                    if (!cmd_own && !cmd_i) begin cs <= C_RESP; cn <= 8'd1; rcrc <= 0; resp <= {resp[134:0], 1'b0}; end
                    else if (cn == 8'd255) begin
                        cmd_tmo <= 1'b1; cs <= C_DONE;
                        if (ds == D_RWAIT) ds <= D_DONE;
                    end else cn <= cn + 1'b1;
                C_RESP: begin
                    resp <= {resp[134:0], cmd_i};
                    if (cn == rlast) begin                  // the end bit
                        cmd_crc_bad <= rcrc != 7'h00; cs <= C_DONE;
                        if (q_dmode[1]) begin ds <= multi ? D_HOLD : D_WGAP; dn <= 0; end
                        else if (q_rbusy && q_dmode == 2'd0) begin ds <= D_BUSY; tmo <= 0; end
                    end else begin
                        cn <= cn + 1'b1;
                        if (!r136 || cn >= 8'd8) rcrc <= crc7n(rcrc, cmd_i);   // 136 bits: the CRC covers the last 128
                    end
                end
                default: ;
                endcase

                case (ds)
                D_RWAIT: if (!dat_own && !dat_i[0]) begin   // the start bit of a read's block
                    ds <= D_RDATA; bcnt <= 0; bitn <= 0; c0 <= 0; c1 <= 0; c2 <= 0; c3 <= 0;
                end
                D_RDATA: begin
                    c0 <= crc16n(c0, dat_i[0]); c1 <= crc16n(c1, dat_i[1]); c2 <= crc16n(c2, dat_i[2]); c3 <= crc16n(c3, dat_i[3]);
                    if (wide) begin
                        dsh <= {dsh[3:0], dat_i};
                        bitn[0] <= ~bitn[0];
                    end else begin
                        dsh <= {dsh[6:0], dat_i[0]};
                        bitn <= bitn + 1'b1;
                    end
                    if (wide ? bitn[0] : bitn == 3'd7) begin
                        rb_we <= 1'b1; rb_addr <= bcnt[8:0]; rb_data <= wide ? {dsh[3:0], dat_i} : {dsh[6:0], dat_i[0]};
                        bcnt <= bnext;
                        if (bnext == blen) begin ds <= D_RCRC; dn <= 0; end
                    end
                end
                D_RCRC: begin
                    c0 <= crc16n(c0, dat_i[0]); c1 <= crc16n(c1, dat_i[1]); c2 <= crc16n(c2, dat_i[2]); c3 <= crc16n(c3, dat_i[3]);
                    dn <= dn + 1'b1;
                    if (dn == 5'd15) ds <= D_REND;
                end
                D_REND: begin
                    dat_end_bad <= wide ? dat_i != 4'hf : !dat_i[0];
                    dat_crc_bad <= {c3 != 16'h0, c2 != 16'h0, c1 != 16'h0, c0 != 16'h0} & (wide ? 4'hf : 4'h1);
                    ds <= D_DONE;
                end
                D_SWAIT: if (!dat_own && !dat_i[0]) begin ds <= D_STAT; dn <= 0; end
                D_STAT: begin                               // three bits and an end bit
                    stsh <= {stsh[2:0], dat_i[0]};
                    dn <= dn + 1'b1;
                    if (dn == 5'd3) begin wr_status <= stsh[2:0]; dat_end_bad <= !dat_i[0]; ds <= D_BUSY; tmo <= 0; dn <= 0; end
                end
                D_BUSY: if (dat_i[0] && (!multi || dn == 5'd8)) begin
                    busy_len <= tmo;
                    ds <= D_DONE;
                    if (multi) begin
                        blk_done <= 1'b1; bcnt <= 0;
                        if (more && wr_status == 3'b010 && !dat_end_bad) ds <= D_HOLD;
                    end
                end else if (dn != 5'd8) dn <= dn + 1'b1;
                default: ;
                endcase
            end

            // ---- a wait for the card that never ends --------------------------------------------------------------
            if (dwait) begin
                tmo <= tmo + 1'b1;
                if (&tmo[TMO_BITS-1:0] && (!q_patient || &tmo[TMO_BITS+1:TMO_BITS])) begin dat_tmo <= 1'b1; ds <= D_DONE; end
            end

            // ---- all done: eight more clocks ----------------------------------------------------------------------
            if (run && !pend && cs == C_DONE && (ds == D_IDLE || ds == D_DONE)) begin
                if (rise) begin
                    tail <= tail + 1'b1;
                    if (tail == 4'd8) begin run <= 1'b0; tail <= 0; end
                end
            end else tail <= 0;
        end
    end
endmodule
`default_nettype wire
