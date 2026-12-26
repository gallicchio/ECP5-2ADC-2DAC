// The 36-bit mode of sim/ecp5_gate_models.v's block RAM, against the RTL it stands for (2026-12-25: the model had no such mode and said nothing).
//   cd gateware/bringup; O=<oss-cad-suite>
//   yosys -q -p "read_verilog -DRTL sim/tb_bram36.v; synth_ecp5 -top m36; write_verilog -noattr build/m36_syn.v"
//   iverilog -g2012 -I $O/share/yosys/ecp5 -s tb -o build/m36.vvp sim/tb_bram36.v build/m36_syn.v sim/ecp5_gate_models.v && vvp -n build/m36.vvp
// Pass: "3000 reads, 0 wrong".  (With -DRTL in the iverilog line instead of the last two files: the RTL itself.)
`ifdef RTL
module m36 #(parameter W=32) (input clk, input we, input [6:0] wa, ra, input [W-1:0] d, output reg [W-1:0] q);
    reg [W-1:0] mem [0:127]; always @(posedge clk) begin if (we) mem[wa] <= d; q <= mem[ra]; end
endmodule
`endif
`ifndef YOSYS
`timescale 1ns/1ps
module tb; reg clk=0; always #5 clk=~clk; reg we=0; reg [6:0] wa=0, ra=0; reg [31:0] d=0; wire [31:0] q; reg [31:0] want [0:127]; integer i, bad=0, n=0;
 m36 u(.clk(clk),.we(we),.wa(wa),.ra(ra),.d(d),.q(q));
 initial begin for(i=0;i<128;i=i+1) begin @(negedge clk); we=1; wa=i; d=$random; want[i]=d; end
  for(i=0;i<3000;i=i+1) begin @(negedge clk); we=$random; wa=$random; ra=$random; if (ra==wa) ra=ra+1; d=$random; @(posedge clk); #1; if (q!==want[ra]) bad=bad+1; n=n+1; if (we) want[wa]=d; end
  $display("36-bit memory: %0d reads, %0d wrong", n, bad); $finish; end endmodule
`endif
