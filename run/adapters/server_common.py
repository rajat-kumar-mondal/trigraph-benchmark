# Copyright (c) 2026 Rajat Kumar Mondal. SPDX-License-Identifier: AGPL-3.0-or-later
"""Helpers shared by the adapters of stores that answer over HTTP.

run_json is the harness v10 way of asking (SPARQL JSON, full-result hash). run_queries is the older TSV way that made
the v9 results; it is kept so those runs can be repeated."""
import os
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import json


def pid_on_port(port):
    out = subprocess.run(["lsof", "-ti", "tcp:%d" % port, "-sTCP:LISTEN"], capture_output=True, text=True).stdout.split()
    return int(out[0]) if out else None


def cpu_seconds(pid):
    """CPU seconds a process has used so far, from ps (hundredths of a second)."""
    t = subprocess.run(["ps", "-o", "time=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
    secs = 0.0
    for x in t.replace("-", ":").split(":"):
        secs = secs * 60 + float(x)
    return secs


def rss_mb(pid):
    kb = subprocess.run(["ps", "-o", "rss=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
    return round(int(kb) / 1024) if kb else 0


def folder_bytes(path):
    return sum(os.path.getsize(os.path.join(d, f)) for d, _, fs in os.walk(path) for f in fs)


def wait_for(url, seconds=120):
    for _ in range(int(seconds * 2)):
        try:
            urllib.request.urlopen(url, timeout=2)
            return True
        except OSError:
            time.sleep(0.5)
        except Exception:
            return True                                  # answered, but with an HTTP error: the server is up
    return False


def alive(pid):
    """True while the process exists (also while it is still exiting)."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    # a child of this process that has ended stays as a zombie until it is collected
    state = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
    return bool(state) and not state.startswith("Z")


def stop_port(port):
    """Stop the server on a port and return only when its process is gone and the port is free.

    A server that held much memory can take long to exit after the signal. Its port may look free before the process
    has gone, and a new server started in that moment fails to bind (PROTOCOL.md, 2026-12-09). So this waits for the
    process itself: 30 s after SIGTERM, then SIGKILL and up to 120 s more."""
    pid = pid_on_port(port)
    if not pid:
        return
    os.kill(pid, 15)
    for _ in range(100):
        if not alive(pid):
            break
        time.sleep(0.3)
    else:
        try:
            os.kill(pid, 9)
        except ProcessLookupError:
            pass
        for _ in range(400):
            if not alive(pid):
                break
            time.sleep(0.3)
    for _ in range(100):
        if not pid_on_port(port):
            return
        time.sleep(0.3)


JSON = "application/sparql-results+json"


def threads():
    """1 in the one-thread mode of PROTOCOL.md section 4 (BENCH_THREADS=1), else None for the store's default."""
    t = os.environ.get("BENCH_THREADS")
    return int(t) if t else None


def run_json(url, port, transform=None, extra=None, body="form", accept=JSON, headers=None):
    """The way every store is asked in harness v10 (PROTOCOL.md section 3).

    Reads {"sparql", "repeats", "hash"} from stdin. Each run is one HTTP request with Accept: SPARQL JSON results; its time
    runs until the last byte of the answer has arrived. When "hash" is true, the body of the first run is turned into the
    canonical form of canonical.py after the clock has stopped, and its row count and sha256 are returned.
    body: "form" (POST application/x-www-form-urlencoded), "raw" (POST application/sparql-query) or "get".
    cpu is the CPU time of the server process during the run."""
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
    import canonical
    job = json.loads(sys.stdin.read())
    query = transform(job["sparql"]) if transform else job["sparql"]
    pid = pid_on_port(port)
    if not pid:
        raise SystemExit("no server is listening on port %d" % port)
    times, cpus, sizes, result = [], [], [], None
    for i in range(job["repeats"]):
        h = {"Accept": accept}
        h.update(headers or {})
        if body == "raw":
            req = urllib.request.Request(url + ("?" + urllib.parse.urlencode(extra) if extra else ""), query.encode("utf-8"),
                                         dict(h, **{"Content-Type": "application/sparql-query"}))
        elif body == "get":
            req = urllib.request.Request(url + "?" + urllib.parse.urlencode(dict(extra or {}, query=query)), headers=h)
        else:
            req = urllib.request.Request(url, urllib.parse.urlencode(dict(extra or {}, query=query)).encode(),
                                         dict(h, **{"Content-Type": "application/x-www-form-urlencoded"}))
        cpu0, start = cpu_seconds(pid), time.perf_counter()
        with urllib.request.urlopen(req, timeout=900) as resp:
            data = resp.read()
        times.append(time.perf_counter() - start)
        cpus.append(cpu_seconds(pid) - cpu0)
        sizes.append(len(data))
        if i == 0 and job.get("hash"):
            result = canonical.canonical(data)
    out = {"times": times, "cpus": cpus, "bytes": sizes[0], "rss_mb": rss_mb(pid)}
    if result:
        out.update(rows=result["rows"], sha256=result["sha256"], sha256_values=result["sha256_values"],
                   first_row=result["first_row"], blank_nodes=result["blank_nodes"])
    print(json.dumps(out))


def run_queries(url, method_get, accept, extra, port, transform=None, raw_content_type=None):
    """Read {"sparql","repeats","cap"} from stdin, run the query over HTTP, print one JSON line. Rows are the lines of
    the TSV answer after the header, so the server writes every row as text. cpu is the server process's CPU time."""
    job = json.loads(sys.stdin.read())
    if transform:
        job["sparql"] = transform(job["sparql"])
    pid = pid_on_port(port)
    times, cpus, rows, capped, first = [], [], 0, False, ""
    for _ in range(job["repeats"]):
        cpu0, start = cpu_seconds(pid), time.perf_counter()
        params = dict(extra, query=job["sparql"])
        if raw_content_type:                             # the query is the body of the request, as it is
            req = urllib.request.Request(url, job["sparql"].encode("utf-8"), {"Accept": accept, "Content-Type": raw_content_type})
        elif method_get:
            req = urllib.request.Request(url + "?" + urllib.parse.urlencode(params), headers={"Accept": accept})
        else:
            req = urllib.request.Request(url, urllib.parse.urlencode(params).encode(), {"Accept": accept, "Content-Type": "application/x-www-form-urlencoded"})
        n = -1
        with urllib.request.urlopen(req, timeout=600) as resp:
            for _line in resp:
                n += 1
                if n == 1 and not first:                 # n is 0 on the header line, 1 on the first row
                    first = _line.decode("utf-8", "replace").rstrip("\n")[:200]
                if n >= job["cap"]:
                    capped = True
                    break
        times.append(time.perf_counter() - start)
        cpus.append(cpu_seconds(pid) - cpu0)
        rows = max(n, 0)
    print(json.dumps({"times": times, "cpus": cpus, "rows": rows, "capped": capped, "first_row": first, "rss_mb": rss_mb(pid)}))
