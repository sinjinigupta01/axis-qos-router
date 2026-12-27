// Why a bus must not be synchronized bit by bit. A counter crosses clock domains once
// in binary and once in Gray code. Every received value is compared with the values
// that the source really had. Built with and without CDC_JITTER.
module tb_sync_model;
  localparam int W = 8;
  logic src = 0, dst = 0, rst_n = 0;
  always #3650ps src = ~src;
  initial begin #1234ps; forever #5000ps dst = ~dst; end
  initial #40ns rst_n = 1;

  logic [W-1:0] bin, gray, bin_n, bin_r, gray_r;
  logic [W-1:0] hist [8];
  assign bin_n = bin + 1'b1;
  always_ff @(posedge src or negedge rst_n)
    if (!rst_n) begin bin <= '0; gray <= '0; hist <= '{default: '0}; end
    else begin
      bin <= bin_n; gray <= (bin_n >> 1) ^ bin_n;
      hist[0] <= bin_n;
      for (int i = 1; i < 8; i++) hist[i] <= hist[i-1];
    end

  cdc_sync2 #(.W(W)) u_bin  (.clk(dst), .rst_n, .d(bin),  .q(bin_r));
  cdc_sync2 #(.W(W)) u_gray (.clk(dst), .rst_n, .d(gray), .q(gray_r));

  function automatic logic [W-1:0] decode(logic [W-1:0] g);
    for (int i = W - 1; i >= 0; i--) decode[i] = ^(g >> i);
  endfunction
  function automatic bit real_value(logic [W-1:0] v);
    foreach (hist[i]) if (hist[i] == v) return 1;
    return 0;
  endfunction

  int n = 0, bad_bin = 0, bad_gray = 0;
  always @(posedge dst) if ($realtime > 200ns) begin
    n++;
    if (!real_value(bin_r)) bad_bin++;
    if (!real_value(decode(gray_r))) bad_gray++;
    if (n == 20000) begin
      $display("SYNC_MODEL samples=%0d never_existed_binary=%0d never_existed_gray=%0d", n, bad_bin, bad_gray);
      $finish;
    end
  end
endmodule
