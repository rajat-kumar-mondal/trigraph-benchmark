# Copyright (c) 2026 Rajat Kumar Mondal. SPDX-License-Identifier: AGPL-3.0-or-later
"""One session timed by IGUANA 4.1.1 (github.com/dice-group/IGUANA, a public benchmark runner), store after store.

    python3 iguana_session.py RUN_NAME STORE:STORE_DIR ... --queries FILE.jsonl
                              [--seed 1] [--threads all|1] [--timeout 30] [--passes 10] [--warm 1]

What this file does and what IGUANA does:
- This file starts each store with the store's adapter (the same command run10.py uses), writes IGUANA's
  configuration, runs IGUANA, stops the store, and copies IGUANA's own numbers into one JSON line for each
  (store, query). It measures nothing itself.
- IGUANA sends the queries and measures. One client. --warm passes over all queries that it does not record, then
  --passes recorded passes. A pass asks every query once, in one fixed order. Its clock runs from just before the
  request is sent to the arrival of the last piece of the answer. A query over --timeout is cancelled by IGUANA
  and written as failed; IGUANA goes on with the next query and the store is NOT started again (run10.py does
  start it again; IGUANA has no such step).
- Requests are the same as in run10.py: POST with a url-encoded form and Accept: application/sparql-results+json
  (Virtuoso: the format as a parameter of the address and Accept: */*, as in its adapter).
  Two stores get the lines in front of a query that their adapters put there (stores-setup/iguana_queries.py tells
  which), and Fluree gets the query as the body (application/sparql-query), as in its adapter.
- parseResults is off, as IGUANA's documentation advises for exact timing. So IGUANA records the size of each
  answer in bytes, not its rows. Rows and the comparison of answers between stores stay with run10.py; the sizes
  recorded here are set beside the sizes run10.py recorded for the same store and query.
- Order: the stores, and the queries for each store, are shuffled with --seed in the way of run10.py, so a
  session of this file with a seed has the store order of the run10.py session with that seed.

IGUANA's own result folders are kept untouched under results/iguana/RUN_NAME/STORE/.
"""
import argparse
import collections
import csv
import glob
import hashlib
import json
import os
import platform
import random
import re
import shutil
import statistics
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
JAR = os.path.join(HERE, "tools", "iguana", "iguana.jar")
JAVA = os.environ.get("IGUANA_JAVA", os.path.join(HERE, "stores", "jena", "jdk-21.0.13+9", "Contents", "Home", "bin", "java"))
HTTP_ADAPTER = {"trigraph": "trigraph_http", "oxigraph": "oxigraph_http", "rdf4j": "rdf4j_http"}
JSON = "application/sparql-results+json"
FORM, RAW = "post url-enc query", "post query"
# store: (endpoint, request type, lines in front of a query). Virtuoso answers 406 to the Accept header of SPARQL
# JSON sent by IGUANA; it is asked as its adapter asks it: the format as a parameter and Accept: */*.
ACCEPT = {"virtuoso": "*/*"}
ENDPOINT = {
    "trigraph2": ("http://127.0.0.1:8772/sparql", FORM, ""),
    "oxigraph": ("http://127.0.0.1:7878/query", FORM, ""),
    "jena": ("http://localhost:3030/ds/sparql", FORM, ""),
    "qlever": ("http://localhost:7001/", FORM, ""),
    "virtuoso": ("http://localhost:8890/sparql?format=application%2Fsparql-results%2Bjson", FORM, "virtuoso"),
    "rdf4j": ("http://127.0.0.1:8080/rdf4j-server/repositories/{repo}", FORM, ""),
    "fluree": ("http://127.0.0.1:8090/v1/fluree/query/bench:main", RAW, "fluree"),
    "millenniumdb": ("http://127.0.0.1:1260/sparql", FORM, ""),
    "qendpoint": ("http://127.0.0.1:1234/api/endpoint/sparql", FORM, ""),
    "blazegraph": ("http://127.0.0.1:9999/blazegraph/sparql", FORM, ""),
}


def adapter(name):
    return os.path.join(HERE, "adapters", HTTP_ADAPTER.get(name, name) + "_adapter.py")


def machine_state():
    def sh(cmd):
        return subprocess.run(cmd, capture_output=True, text=True).stdout.strip()
    return {"loadavg": sh(["sysctl", "-n", "vm.loadavg"]), "busiest": sh(["ps", "-Ao", "pcpu,rss,comm", "-r"]).splitlines()[:6]}


def front(kind, store_dir):
    if kind == "fluree":
        return "# PRAGMA union-default-graph: true\n"
    if kind == "virtuoso":
        try:
            system = json.load(open(os.path.join(store_dir, "system_graphs.json")))
        except OSError:
            system = []
        return "".join("define input:default-graph-exclude <%s> define input:named-graph-exclude <%s> " % (g, g) for g in system)
    return ""


def seconds(iso):                                   # PT0.000507291S, PT1M2.5S
    m = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:([\d.]+)S)?", iso)
    return int(m.group(1) or 0) * 3600 + int(m.group(2) or 0) * 60 + float(m.group(3) or 0)


