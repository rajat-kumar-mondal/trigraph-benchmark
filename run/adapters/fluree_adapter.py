# Copyright (c) 2026 Rajat Kumar Mondal. SPDX-License-Identifier: AGPL-3.0-or-later
"""Fluree 4.2.7 adapter (native Rust binary from github.com/fluree/db, run directly).

    python fluree_adapter.py load  STORE_DIR FILE     cut FILE into pieces, fluree init + fluree create from the
                                                      folder of pieces (bulk import), print one JSON line
    python fluree_adapter.py start STORE_DIR          fluree server run on port 8090
    python fluree_adapter.py one   STORE_DIR          run {"sparql","repeats","cap"} from stdin over HTTP
    python fluree_adapter.py stop  STORE_DIR

Settings: --memory-budget-mb 16384 for the import (the default is 80% of RAM), everything else default. Queries go to
the ledger-scoped endpoint /v1/fluree/query/bench:main, which can return TSV, with the line `# PRAGMA union-default-graph: true`
in front, so the default graph is the union of all graphs as in the other stores.

Since 2026-12-15 the file is given to Fluree as a folder of pieces of 5,000,000 lines, cut at line ends by `split`,
with nothing changed. Given the one 9.9 GB WGPB file, `fluree create --from FILE` read 5 of 13 chunks (33.9 of 82.9
million statements) and ended with exit 0 and no warning; from a folder it takes everything (PROTOCOL.md, 2026-12-15).
A folder of files is one of the forms `fluree create --from` documents. This only works for a format with one
statement on a line (N-Triples, N-Quads); another file is given whole, as before. The load time written is the
import alone; the time of cutting is written apart (split_seconds), because it is a step this harness adds. The
number of statements the import reports is written as well, so a short load shows in the load record.
"""
import json
import os
import re
import resource
import shutil
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import server_common as sc  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
FLUREE = os.path.join(HERE, "..", "stores", "fluree", "fluree-db-cli-aarch64-apple-darwin", "fluree")
PORT = 8090
LEDGER = "bench"
NAME = "fluree"
BUDGET_MB = "16384"
PRAGMA = "# PRAGMA union-default-graph: true\n"
PIECE_LINES = os.environ.get("FLUREE_PIECE_LINES", "5000000")     # lines in one piece; the environment variable is for trying


def pieces(store_dir, source):
    """Cut a file with one statement on a line into pieces in a folder beside the database; nothing is changed."""
    ext = os.path.splitext(source)[1]
    folder = store_dir.rstrip("/") + ".pieces"
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(folder)
    subprocess.run(["split", "-l", PIECE_LINES, "-a", "3", os.path.abspath(source), os.path.join(folder, "part-")], check=True)
    names = sorted(os.listdir(folder))
    for n in names:
        os.rename(os.path.join(folder, n), os.path.join(folder, n + ext))
    return folder, len(names)


def load(store_dir, source):
    os.makedirs(store_dir, exist_ok=True)
    store_dir = os.path.abspath(store_dir)
    subprocess.run([FLUREE, "init"], cwd=store_dir, capture_output=True, text=True)
    given, count, split_seconds = os.path.abspath(source), 0, 0.0
    if os.path.splitext(source)[1] in (".nt", ".nq"):
        start = time.perf_counter()
        given, count = pieces(store_dir, source)
        split_seconds = time.perf_counter() - start
    start = time.perf_counter()
    p = subprocess.run([FLUREE, "create", LEDGER, "--from", given, "--memory-budget-mb", BUDGET_MB],
                       cwd=store_dir, capture_output=True, text=True)
    seconds = time.perf_counter() - start
    said = p.stdout + p.stderr
    open(os.path.join(store_dir, "create.log"), "w").write(said)
    if count:
        shutil.rmtree(given, ignore_errors=True)
    if p.returncode:
        raise SystemExit("fluree create failed: " + (p.stderr or p.stdout)[-500:])
    r = resource.getrusage(resource.RUSAGE_CHILDREN)
    imported = re.search(r"Imported ([0-9.]+[KMB]?) flakes", said)
    holds = re.search(r"index holds ([0-9,]+) distinct flakes", said)
    print(json.dumps({"store": NAME, "version": "4.2.7", "file": os.path.basename(source), "load_seconds": round(seconds, 1),
                      "split_seconds": round(split_seconds, 1), "pieces": count,
                      "imported_said": imported.group(1) if imported else None,
                      "rows": int(holds.group(1).replace(",", "")) if holds else None,
                      "load_cpu_seconds": round(r.ru_utime + r.ru_stime, 1), "disk_bytes": sc.folder_bytes(store_dir),
                      "peak_rss_mb": round(r.ru_maxrss / 2 ** 20), "memory_budget_mb": BUDGET_MB}))


def start(store_dir):
    stop(store_dir)
    store_dir = os.path.abspath(store_dir)
    log = open(os.path.join(store_dir, "server.log"), "w")
    env = dict(os.environ)
    if sc.threads() == 1:                            # Rust runtimes: one worker thread; not proven to cover every thread
        env.update(TOKIO_WORKER_THREADS="1", RAYON_NUM_THREADS="1")
    subprocess.Popen([FLUREE, "server", "run", "--listen-addr", "127.0.0.1:%d" % PORT], cwd=store_dir, stdout=log, stderr=log,
                     start_new_session=True, env=env)
    if not sc.wait_for("http://127.0.0.1:%d/health" % PORT):
        raise SystemExit("fluree server did not start, see server.log")
    time.sleep(3)                                    # the server preloads and warms the ledger in the background after it starts
    print(json.dumps({"store": NAME, "pid": sc.pid_on_port(PORT), "port": PORT}))


def stop(store_dir):
    sc.stop_port(PORT)


def one(store_dir):
    sc.run_queries("http://127.0.0.1:%d/v1/fluree/query/%s:main" % (PORT, LEDGER), False, "text/tab-separated-values", {}, PORT,
                   transform=lambda q: PRAGMA + q, raw_content_type="application/sparql-query")


def http(store_dir):
    sc.run_json("http://127.0.0.1:%d/v1/fluree/query/%s:main" % (PORT, LEDGER), PORT, transform=lambda q: PRAGMA + q, body="raw")


if __name__ == "__main__":
    {"load": load, "start": start, "stop": stop, "one": one, "http": http}[sys.argv[1]](*sys.argv[2:])
