# Copyright (c) 2026 Rajat Kumar Mondal. SPDX-License-Identifier: AGPL-3.0-or-later
"""TriGraph 0.2.0 (Rust core, Python package) over HTTP. Harness v10.

    python trigraph2_adapter.py load  STORE_DIR FILE   build the database folder, print one JSON line
    python trigraph2_adapter.py start STORE_DIR        python -m trigraph serve on port 8772
    python trigraph2_adapter.py http  STORE_DIR        run {"sparql","repeats","hash"} from stdin over HTTP
    python trigraph2_adapter.py stop  STORE_DIR

TriGraph 0.2.x lives in ../../trigraph-0.2.0, or in the folder TRIGRAPH2_HOME names, with its own virtual environment
(Rust core built by maturin). The version written into the results is the one the package reports. Up to
build 0.2.9 the server answers each query on one thread. From 0.2.10 a query may use every core (the default), and
the one-thread mode starts the server with --threads 1. A build before 0.2.10 does not know that option, so it
cannot be started in the one-thread mode by this file.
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
# The folder of the build under test: ../../trigraph-0.2.0, or what the environment variable TRIGRAPH2_HOME names (a
# run script sets it to the frozen build of that run and writes the build's hash into its log).
HOME = os.path.abspath(os.environ.get("TRIGRAPH2_HOME") or os.path.join(HERE, "..", "..", "trigraph-0.2.0"))
PYTHON = os.path.join(HOME, ".venv", "bin", "python")
PORT = 8772
NAME = "trigraph2"


def version():
    """The version the installed package itself reports."""
    p = subprocess.run([PYTHON, "-c", "import trigraph; print(trigraph.__version__)"], capture_output=True, text=True, cwd=HOME)
    return p.stdout.strip() or "unknown"


def load(store_dir, source):
    start = time.perf_counter()
    p = subprocess.run([PYTHON, "-m", "trigraph", "build", source, store_dir], capture_output=True, text=True, cwd=HOME)
    seconds = time.perf_counter() - start
    if p.returncode:
        raise SystemExit("trigraph2 build failed: " + (p.stderr or p.stdout)[-400:])
    r = resource.getrusage(resource.RUSAGE_CHILDREN)
    built = json.loads(p.stdout.strip().splitlines()[-1])
    print(json.dumps({"store": NAME, "version": version(), "file": os.path.basename(source), "rows": built["quads"],
                      "load_seconds": round(seconds, 1), "load_cpu_seconds": round(r.ru_utime + r.ru_stime, 1),
                      "disk_bytes": sc.folder_bytes(store_dir), "peak_rss_mb": round(r.ru_maxrss / 2 ** 20),
                      "rejected": len(built["rejected"])}))


def start(store_dir):
    stop(store_dir)
    log = open(os.path.join(store_dir, "..", os.path.basename(os.path.abspath(store_dir)) + ".server.log"), "w")
    one = ["--threads", "1"] if sc.threads() == 1 else []
    subprocess.Popen([PYTHON, "-m", "trigraph", "serve", os.path.abspath(store_dir), "--port", str(PORT)] + one, cwd=HOME,
                     stdout=log, stderr=log, start_new_session=True)
    if not sc.wait_for("http://127.0.0.1:%d/sparql?query=ASK%%7B%%7D" % PORT, 300):
        raise SystemExit("trigraph2 server did not start")
    print(json.dumps({"store": NAME, "pid": sc.pid_on_port(PORT), "port": PORT, "version": version()}))


def stop(store_dir):
    sc.stop_port(PORT)


def http(store_dir):
    sc.run_json("http://127.0.0.1:%d/sparql" % PORT, PORT)


if __name__ == "__main__":
    {"load": load, "start": start, "stop": stop, "http": http}[sys.argv[1]](*sys.argv[2:])
