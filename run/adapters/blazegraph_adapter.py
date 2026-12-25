# Copyright (c) 2026 Rajat Kumar Mondal. SPDX-License-Identifier: AGPL-3.0-or-later
"""Blazegraph 2.1.6 RC adapter (blazegraph.jar from the GitHub release; the project is archived, last release Feb 2020). Harness v10.

    python blazegraph_adapter.py load  STORE_DIR FILE   start the server in STORE_DIR, SPARQL LOAD <file:FILE>, print one JSON line
    python blazegraph_adapter.py start STORE_DIR        java -jar blazegraph.jar in STORE_DIR, port 9999
    python blazegraph_adapter.py http  STORE_DIR        run {"sparql","repeats","hash"} from stdin over HTTP
    python blazegraph_adapter.py stop  STORE_DIR

The journal (blazegraph.jnl) is created in STORE_DIR, the working folder, with the jar's default namespace "kb" and
its default properties. Loading is one SPARQL UPDATE LOAD request to the server. Settings: Java 25 (the jar also
runs on it), -Xmx16g (the 16 GB allowance of PROTOCOL.md; Blazegraph's own guidance prefers smaller heaps), everything
else default. One-thread mode: -XX:ActiveProcessorCount=1.
"""
import json
import os
import subprocess
import sys
import time
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import server_common as sc  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
STORES = os.path.abspath(os.path.join(HERE, "..", "stores"))
JAVA = os.path.join(STORES, "jdk25", "jdk-25.0.5+8", "Contents", "Home", "bin", "java")
JAR = os.path.join(STORES, "blazegraph", "blazegraph.jar")
PORT = 9999
NAME = "blazegraph"
HEAP = "-Xmx16g"
URL = "http://127.0.0.1:%d/blazegraph/sparql" % PORT


def start(store_dir):
    stop(store_dir)
    os.makedirs(store_dir, exist_ok=True)
    jvm = ["-server", HEAP, "-Djetty.port=%d" % PORT] + (["-XX:ActiveProcessorCount=1"] if sc.threads() == 1 else [])
    log = open(os.path.abspath(store_dir).rstrip("/") + ".server.log", "a")
    subprocess.Popen([JAVA] + jvm + ["-jar", JAR], cwd=store_dir, stdout=log, stderr=log, start_new_session=True)
    if not sc.wait_for(URL + "?query=ASK%7B%7D", 600):
        raise SystemExit("blazegraph did not start, see " + log.name)
    out = {"store": NAME, "version": "2.1.6 RC", "pid": sc.pid_on_port(PORT), "port": PORT, "jvm": " ".join(jvm)}
    if __name__ == "__main__" and sys.argv[1] == "start":
        print(json.dumps(out))
    return out


def load(store_dir, source):
    start(store_dir)
    pid = sc.pid_on_port(PORT)
    cpu0, t0 = sc.cpu_seconds(pid), time.perf_counter()
    body = urllib.parse.urlencode({"update": "LOAD <file://%s>" % os.path.abspath(source)}).encode()
    req = urllib.request.Request(URL, body, {"Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=24 * 3600) as resp:
        answer = resp.read().decode("utf-8", "replace")
    seconds, cpu = time.perf_counter() - t0, sc.cpu_seconds(pid) - cpu0
    rss = sc.rss_mb(pid)
    stop(store_dir)
    print(json.dumps({"store": NAME, "version": "2.1.6 RC", "file": os.path.basename(source), "load_seconds": round(seconds, 1),
                      "load_cpu_seconds": round(cpu, 1), "disk_bytes": sc.folder_bytes(store_dir), "rss_mb_after_load": rss,
                      "answer": answer[-300:]}))


def stop(store_dir):
    sc.stop_port(PORT)


def http(store_dir):
    sc.run_json(URL, PORT)


if __name__ == "__main__":
    {"load": load, "start": start, "stop": stop, "http": http}[sys.argv[1]](*sys.argv[2:])
