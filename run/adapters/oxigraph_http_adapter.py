# Copyright (c) 2026 Rajat Kumar Mondal. SPDX-License-Identifier: AGPL-3.0-or-later
"""Oxigraph over HTTP, through the official server binary (oxigraph 0.5.13, aarch64 Apple build). Harness v10.

    python oxigraph_http_adapter.py load  STORE_DIR FILE   oxigraph load (the official bulk loader), then oxigraph
                                                           optimize; print one JSON line
    python oxigraph_http_adapter.py start STORE_DIR        oxigraph serve-read-only --union-default-graph on port 7878
    python oxigraph_http_adapter.py http  STORE_DIR        run {"sparql","repeats","hash"} from stdin over HTTP
    python oxigraph_http_adapter.py stop  STORE_DIR

The database folder has the same format as pyoxigraph 0.5.13, so a folder loaded in process can be served too.
Settings: defaults, plus --union-default-graph (the default graph is every graph, as in the other stores) and a query
timeout. One-thread mode: RAYON_NUM_THREADS=1 (Oxigraph parallel parts use rayon; not proven to cover every thread).

Since 2026-12-15 the load is followed by `oxigraph optimize`, as the loader's own last line advises for a read-heavy
use. The bulk loader leaves the storage files unmerged (83 overlapping files for each index on 81 million triples)
and the read-only server never merges them, so every lookup read through all of them: Oxigraph's times in every run
before that date are far too high (PROTOCOL.md, 2026-12-15). optimize needs a high limit of open files; with 256 it
stops with "Too many open files", written only to the database's LOG, so the limit is raised here and the LOG is read.
The load time written is the bulk load plus optimize; both are also written apart.
"""
import json
import os
import resource
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import server_common as sc  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
OXIGRAPH = os.path.join(HERE, "..", "stores", "oxigraph-server", "oxigraph")
PORT = 7878
NAME = "oxigraph"
TIMEOUT_S = "130"


def load(store_dir, source):
    os.makedirs(store_dir, exist_ok=True)
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    want = 65536 if hard == resource.RLIM_INFINITY else min(65536, hard)
    if soft < want:
        resource.setrlimit(resource.RLIMIT_NOFILE, (want, hard))
    log_path = os.path.join(store_dir, "..", os.path.basename(store_dir) + ".load.log")
    start = time.perf_counter()
    p = subprocess.run([OXIGRAPH, "load", "--location", store_dir, "--file", source], capture_output=True, text=True)
    bulk = time.perf_counter() - start
    open(log_path, "w").write(p.stdout + p.stderr)
    if p.returncode:
        raise SystemExit("oxigraph load failed: " + (p.stderr or p.stdout)[-400:])
    start = time.perf_counter()
    o = subprocess.run([OXIGRAPH, "optimize", "--location", store_dir], capture_output=True, text=True)
    optimize = time.perf_counter() - start
    open(log_path, "a").write("\n--- oxigraph optimize ---\n" + o.stdout + o.stderr)
    storage_log = open(os.path.join(store_dir, "LOG"), errors="replace").read()
    if o.returncode or "Compaction error" in storage_log or "Too many open files" in storage_log:
        raise SystemExit("oxigraph optimize failed: " + (o.stderr or o.stdout or "see the LOG file in the database folder")[-400:])
    r = resource.getrusage(resource.RUSAGE_CHILDREN)
    print(json.dumps({"store": NAME, "version": "0.5.13", "loader": "oxigraph load, then oxigraph optimize",
                      "file": os.path.basename(source), "load_seconds": round(bulk + optimize, 1),
                      "bulk_load_seconds": round(bulk, 1), "optimize_seconds": round(optimize, 1),
                      "load_cpu_seconds": round(r.ru_utime + r.ru_stime, 1),
                      "disk_bytes": sc.folder_bytes(store_dir), "peak_rss_mb": round(r.ru_maxrss / 2 ** 20),
                      "storage_files": sum(1 for f in os.listdir(store_dir) if f.endswith(".sst"))}))


def start(store_dir):
    stop(store_dir)
    env = dict(os.environ)
    if sc.threads() == 1:
        env["RAYON_NUM_THREADS"] = "1"
    log = open(os.path.join(store_dir, "..", os.path.basename(os.path.abspath(store_dir)) + ".server.log"), "w")
    subprocess.Popen([OXIGRAPH, "serve-read-only", "--location", store_dir, "--bind", "127.0.0.1:%d" % PORT,
                      "--union-default-graph", "--timeout-s", TIMEOUT_S], env=env, stdout=log, stderr=log, start_new_session=True)
    if not sc.wait_for("http://127.0.0.1:%d/query?query=ASK%%7B%%7D" % PORT, 300):
        raise SystemExit("oxigraph server did not start")
    print(json.dumps({"store": NAME, "pid": sc.pid_on_port(PORT), "port": PORT, "rayon_threads": env.get("RAYON_NUM_THREADS", "default")}))


def stop(store_dir):
    sc.stop_port(PORT)


def http(store_dir):
    sc.run_json("http://127.0.0.1:%d/query" % PORT, PORT)


if __name__ == "__main__":
    {"load": load, "start": start, "stop": stop, "http": http}[sys.argv[1]](*sys.argv[2:])
