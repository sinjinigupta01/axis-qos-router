#!/usr/bin/env python3
"""Run every test with several seeds, then merge and report coverage."""
import argparse, os, time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from common import ROOT, TESTS, build, run


def merge(files):
    pts = defaultdict(int)
    for f in files:
        for line in open(f, encoding="latin1"):
            if line.startswith("C '"):
                key, count = line[3:].rsplit("' ", 1)
                pts[key] += int(count)
    return pts


def coverage_report(files):
    fields = lambda k: dict(x.split("\x02", 1) for x in k.split("\x01") if "\x02" in x)
    func, code, props = defaultdict(lambda: [0, 0, []]), defaultdict(lambda: [0, 0, []]), {}
    for key, count in merge(files).items():
        f = fields(key)
        kind, src = f.get("t", ""), f.get("f", "")
        if kind == "covergroup":
            name = f["h"].split("::")[-1]
            slot = func[".".join(name.split(".")[-3:-1])]
            label = f.get("b") or f.get("B") or name
        elif src.startswith("rtl/"):
            slot, label = code[kind.split("_")[-1]], f"{src}:{f.get('l')} {f.get('o', '')}"
        elif src.startswith("sva/") and kind == "user":
            props[(f["h"].split("tb_top.")[-1])] = count
            continue
        else:
            continue
        slot[0] += count > 0
        slot[1] += 1
        if not count:
            slot[2].append(label)
    out = ["Functional coverage (bins hit / total)"]
    hit = tot = 0
    for name in sorted(func):
        h, t, miss = func[name]
        hit, tot = hit + h, tot + t
        out.append(f"  {name:34s} {h:4d}/{t:<4d} {100*h/t:6.1f}%" + (f"  missing: {', '.join(miss[:6])}" if miss else ""))
    out.append(f"  {'TOTAL':34s} {hit:4d}/{tot:<4d} {100*hit/tot:6.1f}%")
    out.append("RTL code coverage (points hit / total)")
    for name in sorted(code):
        h, t, miss = code[name]
        out.append(f"  {name:34s} {h:4d}/{t:<4d} {100*h/t:6.1f}%")
        if name != "toggle":
            out += [f"      not hit: {m}" for m in miss]
    out.append("Cover properties")
    out += [f"  {k:60s} {v}" for k, v in sorted(props.items())]
    return "\n".join(out)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=5)
    ap.add_argument("--tests", nargs="*", default=TESTS)
    ap.add_argument("--arch", choices=["voq", "single"], default="voq", help="ingress architecture")
    ap.add_argument("--no-build", action="store_true")
    a = ap.parse_args()
    out = ROOT / f"build_{a.arch}"
    sim = out / "sim" if a.no_build else build(out, "filelist.f", [f"-GVOQ={int(a.arch == 'voq')}"])
    jobs = [(t, s) for t in a.tests for s in range(1, a.seeds + 1)]
    t0 = time.time()
    with ThreadPoolExecutor(os.cpu_count()) as pool:
        res = list(pool.map(lambda j: run(sim, j[0], j[1], out / "runs" / f"{j[0]}_{j[1]}"), jobs))
    lines, failed = [], 0
    for t in a.tests:
        mine = [(s, r) for (n, s), r in zip(jobs, res) if n == t]
        bad = [(s, r[1][0]) for s, r in mine if not r[0]]
        failed += len(bad)
        lines.append(f"  {t:14s} {len(mine) - len(bad)}/{len(mine)} passed" + (f"  FAILED seeds: {bad}" if bad else ""))
    lines.insert(0, f"Regression ({a.arch}): {len(jobs) - failed}/{len(jobs)} passed in {time.time() - t0:.0f} s")
    lines.append(coverage_report([p for t, s in jobs if (p := out / "runs" / f"{t}_{s}" / "coverage.dat").exists()]))
    text = "\n".join(lines)
    (out / "report.txt").write_text(text + "\n")
    print(text)
    raise SystemExit(1 if failed else 0)
