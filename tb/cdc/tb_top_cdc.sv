// The UVM environment of tb_top around axis_router_cdc: nine unrelated clocks with
// random periods and phases, different for every seed.
module tb_top_cdc;
  import uvm_pkg::*;
  import router_pkg::*;

  logic       core_clk = 0;
  logic [3:0] s_clk = 0, m_clk = 0;

  function automatic int half_ps(); return $urandom_range(7000, 2000); endfunction   // 71 to 250 MHz

  initial begin
    automatic int h = half_ps();
    $display("CLOCKS: core period %0d ps", 2 * h);
    #($urandom_range(5000) * 1ps);
    forever #(h * 1ps) core_clk = ~core_clk;
  end
  for (genvar i = 0; i < 4; i++) begin : g_clk
    initial begin
      automatic int h = half_ps();
      $display("CLOCKS: s_clk[%0d] period %0d ps", i, 2 * h);
      #($urandom_range(5000) * 1ps);
      forever #(h * 1ps) s_clk[i] = ~s_clk[i];
    end
    initial begin
      automatic int h = half_ps();
      $display("CLOCKS: m_clk[%0d] period %0d ps", i, 2 * h);
      #($urandom_range(5000) * 1ps);
      forever #(h * 1ps) m_clk[i] = ~m_clk[i];
    end
  end

  ctrl_if ctrl (core_clk);
  logic [3:0] s_rst_n, m_rst_n;
  logic       core_rst_n;

  logic [3:0]       s_tvalid, s_tready, s_tlast, m_tvalid, m_tready, m_tlast, evt_valid;
  logic [3:0][31:0] s_tdata, m_tdata;
  logic [3:0][3:0]  s_tkeep, m_tkeep;
  logic [3:0][2:0]  s_tdest;
  logic [3:0][1:0]  s_tuser, m_tuser, m_tid;

  axis_router_cdc dut (
    .core_clk, .s_clk, .m_clk, .rst_n(ctrl.rst_n), .cfg_lossy(ctrl.cfg_lossy), .core_rst_n,
    .s_tvalid, .s_tready, .s_tdata, .s_tkeep, .s_tlast, .s_tdest, .s_tuser,
    .m_tvalid, .m_tready, .m_tdata, .m_tkeep, .m_tlast, .m_tid, .m_tuser,
    .evt_valid, .evt_code(ctrl.evt_code), .stat_cnt(ctrl.stat_cnt)
  );
  assign ctrl.evt_valid = evt_valid & {4{core_rst_n}};

  for (genvar i = 0; i < 4; i++) begin : g_port
    // Each agent sees reset the way logic in its own clock domain would.
    cdc_reset_sync u_s_rst (.clk(s_clk[i]), .rst_n_in(ctrl.rst_n), .rst_n_out(s_rst_n[i]));
    cdc_reset_sync u_m_rst (.clk(m_clk[i]), .rst_n_in(ctrl.rst_n), .rst_n_out(m_rst_n[i]));
    axis_if s (s_clk[i], s_rst_n[i]);
    axis_if m (m_clk[i], m_rst_n[i]);

    assign s_tvalid[i] = s.tvalid;  assign s.tready = s_tready[i];
    assign s_tdata[i]  = s.tdata;   assign s_tkeep[i] = s.tkeep;
    assign s_tlast[i]  = s.tlast;   assign s_tdest[i] = s.tdest;
    assign s_tuser[i]  = s.tuser;   assign s.tid   = '0;
    assign m.tvalid = m_tvalid[i];  assign m_tready[i] = m.tready;
    assign m.tdata  = m_tdata[i];   assign m.tkeep = m_tkeep[i];
    assign m.tlast  = m_tlast[i];   assign m.tid   = m_tid[i];
    assign m.tuser  = m_tuser[i];   assign m.tdest = '0;

    axis_protocol_sva #(.NAME("ingress")) u_s_sva (.clk(s_clk[i]), .rst_n(s_rst_n[i]), .tvalid(s_tvalid[i]), .tready(s_tready[i]),
      .tlast(s_tlast[i]), .tdata(s_tdata[i]), .tkeep(s_tkeep[i]), .side(ctrl.side_noise ? 5'd0 : {s_tdest[i], s_tuser[i]}));
    axis_protocol_sva #(.NAME("egress")) u_m_sva (.clk(m_clk[i]), .rst_n(m_rst_n[i]), .tvalid(m_tvalid[i]), .tready(m_tready[i]),
      .tlast(m_tlast[i]), .tdata(m_tdata[i]), .tkeep(m_tkeep[i]), .side({1'b0, m_tid[i], m_tuser[i]}));

    initial begin
      uvm_config_db#(virtual axis_if)::set(null, $sformatf("uvm_test_top.env.src%0d", i), "vif", s);
      uvm_config_db#(virtual axis_if)::set(null, $sformatf("uvm_test_top.env.snk%0d", i), "vif", m);
    end
  end

  bind axis_ingress_voq ingress_checker #(.N(N), .DEST_W(DEST_W), .QOS_W(QOS_W), .DEPTH(DEPTH),
                                          .MAX_BEATS(MAX_BEATS), .VOQ(1)) u_chk (.*);
  bind axis_ingress_voq voq_buffer_sva #(.N(N), .DEPTH(DEPTH)) u_buf (.*, .model_beats(u_chk.stored + u_chk.partial));
  bind qos_arbiter  arbiter_checker #(.N(N), .QOS_W(QOS_W), .STARVE_LIMIT(STARVE_LIMIT)) u_chk (.*);
  bind cdc_async_fifo async_fifo_sva #(.W(W), .AW(AW)) u_sva (.*);
  bind cdc_reset_sync reset_sync_sva #(.STAGES(STAGES)) u_rst_sva (.*);

  initial begin
    uvm_config_db#(int)::set(null, "uvm_test_top", "voq", 1);
    uvm_config_db#(int)::set(null, "uvm_test_top", "cdc", 1);
    uvm_config_db#(virtual ctrl_if)::set(null, "uvm_test_top.env*", "ctrl", ctrl);
    run_test();
  end
endmodule
