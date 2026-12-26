#!/usr/bin/env python3
"""Mutation test: does the testbench notice when the RTL is wrong?

Each entry swaps one piece of correct RTL for a realistic bug. All bugs are
compiled into one simulator per architecture behind +MUT=<n>; the RTL in rtl/ is never touched.
"""
import argparse, os
from concurrent.futures import ThreadPoolExecutor
from common import ROOT, TESTS, build, run

E, S = "expr", "stmt"
MUTANTS = [
  ("axis_ingress", E, "(occ == (AW+1)'(DEPTH))", "(occ == (AW+1)'(DEPTH-1))", "beat FIFO reports full one entry early"),
  ("axis_ingress", E, "desc_occ == (PW+1)'(DESC_DEPTH)", "1'b0", "descriptor FIFO full is ignored"),
  ("axis_ingress", E, "in_pkt ? lossy_q : cfg_lossy", "cfg_lossy", "drop mode not latched at start of packet"),
  ("axis_ingress", E, "s_tdest >= DEST_W'(N)", "s_tdest > DEST_W'(N)", "first illegal destination accepted"),
  ("axis_ingress", E, "beat_cnt == CW'(MAX_BEATS - 1)", "beat_cnt == CW'(MAX_BEATS)", "oversize limit off by one"),
  ("axis_ingress", S, "wr_spec  <= wr_commit;", "wr_spec <= wr_spec;", "dropped packet not rolled back"),
  ("axis_ingress", S, "if (s_tlast) dropping <= 1'b0;", "dropping <= dropping;", "drop state never ends"),
  ("axis_ingress", S, "dropping  <= 1'b0;", "dropping <= dropping;", "drop state survives reset"),
  ("axis_ingress", S, "in_pkt    <= 1'b0;", "in_pkt <= in_pkt;", "packet state survives reset"),
  ("axis_ingress", E, "bad_dest ? EVT_BAD_DEST : oversize ? EVT_OVERSIZE : EVT_FULL",
                      "bad_dest ? EVT_BAD_DEST : blocked ? EVT_FULL : EVT_OVERSIZE", "wrong reason when oversize and full coincide"),
  ("axis_ingress", E, "in_pkt ? {dest_q, qos_q} : {s_tdest, s_tuser}", "{dest_q, qos_q}", "one-beat packet uses the previous destination"),
  ("axis_ingress", E, "{s_tlast, s_tkeep, s_tdata}", "{s_tlast, {KW{1'b1}}, s_tdata}", "tkeep lost in the FIFO"),
  ("axis_ingress", S, "rd_ptr  <= '0;", "rd_ptr <= rd_ptr;", "read pointer survives reset"),
  ("axis_ingress", E, "ready_en && (dropping || lossy || !blocked)", "(dropping || lossy || !blocked)", "tready high during reset"),
  ("qos_arbiter",  E, "{1'b0, qos[i]}", "{(QOS_W+1){1'b0}}", "priority ignored"),
  ("qos_arbiter",  E, "lost[i] == SW'(STARVE_LIMIT)", "1'b0", "starvation guard disabled"),
  ("qos_arbiter",  S, "rr_ptr <= gnt_idx + 1'b1;", "rr_ptr <= rr_ptr;", "round-robin pointer stuck"),
  ("qos_arbiter",  S, "lost[i] <= '0;", "lost[i] <= lost[i];", "winner keeps its starvation count"),
  ("axis_egress",  E, "busy && (!m_tvalid || m_tready)", "busy", "output overwritten while stalled"),
  ("axis_egress",  E, "qos[gnt_idx]", "qos[0]", "output QoS taken from port 0"),
  ("axis_egress",  S, "m_tid    <= src_q;", "m_tid <= gnt_idx;", "source id from the wrong register"),
  ("axis_egress",  S, "if (rd_last[src_q]) busy <= 1'b0;", "busy <= 1'b0;", "arbitration in the middle of a packet"),
  ("axis_router",  E, "evt_code[i] == 2'(c)", "evt_code[i] == 2'(c) && c != 3", "overflow drops not counted"),
  ("axis_ingress", E, "head_dest == DEST_W'(o)", "head_dest[0] == (o % 2 == 1)", "only one destination bit decoded"),
  ("axis_router",  E, "in_qos[i][o]", "in_qos[o][i]", "QoS crossbar indices swapped"),
  ("axis_ingress_voq", E, "&used", "&used[DEPTH-1:1]", "shared buffer reports full one slot early"),
  ("axis_ingress_voq", S, "used_next = used_next & ~cur_mask;", ";", "slots of a dropped packet never freed"),
  ("axis_ingress_voq", S, "if (rd_pop[o]) freed[head[o]] = 1'b1;", "if (rd_pop[o]) freed = DEPTH'(1) << head[o];", "slot leaked when two outputs read together"),
  ("axis_ingress_voq", E, "(pkts[o] == (AW+1)'(1) && pop_last[o])", "1'b0", "packet lost when its queue empties the same cycle"),
  ("axis_ingress_voq", E, "pkts[dest] != '0", "pkts[dest] > (AW+1)'(1)", "missing link behind a single waiting packet"),
  ("axis_ingress_voq", S, "if (push[o]) tail[o] <= alloc;", "if (push[o]) tail[o] <= first;", "tail points at the first beat, not the last"),
  ("axis_ingress_voq", S, "cur_mask  <= '0;", "cur_mask <= cur_mask;", "partial-packet mask survives reset"),
  ("axis_ingress_voq", S, "used      <= '0;", "used <= used;", "slots stay allocated after reset"),
  ("axis_ingress_voq", E, "in_pkt ? qos_q : s_tuser", "qos_q", "one-beat packet uses the previous QoS"),
  ("axis_ingress_voq", E, "in_pkt ? lossy_q : cfg_lossy", "cfg_lossy", "drop mode not latched at start of packet"),
  ("axis_ingress_voq", E, "s_tdest >= DEST_W'(N)", "s_tdest > DEST_W'(N)", "first illegal destination accepted"),
  ("axis_ingress_voq", E, "beat_cnt == CW'(MAX_BEATS - 1)", "beat_cnt == CW'(MAX_BEATS)", "oversize limit off by one"),
  ("axis_ingress_voq", S, "dropping  <= 1'b0;", "dropping <= dropping;", "drop state survives reset"),
]


