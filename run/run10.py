# Copyright (c) 2026 Rajat Kumar Mondal. SPDX-License-Identifier: AGPL-3.0-or-later
"""Harness v10: run a query set against stores over HTTP, as PROTOCOL.md describes. One JSON line per (store, query).

    python3 run10.py RUN_NAME DATASET STORE:STORE_DIR[:python] ... --queries FILE.jsonl
                     [--seed 1] [--session 1] [--threads all|1] [--timeout 120] [--warm 10]

- Every store is asked in the same way: SPARQL Protocol over HTTP on this machine, results as SPARQL JSON, read to the
  last byte (adapters/server_common.run_json). Each store's server is started before its queries and stopped after.
- Order: the order of the stores, and the order of the queries for each store, are shuffled with --seed and written
  to the result file.
- Each query: one first run alone with the time limit; its answer is turned into the canonical form of canonical.py
  and hashed. Then --warm runs in a new client process (3 when the first run took more than SLOW seconds).
- A run that needs longer than --timeout is a timeout, never a time. The server is then started again.
- --threads 1 is the one-thread mode: each adapter limits its store as its file says.
- Before the first store, the machine's state is written down: load averages, thermal state, the busiest processes.
"""
import argparse
import json
import os
import platform
import random
import statistics
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
HTTP_ADAPTER = {"trigraph": "trigraph_http", "oxigraph": "oxigraph_http", "rdf4j": "rdf4j_http"}
STORES = ("trigraph", "oxigraph", "jena", "qlever", "virtuoso", "rdf4j", "fluree", "millenniumdb", "qendpoint", "blazegraph")
SLOW = 10.0


def adapter(name):
    return os.path.join(HERE, "adapters", HTTP_ADAPTER.get(name, name) + "_adapter.py")


def machine_state():
    def sh(cmd):
        return subprocess.run(cmd, capture_output=True, text=True).stdout.strip()
    return {"loadavg": sh(["sysctl", "-n", "vm.loadavg"]), "thermal": sh(["pmset", "-g", "therm"])[-300:],
            "busiest": sh(["ps", "-Ao", "pcpu,rss,comm", "-r"]).splitlines()[:6]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("dataset")
    ap.add_argument("stores", nargs="+", help="name:store_dir[:python]")
    ap.add_argument("--queries", required=True)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--session", type=int, default=1)
    ap.add_argument("--threads", default="all", choices=["all", "1"])
    ap.add_argument("--timeout", type=int, default=120)
    ap.add_argument("--warm", type=int, default=10)
    a = ap.parse_args()
    queries = [json.loads(line) for line in open(a.queries) if line.strip()]
    rng = random.Random(a.seed)
    specs = list(a.stores)
    rng.shuffle(specs)
    env = dict(os.environ)
    if a.threads == "1":
        env["BENCH_THREADS"] = "1"
    os.makedirs(os.path.join(HERE, "results"), exist_ok=True)
    out = os.path.join(HERE, "results", a.run + ".jsonl")
    with open(out, "w") as f:
        meta = {"harness": "v10", "run": a.run, "dataset": a.dataset, "queries": os.path.basename(a.queries), "seed": a.seed,
                "session": a.session, "threads": a.threads, "timeout_s": a.timeout, "warm": a.warm, "slow_s": SLOW,
                "store_order": [s.split(":")[0] for s in specs], "machine": platform.platform(),
                "when": time.strftime("%Y-%m-%d %H:%M:%S"), "state_before": machine_state()}
        f.write(json.dumps({"meta": meta}) + "\n")
        for spec in specs:
            name, store_dir, *py = spec.split(":")
            python = py[0] if py else sys.executable
            script = adapter(name)

            def control(command):
                p = subprocess.run([python, "-B", script, command, store_dir], capture_output=True, text=True, env=env)
                return (p.stdout or p.stderr).strip()[-300:]

            def restart():
                """Start the server again after a timeout or an error. A start that fails is tried again (3 times in
                all, 10 s apart); every attempt is written to the results file, so a failed restart is on record."""
                for attempt in (1, 2, 3):
                    got = control("start")
                    ok = '"pid": ' in got and '"pid": null' not in got
                    f.write(json.dumps({"store": name, "restart": got, "attempt": attempt, "ok": ok}) + "\n")
                    f.flush()
                    if ok:
                        return got
                    time.sleep(10)
                return "RESTART FAILED: " + got
            started = control("start")
            print(name, "start:", started, flush=True)
            f.write(json.dumps({"store": name, "server": started}) + "\n")
            order = list(queries)
            rng.shuffle(order)
            for q in order:
                row = {"store": name, "id": q["id"], "group": q["group"]}

                def call(repeats, digest, limit):
                    job = json.dumps({"sparql": q["sparql"], "repeats": repeats, "hash": digest})
                    p = subprocess.run([python, "-B", script, "http", store_dir], input=job, capture_output=True, text=True,
                                       timeout=limit, env=env)
                    if p.returncode:
                        raise RuntimeError((p.stderr.strip().splitlines() or ["failed"])[-1][:300])
                    return json.loads(p.stdout.strip().splitlines()[-1])
                try:
                    r1 = call(1, True, a.timeout)
                    t1 = r1["times"][0]
                    row.update(first_ms=round(t1 * 1000, 1), first_cpu_ms=round(r1["cpus"][0] * 1000, 1), rows=r1.get("rows"),
                               sha256=r1.get("sha256"), sha256_values=r1.get("sha256_values"),
                               first_row=r1.get("first_row"), blank_nodes=r1.get("blank_nodes"),
                               bytes=r1.get("bytes"))
                    runs = a.warm if t1 <= SLOW else 3
                    per_run = min(a.timeout, max(3 * t1, 5))
                    try:
                        r = call(runs, False, runs * per_run + 30)
                        warm, cpu = r["times"], r["cpus"]
                        row.update(warm_ms=round(statistics.median(warm) * 1000, 1), min_ms=round(min(warm) * 1000, 1),
                                   max_ms=round(max(warm) * 1000, 1), cpu_ms=round(statistics.median(cpu) * 1000, 1),
                                   runs=len(warm), rss_mb=r["rss_mb"])
                    except subprocess.TimeoutExpired:
                        row["warm_timeout"] = True             # a warm run was much slower than the first; reported, not hidden
                        print(name, "restart:", restart(), flush=True)
                except subprocess.TimeoutExpired:
                    row["timeout"] = a.timeout
                    print(name, "restart:", restart(), flush=True)
                except RuntimeError as e:
                    row["error"] = str(e)
                    # The server may have died on this query (a crash or running out of memory). It is started again,
                    # so the error belongs to this query alone and the next queries are asked of a running server.
                    print(name, "restart:", restart(), flush=True)
                f.write(json.dumps(row) + "\n")
                f.flush()
                print(name, q["id"], {k: v for k, v in row.items() if k not in ("store", "id", "group", "first_row", "sha256", "sha256_values")}, flush=True)
            control("stop")
    print("wrote", out)


if __name__ == "__main__":
    main()
