#!/usr/bin/env python3
"""RTL to routed layout on SKY130 HD: Yosys synthesis, then OpenROAD.

Needs OpenROAD on PATH (or OPENROAD=<binary>) and PLATFORM pointing at
OpenROAD-flow-scripts/flow/platforms/sky130hd. See pnr/README.md.
"""
import argparse, os, re, shutil, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ap = argparse.ArgumentParser()
ap.add_argument("--arch", choices=["voq", "single"], default="voq")
ap.add_argument("--period", type=float, default=8.0, help="clock period in ns")
ap.add_argument("--util", type=float, default=35, help="core utilization in percent")
ap.add_argument("--synth-only", action="store_true")
ap.add_argument("--resume", action="store_true", help="skip synthesis and continue from the last layout checkpoint")
a = ap.parse_args()

platform = Path(os.environ.get("PLATFORM", ""))
lib = platform / "lib/sky130_fd_sc_hd__tt_025C_1v80.lib"
if not lib.exists():
    sys.exit("Set PLATFORM to the sky130hd platform folder (see pnr/README.md).")
out = ROOT / "build_pnr" / a.arch
out.mkdir(parents=True, exist_ok=True)
shutil.copy(lib, out / "cells.lib")

if a.resume and not (out / "netlist.v").exists():
    sys.exit("Nothing to resume.")
rtl = " ".join(f"rtl/{m}.sv" for m in ("axis_ingress", "axis_ingress_voq", "qos_arbiter", "axis_egress", "axis_router"))
o = out.relative_to(ROOT)
(out / "synth.ys").write_text(f"""
read_liberty -lib {o}/cells.lib
read_verilog -sv {rtl}
hierarchy -top axis_router -chparam VOQ {int(a.arch == 'voq')}
synth -top axis_router -flatten
dfflibmap -liberty {o}/cells.lib
abc -D {int(a.period * 750)} -liberty {o}/cells.lib
splitnets
opt_clean -purge
hilomap -hicell sky130_fd_sc_hd__conb_1 HI -locell sky130_fd_sc_hd__conb_1 LO
rename -top axis_router
check -assert
tee -o {o}/synth_stat.txt stat -liberty {o}/cells.lib
write_verilog -noattr -noexpr -nohex -nodec {o}/netlist.v
""")
if not a.resume:
    yosys = shutil.which("yowasp-yosys") or shutil.which("yosys") or sys.exit("yosys not found")
    subprocess.run([yosys, "-q", "-l", str(o / "synth.log"), str(o / "synth.ys")], cwd=ROOT, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    log = (out / "synth.log").read_text()
    if "conflict" in log or re.search(r"\d'b[01x]*x", (out / "netlist.v").read_text()):
        sys.exit("Synthesis has driver conflicts or undefined constants, see synth.log.")
    print((out / "synth_stat.txt").read_text()[-400:])
    # Functional cell models for gate-level simulation, taken from the same Liberty file.
    (out / "cells.ys").write_text(f"read_liberty -ignore_miss_func {o}/cells.lib\nproc\nwrite_verilog -noattr {o}/cells.v\n")
    subprocess.run([yosys, "-q", str(o / "cells.ys")], cwd=ROOT, check=True)
if a.synth_only:
    sys.exit()

openroad = os.environ.get("OPENROAD") or shutil.which("openroad") or sys.exit("openroad not found")
if not a.resume:
    for name in ("placed.odb", "cts.odb"):
        (out / name).unlink(missing_ok=True)
env = dict(os.environ, PLATFORM=str(platform.resolve()), OUT=str(out), SDC=str(ROOT / "pnr/constraints.sdc"),
           PERIOD=str(a.period), UTIL=str(a.util), DENSITY=str(round(a.util / 100 + 0.15, 2)), SETUP_MARGIN="0.1")
with open(out / "pnr.log", "w") as f:
    rc = subprocess.run([openroad, "-exit", "-threads", str(os.cpu_count()), str(ROOT / "pnr/pnr.tcl")],
                        cwd=out, env=env, stdout=f, stderr=subprocess.STDOUT).returncode
text = (out / "pnr.log").read_text()
if rc or "=== FINAL REPORT ===" not in text:
    sys.exit(f"Place and route failed, see {out}/pnr.log")
report = text[text.index("=== FINAL REPORT ==="):text.index("=== END ===")]
(out / "final.txt").write_text(report)
print(report)
