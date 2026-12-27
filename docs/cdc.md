# Clock domain crossings

`rtl/axis_router.sv` has one clock and no crossing. `rtl/cdc/axis_router_cdc.sv` is an optional wrapper that gives every port its own clock. The router core inside it is unchanged.

```mermaid
flowchart LR
  A[Port in<br/>s_clk 0..3] --> F1[async FIFO<br/>per port] --> C[router core<br/>core_clk] --> F2[async FIFO<br/>per port] --> B[Port out<br/>m_clk 0..3]
```

## Every crossing

| Signal | From -> to | Protection |
|---|---|---|
| FIFO write pointer | writer -> reader | Gray code, registered, then a 2-flop synchronizer |
| FIFO read pointer | reader -> writer | Same |
| FIFO data | writer -> reader | Not synchronized. A slot is read only after the pointer that announces it has crossed |
| `rst_n` | outside -> all domains | One reset synchronizer per domain: asserts at once, released on a clock edge |
| Core reset | `core_clk` | Two more flops, because the core uses a synchronous reset |

`cfg_lossy`, `evt_*` and `stat_cnt` belong to `core_clk`. Logic on another clock must bring its own crossing.

**Reset order.** The core side of the FIFOs opens on clock edge 4 after release, when the core has been reset. If it opened earlier, a very short reset pulse could let a core that is not reset yet push an old beat into an empty FIFO.

## How it is checked

`make cdc` runs all of this. Results are in [results/cdc.txt](results/cdc.txt).

| Check | What it shows |
|---|---|
| `scripts/cdc_check.py` | Finds the clock domain of every flop in the Yosys netlist and traces every data and reset input back to its source. Anything that is not one of the crossings above is a violation |
| `sva/async_fifo_sva.sv` | Pointers change one bit at a time, no overflow, no underflow, output stable while stalled |
| `tb/cdc/tb_async_fifo.sv` | Data order at six clock ratios, with random stalls and resets of random length |
| `tb/cdc/tb_top_cdc.sv` | Seven tests of the existing UVM environment on nine unrelated clocks, new periods and phases for every seed |
| `sva/reset_sync_sva.sv` | Every reset synchronizer asserts at once and releases on exactly the planned clock edge |
| Planted bugs | Twelve typical CDC mistakes, each must be caught |

### Making simulation show the problem

Plain RTL samples a changing signal cleanly, so a wrong crossing passes. With `CDC_JITTER` defined, a bit that changed less than 1 ns before the clock edge settles to its old or new value at random.

`tb/cdc/tb_sync_model.sv` sends a counter across, synchronized bit by bit, and counts received values that the source never had:

| Synchronizer in simulation | Binary counter | Gray counter |
|---|---:|---:|
| Plain RTL | 0 of 20,000 | 0 of 20,000 |
| Random delay | 332 of 20,000 | 0 of 20,000 |

One result was unexpected: this FIFO keeps its data correct in simulation even with binary pointers and the random-delay model. It only compares pointers for equality, and a wrong value that lasts one cycle does no damage there. The Gray-code assertion catches the bug. Without that assertion, the FIFO bench alone would have passed it.

## What the wrapper costs

- **Latency:** two FIFO crossings on top of the core.
- **QoS:** up to 16 beats per output are already arbitrated and waiting in the egress FIFO. An urgent packet cannot overtake them. A smaller `FIFO_AW` reduces this, but too small a FIFO lowers throughput.
- **Lossy mode:** a port much faster than the core can still see `tready` low when its FIFO is full.

For these reasons `qos_order`, `reset_order`, `perf`, `hol`, `load` and `mode_switch` run on the single-clock router only. They assume that all ports share the core's clock.

## Not done

- **Timing.** The wrapper has not been through static timing analysis or layout. The pointer buses need a limit on path delay, so that two bits launched on different source edges cannot arrive together. A starting point, not run yet:

  ```tcl
  # for each FIFO and direction; T is the shorter of the two clock periods
  set_max_delay -ignore_clock_latency $T -from [get_cells *u_in/wgray*] -to [get_cells *u_w2r/meta*]
  ```

  A plain `set_clock_groups -asynchronous` would remove this check as well.
- **Commercial CDC sign-off.** Tools such as SpyGlass CDC or Questa CDC recognise more structures and check reconvergence. The script here knows only the crossings of this design.
