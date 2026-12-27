# AXI4-Stream Packet Router with Virtual Output Queues and QoS

[![Verify](https://github.com/sinjinigupta01/axis-qos-router/actions/workflows/verify.yml/badge.svg)](https://github.com/sinjinigupta01/axis-qos-router/actions/workflows/verify.yml)

A 4-port packet router in SystemVerilog with a UVM testbench, bound assertion checkers and mutation testing. It runs with open-source tools only: Verilator, Z3, Yosys and OpenROAD.

Packets enter on any of four AXI4-Stream ports and leave on the port named by `tdest`. When several inputs want the same output, the arbiter picks by QoS level, round-robin among equals, with a guard against starvation.

```mermaid
flowchart LR
  S0[Ingress 0] --> Q0[4 linked-list queues<br/>in one shared buffer]
  S3[Ingress 1..3] --> Q3[same structure<br/>per input]
  Q0 --> X{{Crossbar}}
  Q3 --> X
  X --> M0[Egress 0<br/>QoS arbiter + output register]
  X --> M3[Egress 1..3<br/>same structure]
```

## Results

| | |
|---|---|
| Regression | 130/130 runs pass (13 tests x 10 seeds), 155,122 packets checked |
| Functional coverage | 179/179 bins, including source x destination x QoS |
| RTL code coverage | line 22/22, branch 70/70, expression 156/157, toggle 3033/3086 |
| Hand-picked bugs | 38/38 planted RTL bugs detected, rechecked in CI on every push |
| Automatic bug audit | 626 planted, 557 caught, 69 without visible effect, 0 missed |
| Gate-level simulation | 10/10 UVM tests pass on the synthesized SKY130 netlist (zero delay). `reset_order_test` and `sideband_test` are newer and have run on RTL only |
| Multi-clock version | Every port on its own clock: 9 clock domains, 0 structural CDC violations, 12/12 planted CDC bugs caught, 35/35 UVM runs pass ([details](docs/cdc.md)) |
| Latency | 3 cycles, last beat in to first beat out, idle router |
| Peak rate | 94.2% of line rate per output with 16-beat packets (one idle cycle between packets) |

## Removing head-of-line blocking

The first version had one queue per input. A packet waiting for a busy output then blocks everything behind it. `axis_ingress_voq.sv` keeps a separate queue per output, as linked lists inside one shared buffer, so the data storage stays at 32 beats per input.

Total throughput with all inputs saturated and uniform random destinations (`load_test`, seed 1):

| Packet length | One queue per input | Virtual output queues | Change |
|---:|---:|---:|---:|
| 2 beats | 43.0% | 65.4% | +52% |
| 4 beats | 52.2% | 76.1% | +46% |
| 16 beats | 63.0% | 72.3% | +15% |

With 16-beat packets the buffer holds only two packets, so there is less to reorder. In the directed `hol_test`, 0 of 3 packets pass a stalled output with one queue, and 3 of 3 with virtual queues.

The price is area. Every output gets its own read port into every buffer, so synthesized cell area on SKY130 grows from 0.227 to 0.418 mm² (1.84x). Both versions are in the repository, behind the `VOQ` parameter, and both are regressed in CI.

## Behaviour

| Topic | Rule |
|---|---|
| Sideband | `tdest` and `tuser` (QoS, 3 is highest) are sampled on the first beat. The output carries the source port on `tid` and the QoS on `tuser`. |
| Forwarding | Store and forward. A packet is visible to the egress side only after its last beat is accepted. |
| Drops | Destination above 3, more than 16 beats, or, in lossy mode only, no buffer space. A dropped packet frees its slots in one cycle, and no partial packet leaves the router. |
| Full buffer | `cfg_lossy = 0` lowers `tready`. `cfg_lossy = 1` keeps `tready` high and drops. The mode is latched per packet. |
| Priority | Highest QoS wins, round-robin among equals. |
| Starvation guard | After 8 lost grants a port outranks every QoS level. No waiting port loses more than 11 grants in a row. |
| Reporting | `evt_valid`/`evt_code` pulse once per packet; `stat_cnt` counts each outcome per input port. |

Known limits: within one input and output pair, packets stay in arrival order, so QoS does not reorder them. An output that stays stalled long enough still fills the shared buffer of an input that keeps sending to it. Queues share space without a per-output cap.

## Verification

| Layer | What it checks |
|---|---|
| `tb/router_scoreboard.svh` | Reference model: legal verdict for each packet, then delivery exactly once, unmodified, at the right port, in order per source and destination; counters match |
| `sva/ingress_checker.sv` | Cycle-accurate model bound to every input: exact `tready`, drop reason, queue heads |
| `sva/voq_buffer_sva.sv` | Shared buffer: no slot leaked, allocated twice or read while empty |
| `sva/arbiter_checker.sv` | Independent reference arbiter bound to every output: right winner, bounded wait |
| `sva/axis_protocol_sva.sv` | AXI4-Stream rules on all eight ports |
| `tb/router_coverage.svh` | Routing, length, drop-reason and reset-timing crosses |

`scripts/mutate.py` swaps correct RTL for one realistic bug at a time (missing rollback, slot leaked when two outputs read together, state that survives reset) and checks that a test fails.

The hand-picked bugs only show that the bench catches what its author thought of. An automatic audit therefore plants every simple bug in the RTL: 407 with virtual output queues and 219 in the single-queue ingress. 557 were caught. For the other 69, [the list](https://github.com/sinjinigupta01/dv-regression-framework/blob/main/audit/accepted.json) says why the change has no visible effect. The first run found two situations that no test created, and both have a test now: `sideband_test` and `reset_order_test`.

The [error log](docs/error_log.md) describes every error found in this project: what the code is for, what broke, why it happened and how it was fixed.

### Clock domain crossings

The router core has a single clock. `rtl/cdc/axis_router_cdc.sv` is an optional wrapper that puts an asynchronous FIFO with Gray-coded pointers on every port, so that each port can use its own clock. Seven of the UVM tests run on it with nine unrelated clocks and a synchronizer model that adds random delay. [docs/cdc.md](docs/cdc.md) lists every crossing, how it is protected and what is not verified yet.

### A bug that simulation could not show

The statistics counters were first written with a variable index on the left side of the assignment. All simulations passed. Yosys, however, read that form as conflicting drivers and removed all 512 counter flip-flops with only a warning. The counters are now written one per outcome, and `pnr/run.py` stops on any driver conflict or undefined constant.

## Run it

Linux or WSL Ubuntu with g++ 11 or newer, make, git and python3-venv:

```bash
source setup.sh         # installs Verilator and Z3 in .venv, fetches UVM
make lint
make regress SEEDS=1    # virtual output queues
make regress-single SEEDS=1
make mutate
make cdc SEEDS=1        # clock domain crossings
```

The first build compiles all of UVM and takes several minutes. For synthesis and layout see [pnr/README.md](pnr/README.md); for design questions and answers see the [study guide](docs/study_guide.md).
