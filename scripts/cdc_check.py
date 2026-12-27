"""Structural clock domain crossing check on the elaborated netlist (Yosys).

Finds the clock domain of every flop, follows each data input back through the logic
to the flops that feed it, and reports every path that starts in another domain.
A crossing is accepted only if it is one of these:
  sync      flop -> first flop of a cdc_sync2, one to one, no logic in between,
            and that flop feeds only the second flop
  fifo data read port of a cdc_async_fifo memory; the pointers guarantee stable data
  reset     raw rst_n -> asynchronous clear pins inside a cdc_reset_sync only, or the
            output of a core_clk reset synchronizer -> first flop of core_rst_q
An asynchronous clear must come from a reset synchronizer on the same clock.
"""
import json, re, subprocess
from collections import Counter, defaultdict

INPUT_DOMAIN = [(r"s_t(valid|data|keep|last|dest|user)$", "s_clk"), (r"m_tready$", "m_clk"), (r"cfg_lossy$", "core_clk")]


def netlist(files, out):
    js = out / "cdc.json"
    script = (f"read_verilog -sv {' '.join(map(str, files))}; hierarchy -top axis_router_cdc; proc; flatten; "
              f"opt_clean; memory_collect; opt_clean; write_json {js}")
    p = subprocess.run(["yowasp-yosys", "-q", "-p", script], capture_output=True, text=True)
    if p.returncode:
        raise SystemExit(p.stdout + p.stderr)
    return json.loads(js.read_text())["modules"]["axis_router_cdc"]


