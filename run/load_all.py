# Copyright (c) 2026 Rajat Kumar Mondal. SPDX-License-Identifier: AGPL-3.0-or-later
"""Load one data file into several stores, one after another, each with a time limit. One JSON line per store.

    python3 load_all.py LOG.jsonl FILE DB_NAME HOURS store[:python] ...

Each store's adapter "load" command runs in a child process; a load that needs more than HOURS is stopped and
written down as a timeout, and a load that fails is written down with its last error line. Nothing else runs on the
machine during a load (PROTOCOL.md section 6). The database goes to stores/NAME/db/DB_NAME.
"""
import json
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
LOADER = {"oxigraph": "oxigraph_http"}          # Oxigraph is loaded with the official CLI loader; the others with their adapter


def main(log, source, db, hours, specs):
    for spec in specs:
        name, *py = spec.split(":")
        python = py[0] if py else sys.executable
        store_dir = os.path.join(HERE, "stores", name, "db", db)
        if os.path.exists(store_dir):
            shutil.rmtree(store_dir)
        os.makedirs(os.path.dirname(store_dir), exist_ok=True)
        script = os.path.join(HERE, "adapters", LOADER.get(name, name) + "_adapter.py")
        row = {"store": name, "db": db, "file": os.path.basename(source), "when": time.strftime("%Y-%m-%d %H:%M:%S")}
        start = time.perf_counter()
        try:
            p = subprocess.run([python, "-B", script, "load", store_dir, source], capture_output=True, text=True,
                               timeout=hours * 3600)
            if p.returncode:
                row["error"] = ((p.stderr or p.stdout).strip().splitlines() or ["failed"])[-1][:300]
            else:
                row.update(json.loads(p.stdout.strip().splitlines()[-1]))
        except subprocess.TimeoutExpired:
            row["timeout_hours"] = hours
            subprocess.run([python, "-B", script, "stop", store_dir], capture_output=True, text=True)
        row["wall_seconds"] = round(time.perf_counter() - start, 1)
        with open(log, "a") as f:
            f.write(json.dumps(row) + "\n")
        print(json.dumps(row), flush=True)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3], float(sys.argv[4]), sys.argv[5:])
