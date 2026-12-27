// Self-checking bench for cdc_async_fifo: any clock ratio, random stalls, resets
// at random times. +WPS and +RPS set the two clock periods in ps.
module tb_async_fifo;
  localparam int W = 24, AW = 3;
  int  wps = 10000, rps = 7300, resets = 0, got = 0, fulls = 0, empties = 0;
  int  wpct = 100, rpct = 100;
  logic wclk = 0, rclk = 0, rst_n = 0, wrst_n, rrst_n;
  logic wvalid = 0, wready, rvalid, rready = 0;
  logic [W-1:0] wdata = 0, rdata;
  logic [W-1:0] model [$];

  initial begin
    void'($value$plusargs("WPS=%d", wps)); void'($value$plusargs("RPS=%d", rps));
    fork
      begin #($urandom_range(5000) * 1ps); forever #(wps * 0.5ps) wclk = ~wclk; end
      begin #($urandom_range(5000) * 1ps); forever #(rps * 0.5ps) rclk = ~rclk; end
    join
  end

  cdc_reset_sync u_wr (.clk(wclk), .rst_n_in(rst_n), .rst_n_out(wrst_n));
  cdc_reset_sync u_rr (.clk(rclk), .rst_n_in(rst_n), .rst_n_out(rrst_n));
  cdc_async_fifo #(.W(W), .AW(AW)) dut (.*);
  bind cdc_async_fifo async_fifo_sva #(.W(W), .AW(AW)) u_sva (.*);
  bind cdc_reset_sync reset_sync_sva #(.STAGES(STAGES)) u_rst_sva (.*);

  always @(posedge wclk) begin
    if (rst_n && wvalid && wready) model.push_back(wdata);
    if (wrst_n && wvalid && !wready) fulls++;
    if (!wvalid || wready) begin           // hold valid and data while stalled
      wvalid <= $urandom_range(99) < wpct;
      wdata  <= W'($urandom);
    end
  end

  always @(posedge rclk) begin
    if (rst_n && rrst_n && rready && !rvalid) empties++;
    if (rst_n && rvalid && rready) begin
      if (model.size() == 0) $fatal(1, "CDC_DATA: word from an empty FIFO");
      if (rdata !== model[0]) $fatal(1, "CDC_DATA: got %h expected %h", rdata, model[0]);
      void'(model.pop_front());
      got++;
    end
    rready <= $urandom_range(99) < rpct;
  end

  always @(negedge rst_n) model.delete();

  initial begin
    #50ns rst_n = 1;
    for (int phase = 0; phase < 60; phase++) begin
      automatic int target = got + 150;
      wpct = $urandom_range(2) == 0 ? 100 : $urandom_range(100, 10);
      rpct = $urandom_range(2) == 0 ? 100 : $urandom_range(100, 10);
      wait (got >= target);
      if (phase % 4 == 3) begin            // short and long resets, at any time
        #($urandom_range(20000) * 1ps) rst_n = 0;
        #($urandom_range(40000, 200) * 1ps) rst_n = 1;
        resets++;
      end
    end
    wpct = 0; rpct = 100;
    #2us;
    if (model.size() != 0) $fatal(1, "CDC_DATA: %0d words lost", model.size());
    if (fulls == 0 || empties == 0) $fatal(1, "STIMULUS: FIFO never full or never empty");
    $display("FIFO_PASS words=%0d resets=%0d full=%0d empty=%0d", got, resets, fulls, empties);
    $finish;
  end
  initial #20ms $fatal(1, "TIMEOUT");
endmodule
