"""Shared helpers: build the simulator, run one test, decide pass or fail."""
import os, re, subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TESTS = ["smoke", "random", "error", "lossy", "mode_switch", "qos_order", "starvation", "reset", "reset_order", "sideband", "perf", "hol", "load"]


def build(outdir, filelist, extra=(), coverage=True, top="tb_top"):
    uvm = os.environ.get("UVM_HOME")
    if not uvm or not Path(uvm, "uvm_pkg.sv").exists():
        raise SystemExit("Set UVM_HOME to the src folder of the Verilator-ready UVM library (see README).")
    cmd = ["verilator", "--binary", "--timing", "--assert", *(["--coverage"] if coverage else []), "-j", str(os.cpu_count()),
           "--timescale", "1ns/1ps", "-Wno-fatal", "-Wno-lint", "-Wno-style",
           "+define+UVM_NO_DPI", f"+incdir+{uvm}", f"{uvm}/uvm_pkg.sv", *extra, "-f", str(filelist),
           "--top", top, "-CFLAGS", "-O1 -fcoroutines -std=c++20", "--Mdir", str(outdir), "-o", "sim"]
    Path(outdir).mkdir(parents=True, exist_ok=True)
    with open(Path(outdir, "build.log"), "w") as log:
        if subprocess.run(cmd, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT).returncode:
            raise SystemExit(f"Build failed, see {outdir}/build.log")
    return Path(outdir, "sim")


def run(sim, test, seed, rundir, plusargs=(), timeout=300):
    """Run one simulation. Returns (passed, [check ids that fired], log text)."""
    rundir = Path(rundir)
    rundir.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env.setdefault("VERILATOR_SOLVER", "z3 --in")
    cmd = [str(Path(sim).resolve()), f"+UVM_TESTNAME={test}_test", f"+verilator+seed+{seed}",
           "+UVM_NO_RELNOTES", *plusargs]
    try:
        p = subprocess.run(cmd, cwd=rundir, env=env, capture_output=True, text=True, timeout=timeout)
        text, rc = p.stdout + p.stderr, p.returncode
    except subprocess.TimeoutExpired:
        text, rc = "TIMEOUT\n", -1
    (rundir / "sim.log").write_text(text)
    ids = re.findall(r"^UVM_(?:ERROR|FATAL) (?!:).*?\[(\w[\w/]*)\]", text, re.M)
    finished = re.search(r"^UVM_ERROR :\s+0$", text, re.M) and re.search(r"^UVM_FATAL :\s+0$", text, re.M)
    if not finished and not ids:
        ids = ["NO_CLEAN_FINISH"]
    return rc == 0 and bool(finished) and not ids, ids, text
