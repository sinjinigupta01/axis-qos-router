# The period comes from pnr/run.py. I/O delays take 20% of it on each side.
set io_delay [expr 0.2 * $::env(PERIOD)]
create_clock -name clk -period $::env(PERIOD) [get_ports clk]
set_clock_uncertainty 0.15 [get_clocks clk]
set data_inputs {}
foreach p [all_inputs] { if {[get_property $p full_name] ne "clk"} { lappend data_inputs $p } }
set_input_delay  $io_delay -clock clk $data_inputs
set_output_delay $io_delay -clock clk [all_outputs]
set_driving_cell -lib_cell sky130_fd_sc_hd__buf_2 $data_inputs
set_load 0.03 [all_outputs]
