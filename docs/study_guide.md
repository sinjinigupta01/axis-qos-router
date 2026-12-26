# Study guide

Work through this before presenting the project as yours. Read in this order: `rtl/axis_ingress.sv`, `rtl/axis_ingress_voq.sv`, `rtl/qos_arbiter.sv`, `rtl/axis_egress.sv`, `tb/router_scoreboard.svh`, `sva/ingress_checker.sv`.

## Questions to answer without notes

1. **Why two write pointers in the single-queue ingress?** `wr_spec` moves with every beat, `wr_commit` only when a packet is good. Dropping is `wr_spec <= wr_commit`, one cycle for any length.
2. **Why must DEPTH be at least MAX_BEATS?** In lossless mode a packet is read only once complete. If it could not fit, `tready` would stay low forever: deadlock.
3. **Why latch `cfg_lossy` per packet?** A mode change in the middle of a packet could otherwise drop a packet that was accepted under a no-drop promise.
4. **Where does the 94.2% come from?** `busy` clears with the last beat and the next cycle arbitrates, so each packet costs one idle cycle: 16/17 = 94.1%. The last packet has no gap after it, giving 1600/1699.
5. **Why is the worst case 11 lost grants?** 8 to become urgent, then at most the 3 other ports go first in round-robin.
6. **Why is `tvalid` registered?** AXI4-Stream forbids waiting for `tready` before raising `tvalid`, and the register cuts the path through the crossbar.
7. **How does the scoreboard handle overflow drops, which depend on exact timing?** It only decides whether a drop is legal (lossy mode). Whether it happened in the right cycle is checked by the cycle-accurate ingress checker.
8. **100% functional coverage: is it bug free?** No. Coverage says the situations occurred, not that the checks work. That is why the mutation test exists.
9. **Why linked lists instead of four separate FIFOs?** Four FIFOs that each hold a 16-beat packet need at least 64 beats. The shared buffer stays at 32 and gives space to whichever queue needs it. The cost is a next pointer per slot, a free map and four read ports.
10. **What is the hardest corner case in the linked list?** A packet is appended in the same cycle in which the queue's last packet leaves. The link write goes to a slot that is being freed, so the new packet must become the head directly.
11. **How is a drop done in one cycle?** `cur_mask` marks the slots of the packet being received. Clearing them in `used` frees them all at once.
12. **Why does 16-beat traffic gain least from virtual queues?** The buffer holds two such packets, so there is rarely another packet to serve.
13. **Why did the counters disappear in synthesis?** See "A bug that simulation could not show" in the README. Lesson: check the flip-flop count and read synthesis warnings.
14. **What would you do next?** A per-output cap in the shared buffer, one read port per input with a matching scheduler (iSLIP) to save area, removing the idle cycle, a formal proof of the arbiter bound.

## Exercises to make it yours

1. Remove the idle cycle between packets, update `perf_test`, and measure the new rate.
2. Add a fifth outcome code (for example a per-port enable) through RTL, scoreboard and coverage.
3. Write three new entries for `scripts/mutate.py`. Try to find one the testbench misses, then fix the testbench.
4. Add a per-output cap to the shared buffer so that one stalled output cannot fill it, and show the effect with a new test.
