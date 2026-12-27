#!/usr/bin/env python3
"""All checks of the multi-clock router: structure, FIFO bench, UVM, planted CDC bugs."""
import argparse, os, re, subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from cdc_check import check, netlist
from common import ROOT, build, run

OUT = ROOT / "build_cdc"
RTL = [l for l in (ROOT / "filelist_cdc.f").read_text().split() if l.startswith("rtl/")]
FIFO_RTL = ["rtl/cdc/cdc_sync2.sv", "rtl/cdc/cdc_reset_sync.sv", "rtl/cdc/cdc_async_fifo.sv"]
# write period, read period in ps: slow to fast, fast to slow, nearly equal, equal
CLOCKS = [(10000, 7300), (3000, 20011), (20011, 3000), (4999, 5003), (5000, 5000), (13337, 4129)]
# Not used here: mode_switch, qos_order, reset_order, perf, hol and load assume that
# all ports share the core's clock. See docs/cdc.md.
TESTS = ["smoke", "random", "error", "lossy", "starvation", "reset", "sideband"]

GRAY_W, GRAY_R = "(wbin_n >> 1) ^ wbin_n", "(rbin_n >> 1) ^ rbin_n"
BINARY = [("cdc_async_fifo", GRAY_W, "wbin_n"), ("cdc_async_fifo", GRAY_R, "rbin_n"),
          ("cdc_async_fifo", "{~rgray_w[AW:AW-1], rgray_w[AW-2:0]}", "{~rgray_w[AW], rgray_w[AW-1:0]}")]
SIM_BUGS = [
  ("pointers cross in binary instead of Gray code", BINARY),
  ("full test inverts one pointer bit instead of two",
   [("cdc_async_fifo", "{~rgray_w[AW:AW-1], rgray_w[AW-2:0]}", "{~rgray_w[AW], rgray_w[AW-1:0]}")]),
  ("ready is high during reset", [("cdc_async_fifo", "wready <= 1'b0;", "wready <= 1'b1;")]),
  ("read pointer moves while the FIFO is empty", [("cdc_async_fifo", "(rvalid && rready)", "(rready)")]),
  ("write pointer moves while the FIFO is full", [("cdc_async_fifo", "(wvalid && wready);\n    wgray_n", "(wvalid);\n    wgray_n")]),
  ("reset is released through one flop instead of two", [("cdc_reset_sync", "stage[STAGES-1]", "stage[STAGES-2]")]),
  ("reset is released one clock early", [("cdc_reset_sync", "stage <= '0;", "stage <= STAGES'(1);")]),
]
STRUCT_BUGS = [
  ("write pointer used without a synchronizer", [("cdc_async_fifo", "rgray_n != wgray_r", "rgray_n != wgray")]),
  ("logic between the source flop and the synchronizer", [("cdc_async_fifo", ".d(wgray)", ".d(wgray_n)")]),
  ("one synchronizer flop instead of two", [("cdc_sync2", "else        q <= meta;\nendmodule", "else        q <= meta;\n  assign early = meta;\nendmodule"),
                                            ("cdc_sync2", "output logic [W-1:0] q\n", "output logic [W-1:0] q, early\n"),
                                            ("cdc_async_fifo", ".q(wgray_r)", ".q(), .early(wgray_r)")]),
  ("core uses the raw reset pin", [("axis_router_cdc", ".rst_n(core_rst_n)", ".rst_n(rst_n)")]),
  ("FIFO reset comes from another clock domain", [("axis_router_cdc", ".rrst_n(m_rst_n)", ".rrst_n(core_fifo_rst_n)")]),
]


def planted(edits, d):
    """Copy the RTL to d with the given replacements; return a path mapping."""
    d.mkdir(parents=True, exist_ok=True)
    text = {f: (ROOT / f).read_text() for f in RTL}
    for mod, old, new in edits:
        f = next(x for x in RTL if Path(x).stem == mod)
        if text[f].count(old) != 1:
            raise SystemExit(f"pattern found {text[f].count(old)} times in {f}: {old}")
        text[f] = text[f].replace(old, new)
    for f, t in text.items():
        (d / Path(f).name).write_text(t)
    return lambda f: d / Path(f).name


def simulator(d, top, files, defines):
    d.mkdir(parents=True, exist_ok=True)
    cmd = ["verilator", "--binary", "--timing", "--assert", "--timescale", "1ns/1ps", "-Wno-fatal", "-Wno-lint", "-Wno-style",
           *defines, *map(str, files), f"tb/cdc/{top}.sv", "--top", top,
           "-CFLAGS", "-O1 -fcoroutines -std=c++20", "--Mdir", str(d / "obj"), "-o", "sim"]
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    if p.returncode:
        raise SystemExit(p.stdout + p.stderr)
    return d / "obj" / "sim"


