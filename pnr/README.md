# Synthesis and place and route on SKY130

`run.py` synthesizes with Yosys and runs OpenROAD from floorplan through placement and clock tree to routing.

```bash
git clone --depth 1 --filter=blob:none --sparse https://github.com/The-OpenROAD-Project/OpenROAD-flow-scripts.git orfs
git -C orfs sparse-checkout set flow/platforms/sky130hd
export PLATFORM=$PWD/orfs/flow/platforms/sky130hd
export OPENROAD=/path/to/openroad       # conda: litex-hub channel, package openroad
python3 pnr/run.py --synth-only         # synthesis and area
python3 pnr/run.py --period 8.0         # full flow
make gls                                # UVM tests on the netlist (after synthesis)
```

| Synthesis result | One queue | Virtual output queues |
|---|---:|---:|
| Flip-flops | 5,889 | 7,137 |
| Cell area | 0.227 mm² | 0.418 mm² |

Memories are flip-flops, not SRAM macros, which dominates the area.

## Status of the layout

Placement and clock tree synthesis complete at an 8 ns clock (125 MHz). Worst slack after clock tree synthesis is +0.11 ns for setup and +0.05 ns for hold. These are estimates: typical corner only (25 C, 1.80 V), with wire delays estimated from placement.

Detailed routing does not complete yet. OpenROAD 2.0-12381 (February 2024) stops with "mismatch in nodes and ripins size", also at 25% utilization. So there is no routed timing, power or DRC result, and none is claimed. Trying a current OpenROAD release is the next step.
