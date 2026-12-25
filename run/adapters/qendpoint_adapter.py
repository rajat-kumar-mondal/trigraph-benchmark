# Copyright (c) 2026 Rajat Kumar Mondal. SPDX-License-Identifier: AGPL-3.0-or-later
"""qEndpoint 2.5.4 adapter (qendpoint.jar from the GitHub release). Harness v10.

    python qendpoint_adapter.py load  STORE_DIR FILE   start the endpoint in STORE_DIR, upload FILE to /api/endpoint/load
    python qendpoint_adapter.py start STORE_DIR        java -jar qendpoint.jar in STORE_DIR, port 1234
    python qendpoint_adapter.py http  STORE_DIR        run {"sparql","repeats","hash"} from stdin over HTTP
    python qendpoint_adapter.py stop  STORE_DIR

Loading is the way the qEndpoint README gives for a dataset without an HDT file: upload it to the running endpoint,
which builds the HDT index. Its data lives in STORE_DIR (the working folder of the endpoint).
Settings: Java 25, -Xmx16g (the 16 GB allowance of PROTOCOL.md; the README's own default is 6G), everything else the
jar's application.properties defaults (port 1234, query timeout 300 s).
One-thread mode: -XX:ActiveProcessorCount=1.
"""
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import server_common as sc  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
STORES = os.path.abspath(os.path.join(HERE, "..", "stores"))
JAVA = os.path.join(STORES, "jdk25", "jdk-25.0.5+8", "Contents", "Home", "bin", "java")
JAR = os.path.join(STORES, "qendpoint", "qendpoint.jar")
PORT = 1234
NAME = "qendpoint"
HEAP = "-Xmx16g"


def start(store_dir):
    stop(store_dir)
    os.makedirs(store_dir, exist_ok=True)
    jvm = [HEAP] + (["-XX:ActiveProcessorCount=1"] if sc.threads() == 1 else [])
    log = open(os.path.abspath(store_dir).rstrip("/") + ".server.log", "a")
    subprocess.Popen([JAVA] + jvm + ["-jar", JAR], cwd=store_dir, stdout=log, stderr=log, start_new_session=True)
    if not sc.wait_for("http://127.0.0.1:%d/api/endpoint/sparql?query=ASK%%7B%%7D" % PORT, 600):
        raise SystemExit("qendpoint did not start, see " + log.name)
    out = {"store": NAME, "version": "2.5.4", "pid": sc.pid_on_port(PORT), "port": PORT, "jvm": " ".join(jvm)}
    if __name__ == "__main__" and sys.argv[1] == "start":
        print(json.dumps(out))
    return out


def load(store_dir, source):
    start(store_dir)
    pid = sc.pid_on_port(PORT)
    cpu0, t0 = sc.cpu_seconds(pid), time.perf_counter()
    p = subprocess.run(["curl", "-sS", "-f", "http://127.0.0.1:%d/api/endpoint/load" % PORT, "-F", "file=@" + os.path.abspath(source)],
                       capture_output=True, text=True)
    seconds, cpu = time.perf_counter() - t0, sc.cpu_seconds(pid) - cpu0
    rss = sc.rss_mb(pid)
    stop(store_dir)
    if p.returncode:
        raise SystemExit("qendpoint load failed: " + (p.stderr or p.stdout)[-400:])
    print(json.dumps({"store": NAME, "version": "2.5.4", "file": os.path.basename(source), "load_seconds": round(seconds, 1),
                      "load_cpu_seconds": round(cpu, 1), "disk_bytes": sc.folder_bytes(store_dir), "rss_mb_after_load": rss,
                      "answer": p.stdout[-300:]}))


def stop(store_dir):
    sc.stop_port(PORT)


def http(store_dir):
    sc.run_json("http://127.0.0.1:%d/api/endpoint/sparql" % PORT, PORT)


if __name__ == "__main__":
    {"load": load, "start": start, "stop": stop, "http": http}[sys.argv[1]](*sys.argv[2:])
