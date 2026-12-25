# Copyright (c) 2026 Rajat Kumar Mondal. SPDX-License-Identifier: AGPL-3.0-or-later
"""MillenniumDB adapter (built from source, commit 1d928c3 of 16 Nov 2026, Release build). Harness v10.

    python millenniumdb_adapter.py load  STORE_DIR FILE   mdb import FILE STORE_DIR, print one JSON line
    python millenniumdb_adapter.py start STORE_DIR        mdb server STORE_DIR on port 1260
    python millenniumdb_adapter.py http  STORE_DIR        run {"sparql","repeats","hash"} from stdin over HTTP
    python millenniumdb_adapter.py stop  STORE_DIR

Build: the project's own steps (Boost 1.82 headers in third_party/, cmake Release), with its documented switch
NO_MDB_CLI, because the interactive client needs a newer ncurses than macOS has. The server is not affected.
Import: default options (2 GB string buffer, 4 B+tree permutations). MillenniumDB imports triple formats only
(.nt, .ttl), so it takes part only in runs on data without named graphs.
Server memory, the 16 GB allowance of PROTOCOL.md split over its documented options: --versioned-buffer 9GB (pages),
--strings-static 4GB, --strings-dynamic 1GB, tensor buffers at their default 1 GB + 1 GB (the defaults are 1 GB pages,
1 GB + 1 GB strings). Query timeout 130 s (the harness limit is 120 s). Browser interface off.
One-thread mode: --threads 1.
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
MDB = os.path.join(HERE, "..", "stores", "millenniumdb", "install", "bin", "mdb")
PORT = 1260
NAME = "millenniumdb"
MEMORY = ["--versioned-buffer", "9GB", "--strings-static", "4GB", "--strings-dynamic", "1GB"]


def load(store_dir, source):
    start = time.perf_counter()
    p = subprocess.run([MDB, "import", source, store_dir], capture_output=True, text=True)
    seconds = time.perf_counter() - start
    open(store_dir.rstrip("/") + ".import.log", "w").write(p.stdout + p.stderr)
    if p.returncode:
        raise SystemExit("mdb import failed: " + (p.stderr or p.stdout)[-400:])
    r = resource.getrusage(resource.RUSAGE_CHILDREN)
    print(json.dumps({"store": NAME, "version": "1.0.0 (1d928c3)", "file": os.path.basename(source), "load_seconds": round(seconds, 1),
                      "load_cpu_seconds": round(r.ru_utime + r.ru_stime, 1), "disk_bytes": sc.folder_bytes(store_dir),
                      "peak_rss_mb": round(r.ru_maxrss / 2 ** 20)}))


def start(store_dir):
    stop(store_dir)
    opts = ["-p", str(PORT), "--browser", "false", "-t", "130"] + MEMORY
    if sc.threads() == 1:
        opts += ["--threads", "1"]
    log = open(store_dir.rstrip("/") + ".server.log", "w")
    subprocess.Popen([MDB, "server", store_dir] + opts, stdout=log, stderr=log, start_new_session=True)
    if not sc.wait_for("http://127.0.0.1:%d/sparql?query=ASK%%7B%%7D" % PORT, 600):
        raise SystemExit("mdb server did not start, see " + log.name)
    print(json.dumps({"store": NAME, "pid": sc.pid_on_port(PORT), "port": PORT, "options": " ".join(opts)}))


def stop(store_dir):
    sc.stop_port(PORT)


def http(store_dir):
    sc.run_json("http://127.0.0.1:%d/sparql" % PORT, PORT)


if __name__ == "__main__":
    {"load": load, "start": start, "stop": stop, "http": http}[sys.argv[1]](*sys.argv[2:])
