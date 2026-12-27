// Reset asserts at once, without a clock, and is released on the STAGES-th clock edge.
module cdc_reset_sync #(parameter int STAGES = 2) (
  input  logic clk,
  input  logic rst_n_in,     // asynchronous
  output logic rst_n_out
);
  // Waived: released synchronously, used as an asynchronous reset. That is the purpose.
  /* verilator lint_off SYNCASYNCNET */
  (* keep, async_reg = "true" *) logic [STAGES-1:0] stage;
  /* verilator lint_on SYNCASYNCNET */
  always_ff @(posedge clk or negedge rst_n_in)
    if (!rst_n_in) stage <= '0;
    else           stage <= {stage[STAGES-2:0], 1'b1};
  assign rst_n_out = stage[STAGES-1];
endmodule
