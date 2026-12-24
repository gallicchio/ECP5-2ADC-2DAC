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
// A released line that was low rises after 0.6 R C (the time an RC takes to reach the input's threshold, about
// 1.5 V of 3.3 V): R is the board's 47 k, or 60 k for the pull-up inside the FPGA on CLK; a ball that does not
// reach the board has 4 pF.  The card answers in native SD mode (sd_native_model, below) while DAT3 is high and
// in SPI mode (models2.v's sd_spi_model) while DAT3 is low.
// The UART runs at 100 MHz / UART_DIV (6: 16.7 Mbaud) to keep runs short.
`timescale 1ns/1ps
module tb_sdprobe;
    parameter UART_DIV = 6;
    localparam real BIT = UART_DIV * 10.0;
    reg clk_tcxo = 0; always #20 clk_tcxo = ~clk_tcxo;

    integer k_card = 0, k_open = 0, k_ball = 0, k_bridge = 0, k_power = 1, k_nopull = 0;
    real    k_cb = 12.0, k_cc = 7.0;

    reg uart_rx = 1; wire uart_tx;
    wire [7:0] leds;
    wire [5:0] p;                                          // the FPGA's six pins: CLK, CMD, DAT0, DAT1, DAT2, DAT3
    sdprobe #(.UART_DIV(UART_DIV)) dut (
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
    function real t_rise(input integer i); real c; begin
        c = k_ball[i] ? 4.0 : k_cb + ((k_card != 0 && !k_open[i]) ? k_cc : 0.0);
        t_rise = 0.6 * (i == 0 ? 60.0 : 47.0) * c;         // kilohms x picofarads = nanoseconds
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
    wire c_dat3 = cut[5] ? 1'b1 : p[5];                     // a card pulls its own DAT3 up
    wire c_cmd, c_dat0;
    pullup (c_cmd); pullup (c_dat0);
    tranif0 s_cmd  (p[1], c_cmd,  cut[1]);
    tranif0 s_dat0 (p[2], c_dat0, cut[2]);
    sd_native_model ncard (.present(powered), .clk(c_clk), .dat3(c_dat3), .cmd(c_cmd));
    sd_spi_model    scard (.present(powered), .sck(c_clk), .cs_n(c_dat3), .mosi(c_cmd), .miso(c_dat0));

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
                7: k_cb = val;    8: k_cc = val;
                default: $display("tb_sdprobe: no knob %0d", id);
                endcase
                settle;
            end
            "E": begin
                $display("tb_sdprobe: ended at %t; native commands %0d (CRC errors %0d); SPI commands %0d (CRC errors %0d, unknown %0d)",
                         $time, ncard.cmds, ncard.crc_errors, scard.cmds, scard.crc_errors, scard.bad_cmds);
                $fclose(fo); $finish;
            end
            default: begin $display("tb_sdprobe: unknown command %s", kind); $finish; end
            endcase
        end
    end
endmodule

// A microSD card in native SD mode, as far as the probe goes: CMD0 (no answer), CMD8 (R7, the argument's low 12
// bits echoed), CMD55 (R1), ACMD41 (R3; ready on the third try), CMD2 (R2, the CID: maker 03, "SD", "SIMSD").  It
// listens only while DAT3 is high (a CMD0 with DAT3 low turns a real card to SPI mode: models2.v's sd_spi_model
// answers those).  A command with a wrong CRC-7 gets no answer, as a real card gives none.  The command is sampled
// on CLK's rising edge; the answer starts four clocks after the command's last bit and changes on falling edges.
module sd_native_model (input present, input clk, input dat3, inout cmd);
    reg drive = 0, q = 1;
    assign cmd = (present && drive) ? q : 1'bz;
    reg [47:0]  sh = {48{1'b1}};
    reg [135:0] resp = 0;
    integer nbits = 0, rlen = 0, rpos = 0, gap = 0, tries = 0, cmds = 0, crc_errors = 0;
    reg rx = 0, app = 0;
    wire [119:0] cid = {8'h03, "SD", "SIMSD", 8'h10, 32'h12345678, 4'h0, 12'h16b};
    function [6:0] crc7(input [119:0] d, input integer n); integer j; reg [6:0] c; reg x; begin
        c = 0;
        for (j = n - 1; j >= 0; j = j - 1) begin x = d[j] ^ c[6]; c = {c[5:0], 1'b0}; if (x) c = c ^ 7'h09; end
        crc7 = c;
    end endfunction
    task answer48(input [39:0] body, input has_crc); begin
        resp = 0; resp[47:0] = {body, has_crc ? crc7({80'b0, body}, 40) : 7'h7f, 1'b1}; rlen = 48; rpos = 0; gap = 4;
    end endtask
    task decode; reg [5:0] c; reg [31:0] arg; begin
        c = sh[45:40]; arg = sh[39:8];
        if (!sh[46] || !sh[0] || crc7({80'b0, sh[47:8]}, 40) != sh[7:1]) crc_errors = crc_errors + 1;
        else begin
            cmds = cmds + 1;
            if (app && c == 41) begin
                tries = tries + 1;
                answer48({2'b00, 6'h3f, (tries >= 3 ? 32'hc0ff8000 : 32'h00ff8000)}, 1'b0);
            end else case (c)
                0:  tries = 0;
                8:  answer48({2'b00, 6'd8, 20'b0, arg[11:0]}, 1'b1);
                55: answer48({2'b00, 6'd55, 32'h00000120}, 1'b1);
                2:  begin resp = {2'b00, 6'h3f, cid, crc7(cid, 120), 1'b1}; rlen = 136; rpos = 0; gap = 4; end
                default: ;
            endcase
            app = (c == 55);
        end
    end endtask
    always @(posedge clk) if (present && dat3 !== 1'b0 && !drive && rlen == 0) begin
        if (!rx) begin
            if (cmd === 1'b0) begin rx = 1; sh = {48{1'b0}}; nbits = 1; end
        end else begin
            sh = {sh[46:0], cmd === 1'b1}; nbits = nbits + 1;
            if (nbits == 48) begin rx = 0; decode; end
        end
    end
    always @(negedge clk) if (present && rlen != 0) begin
        if (gap > 0) gap = gap - 1;
        else if (rpos < rlen) begin drive = 1; q = resp[rlen - 1 - rpos]; rpos = rpos + 1; end
        else begin drive = 0; rlen = 0; end
    end
endmodule
