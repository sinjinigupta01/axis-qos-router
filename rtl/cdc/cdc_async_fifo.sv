// Asynchronous FIFO with Gray-coded pointers and valid/ready on both sides.
//
// The data itself is never synchronized. It is written first, and the read side
// looks at a slot only after the write pointer has crossed, when the slot is stable.
// A pointer that arrives late only makes the FIFO look fuller (write side) or
// emptier (read side) than it is, which is always safe.
module cdc_async_fifo #(
  parameter int W  = 40,
  parameter int AW = 4            // depth 2**AW, AW >= 2
) (
  input  logic         wclk, wrst_n,
  input  logic         wvalid,
  output logic         wready,
  input  logic [W-1:0] wdata,

  input  logic         rclk, rrst_n,
  output logic         rvalid,
  input  logic         rready,
  output logic [W-1:0] rdata
);
  // One extra pointer bit tells full from empty.
  logic [W-1:0] mem [2**AW];
  logic [AW:0]  wbin, wbin_n, wgray, wgray_n, rgray_w;   // write domain
  logic [AW:0]  rbin, rbin_n, rgray, rgray_n, wgray_r;   // read domain

  // ---------------------------------------------------------------- write domain
  cdc_sync2 #(.W(AW+1)) u_r2w (.clk(wclk), .rst_n(wrst_n), .d(rgray), .q(rgray_w));

  always_comb begin
    wbin_n  = wbin + (AW+1)'(wvalid && wready);
    wgray_n = (wbin_n >> 1) ^ wbin_n;
  end

  always_ff @(posedge wclk or negedge wrst_n)
    if (!wrst_n) begin
      wbin   <= '0;
      wgray  <= '0;
      wready <= 1'b0;             // no beat is accepted during reset
    end else begin
      wbin   <= wbin_n;
      wgray  <= wgray_n;
      // Full: one lap ahead, which in Gray code inverts the top two bits.
      wready <= wgray_n != {~rgray_w[AW:AW-1], rgray_w[AW-2:0]};
    end

  always_ff @(posedge wclk)
    if (wvalid && wready) mem[wbin[AW-1:0]] <= wdata;

  // ---------------------------------------------------------------- read domain
  cdc_sync2 #(.W(AW+1)) u_w2r (.clk(rclk), .rst_n(rrst_n), .d(wgray), .q(wgray_r));

  always_comb begin
    rbin_n  = rbin + (AW+1)'(rvalid && rready);
    rgray_n = (rbin_n >> 1) ^ rbin_n;
  end

  always_ff @(posedge rclk or negedge rrst_n)
    if (!rrst_n) begin
      rbin   <= '0;
      rgray  <= '0;
      rvalid <= 1'b0;
    end else begin
      rbin   <= rbin_n;
      rgray  <= rgray_n;
      rvalid <= rgray_n != wgray_r;
    end

  assign rdata = mem[rbin[AW-1:0]];
endmodule
