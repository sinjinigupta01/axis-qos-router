#!/usr/bin/env python3
"""Gate-level simulation: the same UVM tests on the synthesized (or routed) netlist.

Zero-delay functional simulation. The white-box checkers are bound to RTL modules,
so here the scoreboard and the pin-level protocol assertions do the checking.
"""
import argparse, os
from concurrent.futures import ThreadPoolExecutor
from common import ROOT, TESTS, build, run

ap = argparse.ArgumentParser()
ap.add_argument("--netlist", default="netlist.v", help="file in build_pnr/voq")
ap.add_argument("--seeds", type=int, default=2)
ap.add_argument("--no-build", action="store_true")
a = ap.parse_args()
pnr, out = ROOT / "build_pnr/voq", ROOT / "build_gls"
out.mkdir(exist_ok=True)
rest = [l for l in (ROOT / "filelist.f").read_text().splitlines() if l.startswith(("tb/", "+incdir")) or "protocol" in l]
(out / "filelist.f").write_text("\n".join(["+define+GLS", str(pnr / "cells.v"), str(pnr / a.netlist)] + rest) + "\n")
sim = out / "sim" if a.no_build else build(out, out / "filelist.f", coverage=False)
jobs = [(t, s) for t in TESTS if t != "load" for s in range(1, a.seeds + 1)]
with ThreadPoolExecutor(os.cpu_count()) as pool:
    res = list(pool.map(lambda j: run(sim, *j, out / "runs" / f"{j[0]}_{j[1]}", timeout=1200), jobs))
bad = [(j, r[1][:3]) for j, r in zip(jobs, res) if not r[0]]
text = f"Gate-level simulation of {a.netlist}: {len(jobs) - len(bad)}/{len(jobs)} runs pass" + "".join(f"\n  FAILED {b}" for b in bad)
(out / "report.txt").write_text(text + "\n")
print(text)
raise SystemExit(bool(bad))
