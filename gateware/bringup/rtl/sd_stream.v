// A recorder's writing, tried on a real card: `count` blocks written one after another through rtl/sd_host.v, the data
// arriving at a steady rate as from a recorder's ring, and every pause of the card measured.  Written 2026-12-25 for
// rtl/sdprobe.v; DroneChirp-ECP5 wants to know whether a microSD card keeps up with 6.25 or 12.5 MB/s and an 8 MB ring.
//
//   * a block's worth of data arrives every `period` cycles (8192: 6.25 MB/s at 100 MHz, 4096: 12.5 MB/s; 0: always
//     there, as fast as the card goes) from the start until `count` have come.  `level` is what has arrived and not been
//     taken by the card, in blocks; `max_level` its peak: the ring a recorder would have needed (8 MB is 16384 blocks);
//   * the blocks go out with CMD25, `chunk` blocks to a command (0: all in one), each command ended by CMD12.  A
//     command starts when all its data has arrived (chunk 0: when its first block has), and waits inside for data it is
//     ahead of;
//   * a pause is the time the card holds DAT0 low: after a block (kind 0) or after CMD12 (kind 1), in cycles.  Every one
//     goes into a histogram (four steps to an octave: bucket {the top bit's position, the next two bits}), the longest of
//     each kind is kept, and the first 1024 of `thresh` cycles or more are logged with the block they came after;
//   * what is written tells its own place: word w of block b is a hash of both, so any block read back later can be checked;
//   * it stops at the first thing wrong, sends CMD12 all the same, and says what it was (`why`): 1 CMD25 without a good
//     response, 2 a verdict that is not 010 (in `why_v`), 3 the card never let DAT0 go (or gave no verdict), 4 CMD12 without a
//     good response, 5 CMD12's status has an error bit.  `status` is the card's status in the last response.
`default_nettype none

module sd_stream (
    input  wire        clk,
    input  wire        go,                                  // one cycle: start (ignored while it runs)
    input  wire        stop,                                // end after the block now going out
    input  wire [31:0] first, count, chunk, period, thresh,
    output reg         run = 0,
    output reg         done = 0,
    output reg  [2:0]  why = 0,
    output reg  [2:0]  why_v = 0,
    output reg  [31:0] status = 0,
    output reg  [31:0] written = 0,
    output reg  [31:0] level = 0,
    output reg  [31:0] max_level = 0,
    output reg  [31:0] ticks = 0,                           // how long it has run, in 128 cycles
    output reg  [31:0] max_blk = 0,
    output reg  [31:0] max_blk_at = 0,
    output reg  [31:0] max_stop = 0,
    output reg  [31:0] max_stop_at = 0,
    output reg  [31:0] n_over = 0,
    output reg  [31:0] n_cmds = 0,
    // the histogram (sel[6:0]) and the log (sel): valid three cycles after sel
    input  wire [9:0]  sel,
    output reg  [31:0] hist_q = 0,
    output reg  [31:0] log_at_q = 0,
    output reg  [31:0] log_len_q = 0,
    // the host
    output reg         h_go = 0,
    output reg  [5:0]  h_index = 0,
    output reg  [31:0] h_arg = 0,
    output reg         h_rbusy = 0,
    output reg  [1:0]  h_dmode = 0,
    input  wire        h_busy, h_cmd_tmo, h_cmd_crc, h_dat_tmo, h_end_bad,
    input  wire [2:0]  h_wstat,
    input  wire [31:0] h_status,                            // a 48-bit response's value
    input  wire        h_blk_done,
    input  wire [31:0] h_busy_len,
    output wire        h_more, h_blk_ok,
    // the data: the byte at wb_addr of the block now going out, two cycles after wb_addr
    input  wire [8:0]  wb_addr,
    output reg  [7:0]  wb_data = 0
);
    localparam [31:0] R1_ERRORS = 32'hFDF98008;             // the bits of a card's status that are errors
    localparam S_IDLE = 3'd0, S_CLR = 3'd1, S_WAIT = 3'd2, S_CMD = 3'd3, S_BLOCKS = 3'd4, S_STOP = 3'd5, S_BUSY = 3'd6, S_END = 3'd7;
    reg  [2:0]  st = S_IDLE;
    reg  [31:0] lba = 0;                                    // the block now going out, or next
    reg  [31:0] left = 0;                                   // blocks not yet taken
    reg  [31:0] cleft = 0;                                  // of the command now running
    reg  [31:0] arrived = 0, pcnt = 0;
    reg  [6:0]  pre = 0;
    reg         stopping = 0;
    reg  [1:0]  skip = 0;                                   // the host's busy follows its go by a cycle
    reg  [2:0]  fresh = 0;                                  // level is not yet up to date after a block
    reg  [6:0]  clr = 0;
    wire        want_all = period == 0;
    wire [31:0] csize = (chunk == 0 || chunk > left) ? left : chunk;
    reg  [31:0] need = 0;
    reg         ready = 0;
    assign h_more = cleft > 32'd1 && !stopping;
    assign h_blk_ok = (want_all || level != 0 || stopping) && fresh == 0 && !h_blk_done;

    // ---- the pauses: one event at a time (they are hundreds of cycles apart) --------------------------------------
    reg         ev = 0, ev_kind = 0;
    reg  [31:0] ev_len = 0, ev_at = 0;
    reg  [2:0]  es = 0;
    reg  [4:0]  top = 0;
    reg  [31:0] nrm = 0;
    reg  [31:0] hist [0:127];
    reg  [31:0] hq = 0, hq_m = 0, hist_m = 0, log_at_m = 0, log_len_m = 0;     // a block RAM's own output takes 6 ns: a plain register follows it
    reg  [6:0]  ha = 0;
    reg         hw = 0;
    reg  [31:0] hd = 0;
    reg  [31:0] log_at [0:1023], log_len [0:1023];
    reg         lw = 0;
    initial begin : zero integer i; for (i = 0; i < 128; i = i + 1) hist[i] = 0; end
    always @(posedge clk) begin
        hq_m <= hist[ha]; hq <= hq_m;
        if (hw) hist[ha] <= hd;
        hist_m <= hist[sel[6:0]]; hist_q <= hist_m;
        if (lw) begin log_at[n_over[9:0]] <= {ev_kind, ev_at[30:0]}; log_len[n_over[9:0]] <= ev_len; end
        log_at_m <= log_at[sel]; log_len_m <= log_len[sel]; log_at_q <= log_at_m; log_len_q <= log_len_m;
    end
    always @(posedge clk) begin
        hw <= 1'b0; lw <= 1'b0;
        if (lw) n_over <= n_over + 1'b1;
        case (es)
        3'd0: if (ev) begin nrm <= ev_len; top <= 5'd31; es <= 3'd1; end
        3'd1: if (nrm[31] || top == 0) begin ha <= {top, nrm[30:29]}; es <= 3'd2; end        // the top bit is at `top`
              else begin nrm <= {nrm[30:0], 1'b0}; top <= top - 1'b1; end
        3'd2: es <= 3'd3;
        3'd3: es <= 3'd4;
        3'd4: es <= 3'd5;
        3'd5: begin
            hd <= hq + 1'b1; hw <= 1'b1;
            if (!ev_kind) begin if (ev_len > max_blk)  begin max_blk  <= ev_len; max_blk_at  <= ev_at; end end
            else          begin if (ev_len > max_stop) begin max_stop <= ev_len; max_stop_at <= ev_at; end end
            if (ev_len >= thresh) lw <= n_over < 32'd1024;
            if (ev_len >= thresh && n_over >= 32'd1024) n_over <= n_over + 1'b1;
            es <= 3'd0;
        end
        default: es <= 3'd0;
        endcase
        if (st == S_CLR) begin
            ha <= clr; hd <= 0; hw <= 1'b1; es <= 3'd0;
            max_blk <= 0; max_blk_at <= 0; max_stop <= 0; max_stop_at <= 0; n_over <= 0;
        end
    end

    always @(posedge clk) begin
        h_go <= 1'b0; ev <= 1'b0;
        fresh <= {fresh[1:0], h_blk_done};
        skip <= {skip[0], h_go};
        if (stop && run) stopping <= 1'b1;
        need <= (chunk == 0) ? 32'd1 : csize;
        ready <= want_all || level >= need;

        // the data's arrival, and the time
        level <= arrived - written;
        if (level > max_level && !want_all) max_level <= level;
        if (run && st != S_CLR) begin
            pre <= pre + 1'b1;
            if (&pre) ticks <= ticks + 1'b1;
            if (!want_all && arrived != count) begin
                if (pcnt == 0) begin pcnt <= period - 1'b1; arrived <= arrived + 1'b1; end
                else pcnt <= pcnt - 1'b1;
            end
        end

        case (st)
        S_IDLE: if (go && count != 0) begin
            run <= 1'b1; done <= 1'b0; why <= 0; why_v <= 0; status <= 0; stopping <= 1'b0; clr <= 0; st <= S_CLR;
            lba <= first; left <= count; written <= 0; arrived <= 0; pcnt <= period - 1'b1; ticks <= 0; pre <= 0; level <= 0; max_level <= 0; n_cmds <= 0;
        end
        S_CLR: begin max_level <= 0; level <= 0; clr <= clr + 1'b1; if (&clr) st <= S_WAIT; end
        S_WAIT:                                             // the command's data has come; `ready` is two cycles behind
            if (stopping) st <= S_END;
            else if (ready && fresh == 0 && skip == 0 && !h_go) begin
                cleft <= csize; n_cmds <= n_cmds + 1'b1;
                h_index <= 6'd25; h_arg <= lba; h_rbusy <= 1'b0; h_dmode <= 2'd3; h_go <= 1'b1;
                st <= S_CMD;
            end
        S_CMD: st <= S_BLOCKS;
        S_BLOCKS: begin
            if (h_blk_done) begin
                ev <= 1'b1; ev_kind <= 1'b0; ev_len <= h_busy_len; ev_at <= written;
                if (h_wstat == 3'b010 && !h_end_bad) begin
                    written <= written + 1'b1; lba <= lba + 1'b1; left <= left - 1'b1; cleft <= cleft - 1'b1;
                end
            end
            if (skip == 0 && !h_go && !h_busy && !h_blk_done) begin
                status <= h_status;
                if (h_cmd_tmo || h_cmd_crc || (h_status & R1_ERRORS) != 0) begin why <= 3'd1; st <= S_END; end
                else begin
                    if (h_dat_tmo) why <= 3'd3;
                    else if (h_wstat != 3'b010 || h_end_bad) begin why <= 3'd2; why_v <= h_wstat; end
                    st <= S_STOP;
                end
            end
        end
        S_STOP: begin
            h_index <= 6'd12; h_arg <= 0; h_rbusy <= 1'b1; h_dmode <= 2'd0; h_go <= 1'b1;
            st <= S_BUSY;
        end
        S_BUSY: if (skip == 0 && !h_go && !h_busy) begin
            status <= h_status;
            if (why == 0) begin
                if (h_cmd_tmo || h_cmd_crc) why <= 3'd4;
                else if (h_dat_tmo) why <= 3'd3;
                else if ((h_status & R1_ERRORS) != 0) why <= 3'd5;
            end
            if (!h_cmd_tmo && !h_dat_tmo) begin ev <= 1'b1; ev_kind <= 1'b1; ev_len <= h_busy_len; ev_at <= written; end
            skip <= 2'b11;                                  // two cycles for `why`, `need` and `ready` to settle
            st <= (why != 0 || h_cmd_tmo || h_cmd_crc || h_dat_tmo || (h_status & R1_ERRORS) != 0 || left == 0) ? S_END : S_WAIT;
        end
        S_END: if (es == 0 && !ev) begin run <= 1'b0; done <= 1'b1; st <= S_IDLE; end
        endcase
    end

    // ---- the data ---------------------------------------------------------------------------------------------------
    function [31:0] mix(input [31:0] x); reg [31:0] a; begin
        a = x ^ (x << 13); a = a ^ (a >> 17); mix = a ^ (a << 5);
    end endfunction
    reg [31:0] word = 0;
    reg [1:0]  bsel = 0;
    always @(posedge clk) begin
        word <= mix(lba ^ {wb_addr[8:2], 25'd0} ^ 32'h9E3779B9);
        bsel <= wb_addr[1:0];
        wb_data <= bsel == 2'd0 ? word[7:0] : bsel == 2'd1 ? word[15:8] : bsel == 2'd2 ? word[23:16] : word[31:24];
    end
endmodule
`default_nettype wire