def sync_model(d, defines):
    """Received values that the source never had: (binary, Gray)."""
    sim = simulator(d, "tb_sync_model", ["rtl/cdc/cdc_sync2.sv"], defines)
    text = subprocess.run([sim, "+verilator+seed+1"], capture_output=True, text=True, timeout=300).stdout
    return tuple(map(int, re.search(r"binary=(\d+) never_existed_gray=(\d+)", text).groups()))


def fifo(d, files):
    """Build the FIFO bench and run it at every clock ratio. Returns (summary lines, first failure)."""
    sim = simulator(d, "tb_async_fifo", [*files, "sva/async_fifo_sva.sv", "sva/reset_sync_sva.sv"], ["+define+CDC_JITTER"])
    lines, bad = [], None
    for w, r in CLOCKS:
        for seed in (1, 2, 3):
            p = subprocess.run([sim, f"+WPS={w}", f"+RPS={r}", f"+verilator+seed+{seed}"], capture_output=True, text=True, timeout=300)
            text = p.stdout + p.stderr
            ok = re.search(r"FIFO_PASS (.*)", text)
            if p.returncode or not ok:
                why = re.search(r"(CDC_\w+|STIMULUS|TIMEOUT)", text)
                bad = bad or (why.group(1) if why else "no clean finish")
            else:
                lines.append(f"  write {w:5d} ps, read {r:5d} ps, seed {seed}: {ok.group(1)}")
        if bad:
            break
    return lines, bad


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=5, help="seeds per UVM test")
    ap.add_argument("--no-uvm", action="store_true")
    a = ap.parse_args()
    OUT.mkdir(exist_ok=True)
    out, failed = [], 0

    errors, found, domains = check(netlist([ROOT / f for f in RTL], OUT))
    failed += len(errors)
    out.append(f"Structure: {len(domains)} clock domains, {len(errors)} violations")
    out += [f"  {n:5d} {k}" for k, n in sorted(found.items())] + [f"  VIOLATION {e}" for e in errors]

    plain, model = sync_model(OUT / "sync_plain", []), sync_model(OUT / "sync_model", ["+define+CDC_JITTER"])
    failed += plain != (0, 0) or model[0] == 0 or model[1] != 0
    out.append("Counter synchronized bit by bit: received values that never existed, of 20000")
    out.append(f"  plain RTL synchronizer      binary {plain[0]:5d}   Gray {plain[1]:5d}")
    out.append(f"  random-delay synchronizer   binary {model[0]:5d}   Gray {model[1]:5d}")

    lines, bad = fifo(OUT / "fifo", FIFO_RTL)
    failed += bad is not None
    out.append(f"FIFO bench: {len(lines)}/{3 * len(CLOCKS)} runs passed" + (f", FAILED {bad}" if bad else ""))
    out += lines

    out.append("Planted CDC bugs")
    for n, (what, edits) in enumerate(SIM_BUGS):
        path = planted(edits, OUT / f"sim_bug{n}")
        bad = fifo(OUT / f"sim_bug{n}", [path(f) for f in FIFO_RTL])[1]
        failed += bad is None
        out.append(f"  {what:52s} " + (f"caught in simulation, {bad}" if bad else "NOT DETECTED"))
    for n, (what, edits) in enumerate(STRUCT_BUGS):
        path = planted(edits, OUT / f"struct_bug{n}")
        e = check(netlist([path(f) for f in RTL], OUT / f"struct_bug{n}"))[0]
        failed += not e
        out.append(f"  {what:52s} " + (f"caught by the structural check, {len(e)} violations" if e else "NOT DETECTED"))

    if not a.no_uvm:
        sim = build(OUT / "uvm", "filelist_cdc.f", ["+define+CDC_JITTER"], top="tb_top_cdc")
        jobs = [(t, s) for t in TESTS for s in range(1, a.seeds + 1)]
        with ThreadPoolExecutor(os.cpu_count()) as pool:
            res = list(pool.map(lambda j: run(sim, *j, OUT / "runs" / f"{j[0]}_{j[1]}"), jobs))
        good = sum(r[0] for r in res)
        packets = sum(int(m.group(1)) for r in res if (m := re.search(r"\[SB\] in=(\d+)", r[2])))
        failed += len(res) - good
        out.append(f"UVM on nine unrelated clocks: {good}/{len(res)} runs passed, {packets} packets checked")
        for t in TESTS:
            mine = [(s, r) for (n, s), r in zip(jobs, res) if n == t]
            bad = [(s, r[1][0]) for s, r in mine if not r[0]]
            out.append(f"  {t:12s} {len(mine) - len(bad)}/{len(mine)}" + (f"  FAILED seeds: {bad}" if bad else ""))
    text = "\n".join(out)
    (OUT / "report.txt").write_text(text + "\n")
    print(text)
    raise SystemExit(1 if failed else 0)