def check(m, n_ports=4):
    errors, found = [], Counter()
    # A net can have several names after flattening. Prefer the synchronizer's own flop name.
    name = {}
    rank = lambda n: (bool(re.search(r"\.(stage|meta)\[|^core_rst_q\[", n)), n[0] != "$", len(n))
    for net, d in m["netnames"].items():
        for k, b in enumerate(d["bits"]):
            n = f"{net}[{k}]"
            if isinstance(b, int) and (b not in name or rank(n) > rank(name[b])):
                name[b] = n
    # input ports: bit -> (domain, port)
    source, clock = {}, {}
    for port, d in m["ports"].items():
        if d["direction"] != "input":
            continue
        for k, b in enumerate(d["bits"]):
            if port in ("s_clk", "m_clk"):
                clock[b] = f"{port}[{k}]"
            elif port == "core_clk":
                clock[b] = port
            elif port == "rst_n":
                source[b] = ("ASYNC", "rst_n", None)
            else:
                dom = next(v for r, v in INPUT_DOMAIN if re.match(r, port))
                lane = k // (len(d["bits"]) // n_ports) if dom != "core_clk" else 0
                source[b] = (f"{dom}[{lane}]" if dom != "core_clk" else dom, port, None)
    flops, comb, users = [], {}, defaultdict(list)
    for cname, c in m["cells"].items():
        con, typ = c["connections"], c["type"]
        if typ in ("$scopeinfo", "$print", "$check"):
            continue
        if typ.startswith("$mem"):
            wclk = {clock.get(b, "?") for b in con["WR_CLK"]}
            if len(wclk) != 1 or "1" in c["parameters"].get("RD_CLK_ENABLE", "0"):
                errors.append(f"memory {cname}: unsupported clocking")
            dom, mem = wclk.pop(), c["parameters"]["MEMID"].lstrip("\\")
            width, abits = int(c["parameters"]["WIDTH"], 2), int(c["parameters"]["ABITS"], 2)
            for k, b in enumerate(con["RD_DATA"]):
                p = k // width
                comb[b] = ([x for x in con["RD_ADDR"][p * abits:(p + 1) * abits]], (dom, mem, "mem"))
            for pin in ("WR_ADDR", "WR_DATA", "WR_EN"):
                flops += [(cname, dom, pin, b, None, mem) for b in con[pin]]
                for b in con[pin]:
                    users[b].append((cname, pin))
            continue
        if "CLK" in con or typ in ("$dlatch", "$adlatch", "$sr"):
            if "CLK" not in con:
                errors.append(f"latch {cname}")
                continue
            dom = clock.get(con["CLK"][0], "?")
            if dom == "?":
                errors.append(f"flop {name.get(con['Q'][0])}: clock is not a clock port")
            for k, b in enumerate(con["Q"]):
                source[b] = (dom, name.get(b, cname), "flop")
            for pin, bits in con.items():
                if pin in ("CLK", "Q"):
                    continue
                for k, b in enumerate(bits):
                    if isinstance(b, int):
                        users[b].append((cname, pin))
                        tgt = [con["Q"][k]] if pin == "D" else con["Q"]
                        flops += [(cname, dom, pin, b, q, name.get(q, cname)) for q in tgt]
            continue
        ins = [b for p, bits in con.items() if c["port_directions"][p] == "input" for b in bits if isinstance(b, int)]
        for p, bits in con.items():
            if c["port_directions"][p] == "input":
                for b in bits:
                    users[b].append((cname, p))
            else:
                for k, b in enumerate(bits):
                    same = [con[x][k] for x in ("A", "B") if x in con and k < len(con[x])]
                    bitwise = typ in ("$mux", "$and", "$or", "$xor", "$not")
                    use = same + con.get("S", []) if bitwise else ins
                    comb[b] = ([x for x in use if isinstance(x, int)], None)
    cache = {}

    def origins(b):
        """All sequential sources of a net."""
        if b in cache:
            return cache[b]
        seen, todo, res = set(), [b], set()
        while todo:
            x = todo.pop()
            if x in seen:
                continue
            seen.add(x)
            if x in source:
                res.add(source[x])
            elif x in comb:
                if comb[x][1]:
                    res.add(comb[x][1])
                todo += comb[x][0]
            elif x in clock:
                res.add((clock[x], "clock used as data", "clock"))
        cache[b] = res
        return res

    for cname, dom, pin, b, q, target in flops:
        if not isinstance(b, int):
            continue
        for sdom, sname, kind in origins(b):
            in_rst_sync = re.search(r"rst\.stage", target) and "u_" in target
            if pin == "ARST":
                if sname == "rst_n":
                    if in_rst_sync:
                        found["reset pin into a reset synchronizer"] += 1
                    else:
                        errors.append(f"raw rst_n clears {target}")
                elif sdom != dom or "rst.stage" not in sname or b not in source:
                    errors.append(f"{target}: asynchronous clear from {sname} ({sdom})")
                continue
            if re.search(r"rst\.stage", sname) and not re.search(r"rst\.stage", target):
                ok = sdom == dom and pin == "D" and re.match(r"core_rst_q\[0\]", target) and b in source
                if ok:
                    found["synchronized reset into core_rst_q"] += 1
                else:
                    errors.append(f"{target}: uses asserted-asynchronously reset {sname} as data")
                continue
            if sdom == dom:
                continue
            if kind == "mem" and re.search(r"\.u_(in|out)\.mem$", sname):
                found["FIFO data, protected by pointers"] += 1
                continue
            if pin == "D" and re.search(r"\.u_(r2w|w2r)\.meta\[\d+\]$", target):
                if b not in source or kind != "flop":
                    errors.append(f"{target}: logic between {sname} ({sdom}) and the synchronizer")
                elif [u for u in users[q] if u[1] != "D"] or len(users[q]) != 1:
                    errors.append(f"{target}: first synchronizer flop has {len(users[q])} users")
                else:
                    found["pointer bit into a 2-flop synchronizer"] += 1
                continue
            errors.append(f"{target} ({dom}) {pin}: unsynchronized path from {sname} ({sdom})")
    # Output ports must be driven from their own domain.
    for port, d in m["ports"].items():
        if d["direction"] != "output":
            continue
        for k, b in enumerate(d["bits"]):
            lane = k // max(1, len(d["bits"]) // n_ports)
            want = f"s_clk[{lane}]" if port == "s_tready" else f"m_clk[{lane}]" if port.startswith("m_") else "core_clk"
            for sdom, sname, kind in origins(b) if isinstance(b, int) else ():
                if sdom == want:
                    continue
                if kind == "mem" and re.search(r"\.u_out\.mem$", sname):
                    found["FIFO data, protected by pointers"] += 1
                else:
                    errors.append(f"output {port}[{k}] ({want}): driven from {sname} ({sdom})")
    return sorted(set(errors)), found, {x[1] for x in flops}