def suite(path, name, endpoint, request, folder, results, timeout, warm, passes, accept=JSON):
    def worker(count):
        return """      - type: SPARQLProtocolWorker
        number: 1
        queries:
          path: "%s"
          format: "folder"
          order: "linear"
        timeout: %ds
        connection: "%s"
        requestType: %s
        acceptHeader: "%s"
        parseResults: false
        completionTarget:
          number: %d
""" % (folder, timeout, name, request, accept, count)
    text = 'datasets:\n  - name: "data"\nconnections:\n  - name: "%s"\n    endpoint: "%s"\n    dataset: "data"\n' % (name, endpoint)
    text += "tasks:\n  - type: stresstest\n"
    if warm:
        text += "    warmupWorkers:\n" + worker(warm)
    text += "    workers:\n" + worker(passes)
    text += 'storages:\n  - type: "csv file"\n    directory: "%s"\n' % results
    open(path, "w").write(text)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("stores", nargs="+", help="name:store_dir[:python]")
    ap.add_argument("--queries", required=True)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--threads", default="all", choices=["all", "1"])
    ap.add_argument("--timeout", type=int, default=30)
    ap.add_argument("--passes", type=int, default=10)
    ap.add_argument("--warm", type=int, default=1)
    a = ap.parse_args()
    queries = [json.loads(line) for line in open(a.queries) if line.strip()]
    rng = random.Random(a.seed)
    specs = list(a.stores)
    rng.shuffle(specs)
    env = dict(os.environ)
    if a.threads == "1":
        env["BENCH_THREADS"] = "1"
    work = os.path.join(HERE, "results", "iguana", a.run)
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work)
    out = os.path.join(HERE, "results", a.run + ".jsonl")
    java = subprocess.run([JAVA, "-version"], capture_output=True, text=True)
    with open(out, "w") as f:
        meta = {"harness": "IGUANA 4.1.1", "jar_sha256": hashlib.sha256(open(JAR, "rb").read()).hexdigest(),
                "java": (java.stderr or java.stdout).splitlines()[0], "run": a.run, "queries": os.path.basename(a.queries),
                "seed": a.seed, "threads": a.threads, "timeout_s": a.timeout, "warm_passes": a.warm, "passes": a.passes,
                "clients": 1, "parse_results": False, "store_order": [s.split(":")[0] for s in specs],
                "machine": platform.platform(), "when": time.strftime("%Y-%m-%d %H:%M:%S"), "state_before": machine_state()}
        f.write(json.dumps({"meta": meta}) + "\n")
        for spec in specs:
            name, store_dir, *py = spec.split(":")
            python = py[0] if py else sys.executable

            def control(command):
                p = subprocess.run([python, "-B", adapter(name), command, store_dir], capture_output=True, text=True, env=env)
                return (p.stdout or p.stderr).strip()[-300:]
            endpoint, request, kind = ENDPOINT[name]
            endpoint = endpoint.replace("{repo}", os.path.basename(os.path.abspath(store_dir)))
            order = list(queries)
            rng.shuffle(order)
            base = os.path.join(work, name)
            folder = os.path.join(base, "queries")
            os.makedirs(folder)
            lines = front(kind, store_dir)
            for n, q in enumerate(order):
                with open(os.path.join(folder, "q%04d.rq" % n), "w") as g:
                    g.write(q["sparql"] if "GRAPH <" in q["sparql"] and kind == "virtuoso" else lines + q["sparql"])
            ids = [q["id"] for q in order]
            open(os.path.join(base, "query-order.txt"), "w").write("\n".join(ids) + "\n")
            suite(os.path.join(base, "suite.yml"), name, endpoint, request, folder, os.path.join(base, "results"),
                  a.timeout, a.warm, a.passes, ACCEPT.get(name, JSON))
            started = control("start")
            print(name, "start:", started, flush=True)
            f.write(json.dumps({"store": name, "server": started, "endpoint": endpoint, "request": request}) + "\n")
            begin = time.perf_counter()
            wall = (a.warm + a.passes) * len(order) * a.timeout + 600
            try:
                p = subprocess.run([JAVA, "-jar", JAR, "suite.yml"], cwd=base, capture_output=True, text=True, timeout=wall)
                open(os.path.join(base, "iguana.out"), "w").write(p.stdout + p.stderr)
                state = {"exit": p.returncode}
            except subprocess.TimeoutExpired:
                state = {"exit": None, "stopped_after_s": wall}
            state.update(store=name, iguana_seconds=round(time.perf_counter() - begin, 1))
            control("stop")
            runs = collections.defaultdict(list)
            for path in glob.glob(os.path.join(base, "results", "suite-*", "task-0", "each-execution-worker-0.csv")):
                for r in csv.DictReader(open(path)):
                    runs[ids[int(r["queryID"])]].append(r)
            f.write(json.dumps(dict(state, queries_with_runs=len(runs))) + "\n")
            for q in order:
                rs = runs.get(q["id"], [])
                ok = [seconds(r["time"]) * 1000 for r in rs if r["success"] == "true"]
                row = {"store": name, "id": q["id"], "group": q["group"], "runs": len(rs), "ok": len(ok),
                       "failed": len(rs) - len(ok), "codes": sorted({r["code"] for r in rs if r["success"] != "true"}),
                       "http": sorted({r["httpCode"] for r in rs}), "bytes": sorted({int(r["resultSize"]) for r in rs if r["success"] == "true"})}
                if ok:
                    row.update(median_ms=round(statistics.median(ok), 3), min_ms=round(min(ok), 3), max_ms=round(max(ok), 3),
                               times_ms=[round(t, 3) for t in ok])
                f.write(json.dumps(row) + "\n")
            f.flush()
            done = [statistics.median(seconds(r["time"]) * 1000 for r in rs if r["success"] == "true")
                    for rs in runs.values() if any(r["success"] == "true" for r in rs)]
            print(name, state, "queries with a time:", len(done), "middle ms:", round(statistics.median(done), 3) if done else None, flush=True)
    print("wrote", out)


if __name__ == "__main__":
    main()
