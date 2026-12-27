// axis_router with its own clock on every port. The router core is unchanged and
// runs on core_clk; an asynchronous FIFO sits between it and each port.
module axis_router_cdc #(
  parameter int N       = 4,
  parameter int DATA_W  = 32,
  parameter int DEST_W  = 3,
  parameter int QOS_W   = 2,
  parameter int FIFO_AW = 4,      // port FIFO depth 2**FIFO_AW beats
  parameter bit VOQ     = 1
) (
  input  logic                       core_clk,
  input  logic [N-1:0]               s_clk,
  input  logic [N-1:0]               m_clk,
  input  logic                       rst_n,       // asynchronous, resets every domain

  // s_clk[i] domain
  input  logic [N-1:0]               s_tvalid,
  output logic [N-1:0]               s_tready,
  input  logic [N-1:0][DATA_W-1:0]   s_tdata,
  input  logic [N-1:0][DATA_W/8-1:0] s_tkeep,
  input  logic [N-1:0]               s_tlast,
  input  logic [N-1:0][DEST_W-1:0]   s_tdest,
  input  logic [N-1:0][QOS_W-1:0]    s_tuser,

  // m_clk[o] domain
  output logic [N-1:0]               m_tvalid,
  input  logic [N-1:0]               m_tready,
  output logic [N-1:0][DATA_W-1:0]   m_tdata,
  output logic [N-1:0][DATA_W/8-1:0] m_tkeep,
  output logic [N-1:0]               m_tlast,
  output logic [N-1:0][$clog2(N)-1:0] m_tid,
  output logic [N-1:0][QOS_W-1:0]    m_tuser,

  // core_clk domain
  input  logic                       cfg_lossy,
  output logic                       core_rst_n,  // reset for logic that uses the ports below
  output logic [N-1:0]               evt_valid,
  output logic [N-1:0][1:0]          evt_code,
  output logic [N-1:0][3:0][31:0]    stat_cnt
);
  localparam int SW = DATA_W + DATA_W/8 + 1 + DEST_W + QOS_W;
  localparam int MW = DATA_W + DATA_W/8 + 1 + $clog2(N) + QOS_W;

  // The core has a synchronous reset, so its reset must also assert on a clock edge.
  // Order after a reset: the core is held in reset until edge 4, and the core side of
  // the FIFOs opens on the same edge. A core that is not reset yet can therefore never
  // push into a FIFO, however short the reset pulse was.
  logic core_rst_async, core_fifo_rst_n;
  cdc_reset_sync #(.STAGES(2)) u_core_rst (.clk(core_clk), .rst_n_in(rst_n), .rst_n_out(core_rst_async));
  cdc_reset_sync #(.STAGES(4)) u_fifo_rst (.clk(core_clk), .rst_n_in(rst_n), .rst_n_out(core_fifo_rst_n));
  (* keep, async_reg = "true" *) logic [1:0] core_rst_q;
  always_ff @(posedge core_clk) core_rst_q <= {core_rst_q[0], core_rst_async};
  assign core_rst_n = core_rst_q[1];

  logic [N-1:0]                 cs_tvalid, cs_tready, cs_tlast, cm_tvalid, cm_tready, cm_tlast;
  logic [N-1:0][DATA_W-1:0]     cs_tdata, cm_tdata;
  logic [N-1:0][DATA_W/8-1:0]   cs_tkeep, cm_tkeep;
  logic [N-1:0][DEST_W-1:0]     cs_tdest;
  logic [N-1:0][QOS_W-1:0]      cs_tuser, cm_tuser;
  logic [N-1:0][$clog2(N)-1:0]  cm_tid;

  for (genvar i = 0; i < N; i++) begin : g_port
    logic s_rst_n, m_rst_n;
    cdc_reset_sync u_s_rst (.clk(s_clk[i]), .rst_n_in(rst_n), .rst_n_out(s_rst_n));
    cdc_reset_sync u_m_rst (.clk(m_clk[i]), .rst_n_in(rst_n), .rst_n_out(m_rst_n));

    cdc_async_fifo #(.W(SW), .AW(FIFO_AW)) u_in (
      .wclk(s_clk[i]), .wrst_n(s_rst_n), .wvalid(s_tvalid[i]), .wready(s_tready[i]),
      .wdata({s_tdata[i], s_tkeep[i], s_tlast[i], s_tdest[i], s_tuser[i]}),
      .rclk(core_clk), .rrst_n(core_fifo_rst_n), .rvalid(cs_tvalid[i]), .rready(cs_tready[i]),
      .rdata({cs_tdata[i], cs_tkeep[i], cs_tlast[i], cs_tdest[i], cs_tuser[i]})
    );
    cdc_async_fifo #(.W(MW), .AW(FIFO_AW)) u_out (
      .wclk(core_clk), .wrst_n(core_fifo_rst_n), .wvalid(cm_tvalid[i]), .wready(cm_tready[i]),
      .wdata({cm_tdata[i], cm_tkeep[i], cm_tlast[i], cm_tid[i], cm_tuser[i]}),
      .rclk(m_clk[i]), .rrst_n(m_rst_n), .rvalid(m_tvalid[i]), .rready(m_tready[i]),
      .rdata({m_tdata[i], m_tkeep[i], m_tlast[i], m_tid[i], m_tuser[i]})
    );
  end

  axis_router #(.N(N), .DATA_W(DATA_W), .DEST_W(DEST_W), .QOS_W(QOS_W), .VOQ(VOQ)) u_core (
    .clk(core_clk), .rst_n(core_rst_n), .cfg_lossy,
    .s_tvalid(cs_tvalid), .s_tready(cs_tready), .s_tdata(cs_tdata), .s_tkeep(cs_tkeep),
    .s_tlast(cs_tlast), .s_tdest(cs_tdest), .s_tuser(cs_tuser),
    .m_tvalid(cm_tvalid), .m_tready(cm_tready), .m_tdata(cm_tdata), .m_tkeep(cm_tkeep),
    .m_tlast(cm_tlast), .m_tid(cm_tid), .m_tuser(cm_tuser),
    .evt_valid, .evt_code, .stat_cnt
  );
endmodule
