// Two-flop synchronizer. Each bit is synchronized on its own, so a bus may use
// this only if at most one bit changes per source clock (Gray code).
module cdc_sync2 #(parameter int W = 1) (
  input  logic         clk,
  input  logic         rst_n,
  input  logic [W-1:0] d,       // must come straight from a flop of the source domain
  output logic [W-1:0] q
);
  (* keep, async_reg = "true" *) logic [W-1:0] meta;

`ifdef CDC_JITTER
  // Simulation only. Plain RTL always samples a changing input cleanly. Here a bit
  // that changed less than WINDOW before the clock edge settles to its old or its
  // new value at random, independently of the other bits.
  localparam realtime WINDOW = 1.0ns;    // must be shorter than any source clock period
  logic [W-1:0] prev, last;
  realtime      t_change;
  always @(d) begin prev = last; last = d; t_change = $realtime; end
  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) meta <= '0;
    else for (int i = 0; i < W; i++)
      meta[i] <= ($realtime - t_change < WINDOW && $urandom_range(1) == 1) ? prev[i] : d[i];
`else
  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) meta <= '0;
    else        meta <= d;
`endif

  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) q <= '0;
    else        q <= meta;
endmodule
