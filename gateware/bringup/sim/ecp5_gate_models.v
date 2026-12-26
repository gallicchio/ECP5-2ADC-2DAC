// What a netlist of yosys's synth_ecp5 needs beyond yosys's own cell models, to be simulated (host/sdprobe.py --sim
// --gates): the block RAM, which yosys ships only as a black box, and the tri-state buffer it leaves at a pin.
// The logic cells (LUT4, TRELLIS_FF, CCU2C, PFUMX, L6MUX21, TRELLIS_DPR16X4) are yosys's (share/yosys/ecp5); the PLL
// is sim/ecp5_sim_models.v's.
`include "common_sim.vh"
`include "ccu2c_sim.vh"

module \$_TBUF_ (input A, input E, output Y);
    assign Y = E ? A : 1'bz;
endmodule

// The ECP5's 18 kbit block RAM as yosys uses it: two ports on one array of bits, each 1, 2, 4, 9 or 18 bits wide, or 36
// (yosys's $__PDPW16KD_, 2026-12-25: port A only writes, {DIB, DIA} with its byte enables on ADA3-0; port B only reads, onto {DOB, DOA})
// (the address counts bits: a port W wide ignores its low log2(W) address lines; at 18 the lowest two are the byte
// enables of a write), no output register (REGMODE "NOREG"), the chip selects decoded as "0b000".  A write gives the
// output the old word (READBEFOREWRITE), the new one (WRITETHROUGH) or leaves it (NORMAL).  Both ports read the
// array as it was before the clock edge.  The initial contents are zero: INITVAL_xx is accepted and not used (a
// memory with initial contents needs it; rtl/sdprobe.v has none).
module DP16KD #(
    parameter DATA_WIDTH_A = 18, DATA_WIDTH_B = 18,
    parameter REGMODE_A = "NOREG", REGMODE_B = "NOREG",
    parameter RESETMODE = "SYNC", ASYNC_RESET_RELEASE = "SYNC",
    parameter CSDECODE_A = "0b000", CSDECODE_B = "0b000",
    parameter WRITEMODE_A = "NORMAL", WRITEMODE_B = "NORMAL",
    parameter GSR = "ENABLED", CLKAMUX = "CLKA", CLKBMUX = "CLKB",
    parameter [319:0] INITVAL_00 = 320'b0, INITVAL_01 = 320'b0, INITVAL_02 = 320'b0, INITVAL_03 = 320'b0,
    parameter [319:0] INITVAL_04 = 320'b0, INITVAL_05 = 320'b0, INITVAL_06 = 320'b0, INITVAL_07 = 320'b0,
    parameter [319:0] INITVAL_08 = 320'b0, INITVAL_09 = 320'b0, INITVAL_0A = 320'b0, INITVAL_0B = 320'b0,
    parameter [319:0] INITVAL_0C = 320'b0, INITVAL_0D = 320'b0, INITVAL_0E = 320'b0, INITVAL_0F = 320'b0,
    parameter [319:0] INITVAL_10 = 320'b0, INITVAL_11 = 320'b0, INITVAL_12 = 320'b0, INITVAL_13 = 320'b0,
    parameter [319:0] INITVAL_14 = 320'b0, INITVAL_15 = 320'b0, INITVAL_16 = 320'b0, INITVAL_17 = 320'b0,
    parameter [319:0] INITVAL_18 = 320'b0, INITVAL_19 = 320'b0, INITVAL_1A = 320'b0, INITVAL_1B = 320'b0,
    parameter [319:0] INITVAL_1C = 320'b0, INITVAL_1D = 320'b0, INITVAL_1E = 320'b0, INITVAL_1F = 320'b0,
    parameter [319:0] INITVAL_20 = 320'b0, INITVAL_21 = 320'b0, INITVAL_22 = 320'b0, INITVAL_23 = 320'b0,
    parameter [319:0] INITVAL_24 = 320'b0, INITVAL_25 = 320'b0, INITVAL_26 = 320'b0, INITVAL_27 = 320'b0,
    parameter [319:0] INITVAL_28 = 320'b0, INITVAL_29 = 320'b0, INITVAL_2A = 320'b0, INITVAL_2B = 320'b0,
    parameter [319:0] INITVAL_2C = 320'b0, INITVAL_2D = 320'b0, INITVAL_2E = 320'b0, INITVAL_2F = 320'b0,
    parameter [319:0] INITVAL_30 = 320'b0, INITVAL_31 = 320'b0, INITVAL_32 = 320'b0, INITVAL_33 = 320'b0,
    parameter [319:0] INITVAL_34 = 320'b0, INITVAL_35 = 320'b0, INITVAL_36 = 320'b0, INITVAL_37 = 320'b0,
    parameter [319:0] INITVAL_38 = 320'b0, INITVAL_39 = 320'b0, INITVAL_3A = 320'b0, INITVAL_3B = 320'b0,
    parameter [319:0] INITVAL_3C = 320'b0, INITVAL_3D = 320'b0, INITVAL_3E = 320'b0, INITVAL_3F = 320'b0
) (
    input ADA13, ADA12, ADA11, ADA10, ADA9, ADA8, ADA7, ADA6, ADA5, ADA4, ADA3, ADA2, ADA1, ADA0,
    input ADB13, ADB12, ADB11, ADB10, ADB9, ADB8, ADB7, ADB6, ADB5, ADB4, ADB3, ADB2, ADB1, ADB0,
    input DIA17, DIA16, DIA15, DIA14, DIA13, DIA12, DIA11, DIA10, DIA9, DIA8, DIA7, DIA6, DIA5, DIA4, DIA3, DIA2, DIA1, DIA0,
    input DIB17, DIB16, DIB15, DIB14, DIB13, DIB12, DIB11, DIB10, DIB9, DIB8, DIB7, DIB6, DIB5, DIB4, DIB3, DIB2, DIB1, DIB0,
    input CEA, CEB, OCEA, OCEB, CLKA, CLKB, WEA, WEB, CSA0, CSA1, CSA2, CSB0, CSB1, CSB2, RSTA, RSTB,
    output DOA17, DOA16, DOA15, DOA14, DOA13, DOA12, DOA11, DOA10, DOA9, DOA8, DOA7, DOA6, DOA5, DOA4, DOA3, DOA2, DOA1, DOA0,
    output DOB17, DOB16, DOB15, DOB14, DOB13, DOB12, DOB11, DOB10, DOB9, DOB8, DOB7, DOB6, DOB5, DOB4, DOB3, DOB2, DOB1, DOB0
);
    reg mem [0:18431];
    integer i;
    initial for (i = 0; i < 18432; i = i + 1) mem[i] = 1'b0;
    wire [13:0] ada = {ADA13, ADA12, ADA11, ADA10, ADA9, ADA8, ADA7, ADA6, ADA5, ADA4, ADA3, ADA2, ADA1, ADA0}, adb = {ADB13, ADB12, ADB11, ADB10, ADB9, ADB8, ADB7, ADB6, ADB5, ADB4, ADB3, ADB2, ADB1, ADB0};
    wire [17:0] dia = {DIA17, DIA16, DIA15, DIA14, DIA13, DIA12, DIA11, DIA10, DIA9, DIA8, DIA7, DIA6, DIA5, DIA4, DIA3, DIA2, DIA1, DIA0}, dib = {DIB17, DIB16, DIB15, DIB14, DIB13, DIB12, DIB11, DIB10, DIB9, DIB8, DIB7, DIB6, DIB5, DIB4, DIB3, DIB2, DIB1, DIB0};
    reg  [17:0] doa = 0, dob = 0;
    assign {DOA17, DOA16, DOA15, DOA14, DOA13, DOA12, DOA11, DOA10, DOA9, DOA8, DOA7, DOA6, DOA5, DOA4, DOA3, DOA2, DOA1, DOA0} = doa;
    assign {DOB17, DOB16, DOB15, DOB14, DOB13, DOB12, DOB11, DOB10, DOB9, DOB8, DOB7, DOB6, DOB5, DOB4, DOB3, DOB2, DOB1, DOB0} = dob;
    wire clka = (CLKAMUX == "INV") ? ~CLKA : CLKA, clkb = (CLKBMUX == "INV") ? ~CLKB : CLKB;
    initial if (REGMODE_A != "NOREG" || REGMODE_B != "NOREG" || CSDECODE_A != "0b000" || CSDECODE_B != "0b000")
        $display("DP16KD model: an output register or a chip-select decode this model does not have (%m)");
    function known(input integer w); known = w == 1 || w == 2 || w == 4 || w == 9 || w == 18 || w == 36; endfunction
    initial if (!known(DATA_WIDTH_A) || !known(DATA_WIDTH_B)) begin $display("DP16KD model: a width it does not have (%m)"); $finish; end
    initial #1 if ((DATA_WIDTH_A == 36 && WEB !== 1'b0) || (DATA_WIDTH_B == 36 && WEB !== 1'b0)) begin $display("DP16KD model: at 36 bits port B only reads (%m)"); $finish; end
    wire [35:0] di36 = {dib, dia};
    wire [13:0] wa36 = {ada[13:5], 5'b0}, ra36 = {adb[13:5], 5'b0};
    integer     kw, kr;
    function integer base(input integer w, input [13:0] ad); begin
        base = w == 18 ? ad[13:4] * 18 : w == 9 ? ad[13:3] * 9 : w == 4 ? ad[13:2] * 4 : w == 2 ? ad[13:1] * 2 : ad;
    end endfunction
    task port(input integer w, input [13:0] ad, input [17:0] di, input ce, input we, input cs, input rst,
              input [8*16-1:0] mode, inout [17:0] dout); integer b, k; reg [17:0] old; begin
        b = base(w, ad);
        old = 18'b0;
        for (k = 0; k < w; k = k + 1) old[k] = mem[b + k];
        if (rst) dout = 18'b0;
        else if (ce && cs) begin
            if (we) begin
                for (k = 0; k < w; k = k + 1) if (w != 18 || ad[k / 9]) mem[b + k] <= di[k];
                if (mode == "WRITETHROUGH") dout = di; else if (mode == "READBEFOREWRITE") dout = old;
            end else dout = old;
        end
    end endtask
    always @(posedge clka) if (DATA_WIDTH_A == 36) begin
        if (CEA && WEA && !(CSA0 | CSA1 | CSA2)) for (kw = 0; kw < 36; kw = kw + 1) if (ada[kw / 9]) mem[wa36[13:5] * 36 + kw] <= di36[kw];
    end else if (DATA_WIDTH_B == 36) begin                  // its outputs are port B's; it writes
        if (CEA && WEA && !(CSA0 | CSA1 | CSA2)) for (kw = 0; kw < DATA_WIDTH_A; kw = kw + 1) if (DATA_WIDTH_A != 18 || ada[kw / 9]) mem[base(DATA_WIDTH_A, ada) + kw] <= dia[kw];
    end else port(DATA_WIDTH_A, ada, dia, CEA, WEA, !(CSA0 | CSA1 | CSA2), RSTA, WRITEMODE_A, doa);
    always @(posedge clkb) if (DATA_WIDTH_B == 36) begin
        if (RSTB) begin doa = 18'b0; dob = 18'b0; end
        else if (CEB && !(CSB0 | CSB1 | CSB2)) for (kr = 0; kr < 18; kr = kr + 1) begin doa[kr] = mem[ra36[13:5] * 36 + kr]; dob[kr] = mem[ra36[13:5] * 36 + 18 + kr]; end
    end else port(DATA_WIDTH_B, adb, dib, CEB, WEB, !(CSB0 | CSB1 | CSB2), RSTB, WRITEMODE_B, dob);
endmodule
