# Synthesis and place and route on SKY130

`run.py` synthesizes with Yosys and runs OpenROAD from floorplan to routed layout.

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
