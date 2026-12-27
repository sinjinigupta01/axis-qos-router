# Error log

Every real error found in this project: what the code is for, what went wrong, what it broke, why it happened and how it was fixed. The bugs in `scripts/mutate.py` are planted on purpose and are not listed here.

## Summary

| # | Where | Error | Design wrong? |
|---|---|---|---|
| 1 | Router RTL | Statistics counters disappeared in synthesis | Yes, fixed |
| 2 | Architecture | One queue per input blocks packets for free outputs | A limit, removed |
| 3 | Testbench | Sideband signals were never changed after the first beat | No |
| 4 | Testbench | Nobody checked who wins the first tie after a reset | No |
| 5 | Audit tool | The comparison of missed bugs looked at meaningless data | No |
| 6 | Layout | Detailed routing did not finish | Open |
| 7 | Multi-clock tests | Nobody checked when a reset synchronizer releases | No |

Entries 3 to 5 come from the bug audit of December 2026. It plants every simple RTL bug, one at a time, and lists the ones that no test notices (see [dv-regression-framework](https://github.com/sinjinigupta01/dv-regression-framework)). It found no bug in the router RTL.

## 1. The statistics counters disappeared in synthesis

- **Purpose of the code:** `stat_cnt` in `rtl/axis_router.sv` counts forwarded and dropped packets per input port.
- **Error:** the counter was selected by a variable index on the left side: `stat_cnt[i][evt_code[i]] <= ...`. Yosys turned that into several drivers for the same bits.
- **What broke:** all 512 counter flip-flops were removed. The netlist had constant counters, and an earlier statement that the design synthesized cleanly was wrong.
- **What did not break:** every simulation. The code is legal and simulates correctly, so 100% coverage and a clean regression said nothing about it.
- **Why it happened:** the result of synthesis was judged by the exit code. The conflict was only a warning in a long log, and nobody compared the number of flip-flops with the RTL.
- **Fix:** one always block per counter, without a variable index on the left. `pnr/run.py` now stops on a driver conflict or an undefined constant, and the UVM tests also run on the gate-level netlist.

## 2. One queue per input blocks packets for free outputs

- **Purpose of the code:** the ingress buffer holds packets until their output is free.
- **Error:** in the first version (`rtl/axis_ingress.sv`) all packets of an input waited in one line.
- **What broke:** nothing in function. With 2-beat packets, throughput was 43.0% of line rate, because a packet for a busy output held up everything behind it.
- **Why it happened:** a FIFO is the simplest buffer, and the effect shows only under load on several outputs.
- **Fix:** `rtl/axis_ingress_voq.sv` keeps one queue per output in a shared buffer. Throughput rose to 65.4%, for 1.84 times the cell area. `hol_test` checks that packets pass a stalled output.

## 3. The sideband was never changed after the first beat

- **Purpose of the code:** the router takes `tdest` and `tuser` from the first beat of a packet and must ignore them afterwards.
- **Error:** the driver held both constant for the whole packet, as the AXI4-Stream rules ask.
- **What broke:** nothing in the design. A planted bug that looks at `tdest` on every beat passed all tests.
- **What did not break:** routing, order and drop checks, since later beats carried the same values.
- **Why it happened:** the driver only produced traffic that follows the rules, so a promise about ignored values was never tested.
- **Fix:** `sideband_test` sends random `tdest` and `tuser` after the first beat, in both drop modes.

## 4. The first tie after a reset was not checked

- **Purpose of the code:** `rr_ptr` in `rtl/qos_arbiter.sv` remembers whose turn it is among equal priorities. Reset gives port 0 the first turn.
- **Error:** no test forced a tie right after a reset.
- **What broke:** nothing in the design. A planted bug that leaves `rr_ptr` out of the reset passed all tests.
- **What did not break:** the reference arbiter would have seen it, but only when a tie came first after a reset. A checker can only judge situations that occur.
- **Why it happened:** `reset_test` sends random packets, and coverage counted resets, not what followed them.
- **Fix:** `reset_order_test` moves the pointer, resets, then sends four equal packets at once and requires the order 0, 1, 2, 3 on every output. With the planted bug it fails, with the correct design it passes.

## 5. The audit's own comparison was wrong at first

- **Purpose of the code:** for each missed bug, a solver looks for an input that makes an output differ from the original design.
- **Error:** it also compared data pins while their valid signal was low. Those values mean nothing and start out undefined.
- **What broke:** the tool said "outputs differ" even when a constant was replaced by the same value.
- **Why it happened:** the method had worked for SPI and AXI4-Lite, where all outputs are defined after reset. It was reused without a check on two identical designs.
- **Fix:** data pins are compared only while valid is high. Two identical designs are compared first as a control. For the virtual-output-queue ingress even that takes the solver too long, so its 34 remaining bugs rest on written reasons in the audit's list.

## 6. Detailed routing did not finish (open)

- **Purpose of the code:** `pnr/run.py` takes the router from RTL to a SKY130 layout with OpenROAD.
- **Error:** the detailed routing step failed.
- **What broke:** there is no final layout, so no final timing or power is claimed. The 125 MHz figure is an estimate before routing.
- **What did not break:** synthesis, placement and the gate-level simulation of the synthesized netlist.
- **Status:** see [pnr/README.md](../pnr/README.md).

## 7. The release of the reset synchronizers was not checked

- **Purpose of the code:** `rtl/cdc/cdc_reset_sync.sv` releases reset in each clock domain on a fixed clock edge, after two or four flops.
- **Error:** no check looked at that edge. The structural check only asked whether a reset comes from a reset synchronizer, not from which of its flops.
- **What broke:** nothing in the design. Planted bugs that release reset through one flop, or one clock early, passed the FIFO bench and the structural check.
- **What did not break:** the FIFO itself. 78 of 84 automatically planted bugs were caught, and the other three misses have no visible effect.
- **Why it happened:** simulation has no metastability, so one flop works as well as two there. The purpose of the second flop cannot be seen in the data.
- **Fix:** `sva/reset_sync_sva.sv` counts the clock edges and is bound into every reset synchronizer. All three bugs are caught now, and two of them are in the list that CI plants on every push.