def instrument(outdir):
    rtl = outdir / "rtl"
    rtl.mkdir(parents=True, exist_ok=True)
    text = {f.stem: f.read_text() for f in (ROOT / "rtl").glob("*.sv")}
    for n, (mod, kind, old, new, _) in enumerate(MUTANTS, 1):
        if text[mod].count(old) != 1:
            raise SystemExit(f"mutant {n}: pattern found {text[mod].count(old)} times in {mod}.sv")
        if kind == E:
            repl = f"((mut_pkg::id == {n}) ? ({new}) : ({old}))"
        else:
            repl = f"begin if (mut_pkg::id == {n}) begin {new} end else begin {old} end end"
        text[mod] = text[mod].replace(old, repl)
    text["axis_router"] = text["axis_router"].replace("  // Ingress side is indexed",
        "  initial void'($value$plusargs(\"MUT=%d\", mut_pkg::id));\n  // Ingress side is indexed", 1)
    (rtl / "mut_pkg.sv").write_text("package mut_pkg;\n  int id = 0;\nendpackage\n")
    for mod, t in text.items():
        (rtl / f"{mod}.sv").write_text(t)
    lines = (ROOT / "filelist.f").read_text().replace("rtl/", f"{rtl}/")
    (outdir / "filelist.f").write_text(f"{rtl}/mut_pkg.sv\n" + lines)
    return outdir / "filelist.f"


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-build", action="store_true")
    ap.add_argument("--seeds", type=int, default=2)
    a = ap.parse_args()
    out = ROOT / "build_mut"
    fl = instrument(out)
    # Bugs in the single-queue ingress need that architecture; all others use the default.
    arch = ["single" if m[0] == "axis_ingress" else "voq" for m in MUTANTS]
    sims = {k: out / k / "sim" if a.no_build else build(out / k, fl, [f"-GVOQ={int(k == 'voq')}"]) for k in ("voq", "single")}
    tests = [t for t in TESTS if t != "load"]          # load_test only measures throughput

    def judge(n):
        for seed in range(1, a.seeds + 1):
            for t in tests:
                ok, ids, _ = run(sims[arch[n - 1]], t, seed, out / "runs" / f"m{n}", [f"+MUT={n}", "+UVM_MAX_QUIT_COUNT=5"])
                if not ok:
                    return t, ids[0]
        return None

    for k, sim in sims.items():
        base = [t for t in tests if not run(sim, t, 1, out / "runs" / f"clean_{k}")[0]]
        if base:
            raise SystemExit(f"Unmodified RTL ({k}) fails {base}; fix that first.")
    with ThreadPoolExecutor(os.cpu_count()) as pool:
        res = list(pool.map(judge, range(1, len(MUTANTS) + 1)))
    lines = [f"Mutation test: {sum(r is not None for r in res)}/{len(res)} planted bugs detected (unmodified RTL passes)"]
    for n, (m, r) in enumerate(zip(MUTANTS, res), 1):
        lines.append(f"  {n:2d} {m[0]:17s} {m[4]:49s} " + (f"caught by {r[0]}_test, {r[1]}" if r else "NOT DETECTED"))
    text = "\n".join(lines)
    (out / "report.txt").write_text(text + "\n")
    print(text)
    raise SystemExit(0 if all(res) else 1)
