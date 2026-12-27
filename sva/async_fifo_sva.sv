// Rules of the asynchronous FIFO. Bound into every instance.
module async_fifo_sva #(parameter int W = 40, AW = 4) (
  input logic wclk, wrst_n, wvalid, wready, rclk, rrst_n, rvalid, rready,
  input logic [W-1:0] rdata,
  input logic [AW:0]  wbin, wgray, rbin, rgray
);
  // The checker may look at both pointers directly. The design may not.
  logic [AW:0] level;
  assign level = wbin - rbin;

  a_wgray_step: assert property (@(posedge wclk) disable iff (!wrst_n) $countones(wgray ^ $past(wgray)) <= 1)
    else $error("CDC_GRAY: write pointer changed more than one bit");
  a_rgray_step: assert property (@(posedge rclk) disable iff (!rrst_n) $countones(rgray ^ $past(rgray)) <= 1)
    else $error("CDC_GRAY: read pointer changed more than one bit");
  a_no_overflow: assert property (@(posedge wclk) disable iff (!wrst_n || !rrst_n) wvalid && wready |-> level < (AW+1)'(2**AW))
    else $error("CDC_OVERFLOW: write into a full FIFO");
  a_no_underflow: assert property (@(posedge rclk) disable iff (!wrst_n || !rrst_n) rvalid |-> level != 0)
    else $error("CDC_UNDERFLOW: valid without data");
  a_stall_held: assert property (@(posedge rclk) disable iff (!rrst_n) rvalid && !rready |=> rvalid && $stable(rdata))
    else $error("CDC_HELD: output changed while stalled");
  a_reset_closed: assert property (@(posedge wclk) !wrst_n |-> !wready)
    else $error("CDC_RESET: ready during reset");
endmodule
