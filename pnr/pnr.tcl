# OpenROAD flow: floorplan to routed layout, extraction and final reports.
set P   $::env(PLATFORM)
set OUT $::env(OUT)
read_liberty $P/lib/sky130_fd_sc_hd__tt_025C_1v80.lib

# Resume from the latest checkpoint if one is there. pnr/run.py removes them first.
if {[file exists $OUT/cts.odb]} {
  read_db $OUT/cts.odb
} elseif {[file exists $OUT/placed.odb]} {
  read_db $OUT/placed.odb
} else {
  read_lef $P/lef/sky130_fd_sc_hd.tlef
  read_lef $P/lef/sky130_fd_sc_hd_merged.lef
  read_verilog $OUT/netlist.v
  link_design axis_router
}
read_sdc $::env(SDC)
set_dont_use {sky130_fd_sc_hd__probe* sky130_fd_sc_hd__lpflow*}
source $P/setRC.tcl
proc routing_setup {} {
  set_routing_layers -signal met1-met5
  set_global_routing_layer_adjustment met1-met5 0.2
}

if {![file exists $OUT/placed.odb] && ![file exists $OUT/cts.odb]} {
  initialize_floorplan -utilization $::env(UTIL) -aspect_ratio 1 -core_space 4 -site unithd
  source $P/make_tracks.tcl
  place_pins -hor_layers met3 -ver_layers met2
  tapcell -distance 14 -tapcell_master sky130_fd_sc_hd__tapvpwrvgnd_1
  source $P/global_connect.tcl
  set_voltage_domain -name CORE -power VDD -ground VSS
  define_pdn_grid -name grid -voltage_domains CORE -pins met5
  add_pdn_stripe -grid grid -layer met1 -width 0.48 -pitch 5.44 -offset 0 -followpins
  add_pdn_stripe -grid grid -layer met4 -width 1.6 -pitch 27.14 -offset 13.57
  add_pdn_stripe -grid grid -layer met5 -width 1.6 -pitch 27.2 -offset 13.6
  add_pdn_connect -grid grid -layers {met1 met4}
  add_pdn_connect -grid grid -layers {met4 met5}
  pdngen
  routing_setup
  global_placement -density $::env(DENSITY) -routability_driven -timing_driven
  estimate_parasitics -placement
  repair_design
  repair_tie_fanout sky130_fd_sc_hd__conb_1/HI
  repair_tie_fanout sky130_fd_sc_hd__conb_1/LO
  detailed_placement
  write_db $OUT/placed.odb
}

routing_setup
if {![file exists $OUT/cts.odb]} {
  repair_clock_inverters
  clock_tree_synthesis -root_buf sky130_fd_sc_hd__clkbuf_8 -buf_list "sky130_fd_sc_hd__clkbuf_4 sky130_fd_sc_hd__clkbuf_8" -sink_clustering_enable -sink_clustering_size 25 -sink_clustering_max_diameter 100
  set_propagated_clock [all_clocks]
  estimate_parasitics -placement
  repair_clock_nets
  detailed_placement
  estimate_parasitics -placement
  repair_timing -setup -slack_margin $::env(SETUP_MARGIN)
  repair_timing -hold -slack_margin 0.05
  detailed_placement
  check_placement -verbose
  report_worst_slack -max
  report_worst_slack -min
  write_db $OUT/cts.odb
} else {
  set_propagated_clock [all_clocks]
}


pin_access -bottom_routing_layer met1 -top_routing_layer met5
global_route -guide_file $OUT/route.guide -allow_congestion
estimate_parasitics -global_routing
filler_placement "sky130_fd_sc_hd__fill_1 sky130_fd_sc_hd__fill_2 sky130_fd_sc_hd__fill_4 sky130_fd_sc_hd__fill_8"
detailed_route -bottom_routing_layer met1 -top_routing_layer met5 -output_drc $OUT/drc.rpt -verbose 1 -droute_end_iter 40
write_db $OUT/routed.odb
write_def $OUT/axis_router.def
write_verilog $OUT/axis_router_final.v

define_process_corner -ext_model_index 0 X
extract_parasitics -ext_model_file $P/rcx_patterns.rules
write_spef $OUT/axis_router.spef
read_spef $OUT/axis_router.spef

puts "=== FINAL REPORT ==="
report_worst_slack -max
report_worst_slack -min
report_tns
report_check_types -max_slew -max_capacitance -max_fanout -violators
report_clock_skew
report_design_area
report_cell_usage
check_antennas -report_file $OUT/antenna.rpt
set_power_activity -input -activity 0.2
report_power
puts "=== CRITICAL PATH ==="
report_checks -path_delay max -format full_clock_expanded -fields {fanout slew cap}
puts "=== END ==="
exit
