# Copyright (c) 2026 Rajat Kumar Mondal. SPDX-License-Identifier: AGPL-3.0-or-later
"""Apache Jena TDB2 adapter. Loads with tdb2.tdbloader and answers over HTTP through Fuseki.

    python jena_adapter.py load  STORE_DIR FILE     load with tdb2.tdbloader, print one JSON line
    python jena_adapter.py start STORE_DIR          start Fuseki on STORE_DIR (port 3030), wait until it answers
    python jena_adapter.py one   STORE_DIR          read {"sparql","repeats","cap"} from stdin, run over HTTP, print one JSON line
    python jena_adapter.py stop  STORE_DIR          stop Fuseki

Settings (written down on purpose): Java 21 (Temurin), -Xmx16g (v9: -Xmx8g), default Fuseki and TDB2 settings, the default graph
is the union of all named graphs (tdb2:unionDefaultGraph); N-Triples files are loaded into the graph urn:benchmark:default. Results are asked for as TSV text and counted line by line, so
the server writes every row as text. The time includes the HTTP round trip on this machine. cpu_ms is the CPU time of
the Fuseki process during the query (read from ps, hundredths of a second).
"""
import json
import os
import resource
import subprocess
import sys
import time
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import server_common as sc  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
JENA_DIR = os.path.join(HERE, "..", "stores", "jena")
JAVA_HOME = os.path.join(JENA_DIR, "jdk-21.0.13+9", "Contents", "Home")
JENA = os.path.join(JENA_DIR, "apache-jena-6.2.0", "bin")
FUSEKI = os.path.join(JENA_DIR, "apache-jena-fuseki-6.2.0", "fuseki-server")
PORT = 3030
HEAP = "-Xmx16g"                 # v9 runs used -Xmx8g; v10 uses the 16 GB allowance of PROTOCOL.md
NAME = "jena"
ENV = dict(os.environ, JAVA_HOME=JAVA_HOME, JVM_ARGS=HEAP)


def folder_bytes(path):
    return sum(os.path.getsize(os.path.join(d, f)) for d, _, fs in os.walk(path) for f in fs)


def load(store_dir, source):
    start = time.perf_counter()
    cmd = [os.path.join(JENA, "tdb2.tdbloader"), "--loc", store_dir]
    if not source.endswith(".nq"):          # plain triples go into a named graph: with unionDefaultGraph the true default graph is not visible
        cmd += ["--graph", "urn:benchmark:default"]
    p = subprocess.run(cmd + [source], env=ENV, capture_output=True, text=True)
    seconds = time.perf_counter() - start
    if p.returncode:
        raise SystemExit("tdbloader failed: " + p.stderr[-400:])
    r = resource.getrusage(resource.RUSAGE_CHILDREN)
    print(json.dumps({"store": NAME, "version": "6.2.0", "file": os.path.basename(source), "load_seconds": round(seconds, 1),
                      "load_cpu_seconds": round(r.ru_utime + r.ru_stime, 1), "disk_bytes": folder_bytes(store_dir),
                      "peak_rss_mb": round(r.ru_maxrss / 2 ** 20), "heap": HEAP}))


def _pid():
    out = subprocess.run(["lsof", "-ti", "tcp:%d" % PORT, "-sTCP:LISTEN"], capture_output=True, text=True).stdout.split()
    return int(out[0]) if out else None


def _cpu(pid):
    """CPU seconds used so far by a process, from ps (hundredths of a second)."""
    t = subprocess.run(["ps", "-o", "time=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
    parts = t.replace("-", ":").split(":")
    secs = 0.0
    for x in parts:
        secs = secs * 60 + float(x)
    return secs


def _rss_mb(pid):
    kb = subprocess.run(["ps", "-o", "rss=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
    return round(int(kb) / 1024) if kb else 0


def start(store_dir):
    stop(store_dir)
    env = dict(ENV)
    if sc.threads() == 1:                            # one-thread mode: the JVM sees one processor
        env["JVM_ARGS"] = HEAP + " -XX:ActiveProcessorCount=1"
    log = open(os.path.join(store_dir, "fuseki.log"), "w")
    config = os.path.join(store_dir, "fuseki-config.ttl")
    with open(config, "w") as f:                    # one query endpoint over the TDB2 store, default graph = union of all graphs
        f.write("""@prefix fuseki: <http://jena.apache.org/fuseki#> .
@prefix tdb2:   <http://jena.apache.org/2016/tdb#> .
<#service> a fuseki:Service ;
    fuseki:name "ds" ;
    fuseki:endpoint [ fuseki:operation fuseki:query ; fuseki:name "sparql" ] ;
    fuseki:dataset <#dataset> .
<#dataset> a tdb2:DatasetTDB2 ;
    tdb2:location "%s" ;
    tdb2:unionDefaultGraph true .
""" % os.path.abspath(store_dir))
    subprocess.Popen([FUSEKI, "--config", config, "--port", str(PORT)], env=env, stdout=log, stderr=log, start_new_session=True)
    for _ in range(120):
        try:
            if urllib.request.urlopen("http://localhost:%d/$/ping" % PORT, timeout=2).status == 200:
                break
        except OSError:
            time.sleep(0.5)
    else:
        raise SystemExit("Fuseki did not start, see fuseki.log")
    print(json.dumps({"store": NAME, "pid": _pid(), "port": PORT, "heap": HEAP, "jvm_args": env["JVM_ARGS"]}))


def http(store_dir):
    sc.run_json("http://localhost:%d/ds/sparql" % PORT, PORT)


def stop(store_dir):
    pid = _pid()
    if pid:
        os.kill(pid, 15)
        for _ in range(50):
            if not _pid():
                break
            time.sleep(0.2)


def one(store_dir):
    job = json.loads(sys.stdin.read())
    pid = _pid()
    url = "http://localhost:%d/ds/sparql" % PORT
    body = urllib.parse.urlencode({"query": job["sparql"]}).encode()
    times, cpus, rows, capped, first = [], [], 0, False, ""
    for _ in range(job["repeats"]):
        cpu0, start = _cpu(pid), time.perf_counter()
        req = urllib.request.Request(url, body, {"Accept": "text/tab-separated-values", "Content-Type": "application/x-www-form-urlencoded"})
        n = -1                                              # the first line holds the variable names
        with urllib.request.urlopen(req, timeout=600) as resp:
            for _line in resp:
                n += 1
                if n == 1 and not first:                 # n is 0 on the header line, 1 on the first row
                    first = _line.decode("utf-8", "replace").rstrip("\n")[:200]
                if n >= job["cap"]:
                    capped = True
                    break
        times.append(time.perf_counter() - start)
        cpus.append(_cpu(pid) - cpu0)
        rows = max(n, 0)
    print(json.dumps({"times": times, "cpus": cpus, "rows": rows, "capped": capped, "first_row": first, "rss_mb": _rss_mb(pid)}))


if __name__ == "__main__":
    {"load": load, "start": start, "stop": stop, "one": one, "http": http}[sys.argv[1]](*sys.argv[2:])
