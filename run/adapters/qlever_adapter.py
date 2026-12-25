# Copyright (c) 2026 Rajat Kumar Mondal. SPDX-License-Identifier: AGPL-3.0-or-later
"""QLever 0.6.0 adapter (native macOS arm64 build from packages.qlever.dev, run directly, not through the qlever tool).

    python qlever_adapter.py load  STORE_DIR FILE     build the index with qlever-index, print one JSON line
    python qlever_adapter.py start STORE_DIR          start qlever-server on port 7001
    python qlever_adapter.py one   STORE_DIR          run {"sparql","repeats","cap"} from stdin over HTTP
    python qlever_adapter.py stop  STORE_DIR

Settings: qlever-server -m 16GB (memory for queries), the result cache is switched OFF (-c 0B) so repeated runs are
not answered from it, query timeout 60 s, one query at a time. Index with default settings and parallel parsing.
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
BIN = os.path.join(HERE, "..", "stores", "qlever")
PORT = 7001
NAME = "qlever"
SERVER_OPTS = ["-m", "16GB", "-c", "0B", "-s", "60s", "-j", "1", "-n"]


def load(store_dir, source):
    os.makedirs(store_dir, exist_ok=True)
    fmt = "nq" if source.endswith(".nq") else "nt"
    base = os.path.join(store_dir, "index")
    start = time.perf_counter()
    p = subprocess.run([os.path.join(BIN, "qlever-index"), "-i", base, "-f", source, "-F", fmt, "-g", "-"], capture_output=True, text=True)
    seconds = time.perf_counter() - start
    open(os.path.join(store_dir, "index.log"), "w").write(p.stdout + p.stderr)
    if p.returncode:
        raise SystemExit("qlever-index failed: " + (p.stderr or p.stdout)[-400:])
    r = resource.getrusage(resource.RUSAGE_CHILDREN)
    print(json.dumps({"store": NAME, "version": "0.6.0", "file": os.path.basename(source), "load_seconds": round(seconds, 1),
                      "load_cpu_seconds": round(r.ru_utime + r.ru_stime, 1), "disk_bytes": sc.folder_bytes(store_dir),
                      "peak_rss_mb": round(r.ru_maxrss / 2 ** 20)}))


def start(store_dir):
    stop(store_dir)
    log = open(os.path.join(store_dir, "server.log"), "w")
    env = dict(os.environ)
    if sc.threads() == 1:                            # -j 1 is already one query at a time; OpenMP parts get one thread too
        env["OMP_NUM_THREADS"] = "1"
    subprocess.Popen([os.path.join(BIN, "qlever-server"), "-i", os.path.join(store_dir, "index"), "-p", str(PORT)] + SERVER_OPTS,
                     stdout=log, stderr=log, start_new_session=True, env=env)
    if not sc.wait_for("http://localhost:%d/ping" % PORT):
        raise SystemExit("qlever-server did not start, see server.log")
    print(json.dumps({"store": NAME, "pid": sc.pid_on_port(PORT), "port": PORT, "options": " ".join(SERVER_OPTS),
                      "omp_threads": env.get("OMP_NUM_THREADS", "default")}))


def http(store_dir):
    sc.run_json("http://localhost:%d/" % PORT, PORT)


def stop(store_dir):
    sc.stop_port(PORT)


def one(store_dir):
    sc.run_queries("http://localhost:%d/" % PORT, False, "text/tab-separated-values", {}, PORT)


if __name__ == "__main__":
    {"load": load, "start": start, "stop": stop, "one": one, "http": http}[sys.argv[1]](*sys.argv[2:])
