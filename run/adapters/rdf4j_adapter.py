# Copyright (c) 2026 Rajat Kumar Mondal. SPDX-License-Identifier: AGPL-3.0-or-later
"""RDF4J 6.1.0 adapter: a Java program (java/Rdf4jBench.java) against the SDK libraries, one JVM for each call.

    python rdf4j_adapter.py load STORE_DIR FILE     load into a NativeStore, print one JSON line
    python rdf4j_adapter.py one  STORE_DIR          read {"sparql","repeats","cap"} from stdin, run, print one JSON line

Settings: Java 25 (Temurin, RDF4J 6.1.0 needs it), -Xmx16g (v9: -Xmx8g), the RDF4J NativeStore with its default settings. (The LMDB store loaded but failed on reopening
with 'triple-indexes missing in store.properties' in 6.1.0, so it is not used; set RDF4J_STORE=lmdb to try it.) Queries run inside the JVM, so there is no HTTP cost. The default dataset is every
graph, i.e. the union default graph. Timing is taken inside the JVM and leaves out the JVM's start.
"""
import json
import os
import resource
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
STORES = os.path.join(HERE, "..", "stores")
JAVA_HOME = os.path.join(STORES, "jdk25", "jdk-25.0.5+8", "Contents", "Home")
SDK = os.path.join(STORES, "rdf4j", "eclipse-rdf4j-6.1.0", "lib", "*")
CLASSES = os.path.join(STORES, "rdf4j", "classes")
KIND = os.environ.get("RDF4J_STORE", "native")
NAME = "rdf4j"
JVM = ["-Xmx16g", "--add-opens=java.base/java.nio=ALL-UNNAMED", "--add-opens=java.base/sun.nio.ch=ALL-UNNAMED",
       "--enable-native-access=ALL-UNNAMED"]


def classpath():
    return CLASSES + os.pathsep + SDK


def compile_once():
    if os.path.exists(os.path.join(CLASSES, "Rdf4jBench.class")):
        return
    os.makedirs(CLASSES, exist_ok=True)
    p = subprocess.run([os.path.join(JAVA_HOME, "bin", "javac"), "-cp", SDK, "-d", CLASSES, os.path.join(HERE, "java", "Rdf4jBench.java")],
                       capture_output=True, text=True)
    if p.returncode:
        raise SystemExit("javac failed: " + p.stderr[-800:])


def java(args):
    """Run the Java program. Its output goes to a file, not into memory (a debug log of a 10M load is tens of GB); the
    last line that is JSON is the result. Logging is set to warnings only (java/logback.xml)."""
    compile_once()
    out = tempfile.NamedTemporaryFile("w+", suffix=".out", delete=False)
    try:
        code = subprocess.run([os.path.join(JAVA_HOME, "bin", "java")] + JVM + ["-Dlogback.configurationFile=" + os.path.join(HERE, "java", "logback.xml"),
                              "-cp", classpath(), "Rdf4jBench"] + args, stdout=out, stderr=subprocess.DEVNULL).returncode
        out.flush()
        out.seek(0)
        json_line = ""
        for line in out:
            if line.startswith("{"):
                json_line = line.strip()
        return code, json_line
    finally:
        out.close()
        os.unlink(out.name)


def folder_bytes(path):
    return sum(os.path.getsize(os.path.join(d, f)) for d, _, fs in os.walk(path) for f in fs)


def load(store_dir, source):
    os.makedirs(store_dir, exist_ok=True)
    start = time.perf_counter()
    code, result = java(["load", store_dir, source, KIND])
    seconds = time.perf_counter() - start
    if code or not result:
        raise SystemExit("load failed (exit %s)" % code)
    r = resource.getrusage(resource.RUSAGE_CHILDREN)
    print(json.dumps({"store": NAME, "version": "6.1.0", "kind": KIND, "file": os.path.basename(source), "load_seconds": round(seconds, 1),
                      "load_cpu_seconds": round(r.ru_utime + r.ru_stime, 1), "disk_bytes": folder_bytes(store_dir),
                      "peak_rss_mb": round(r.ru_maxrss / 2 ** 20), "statements": result}))


def one(store_dir):
    job = json.loads(sys.stdin.read())
    with tempfile.NamedTemporaryFile("w", suffix=".job", delete=False) as f:
        f.write("%d\n%d\n%s" % (job["repeats"], job["cap"], job["sparql"]))
        path = f.name
    try:
        code, result = java(["one", store_dir, path, KIND])
    finally:
        os.unlink(path)
    if code or not result:
        raise SystemExit("query failed (exit %s)" % code)
    out = json.loads(result)
    out["rss_mb"] = round(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / 2 ** 20)
    print(json.dumps(out))


if __name__ == "__main__":
    {"load": load, "one": one}[sys.argv[1]](*sys.argv[2:])
