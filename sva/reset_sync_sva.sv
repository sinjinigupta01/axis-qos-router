// Reset synchronizer: asserts at once, releases on exactly the STAGES-th clock edge.
// Bound into every instance. An early release would skip a synchronizer flop.
module reset_sync_sva #(parameter int STAGES = 2) (input logic clk, rst_n_in, rst_n_out);
  int edges = 0;                     // clock edges since rst_n_in went high
  bit seen  = 0;                     // nothing is defined before the first reset
  always @(posedge clk or negedge rst_n_in)
    if (!rst_n_in) begin edges <= 0; seen <= 1; end
    else if (edges < STAGES) edges <= edges + 1;
  always @(negedge clk)
    if (seen && rst_n_out !== (edges == STAGES))
      $error("CDC_RSYNC: reset output %b after %0d of %0d clock edges", rst_n_out, edges, STAGES);
endmodule
