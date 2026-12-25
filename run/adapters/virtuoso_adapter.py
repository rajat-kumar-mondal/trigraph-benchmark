# Copyright (c) 2026 Rajat Kumar Mondal. SPDX-License-Identifier: AGPL-3.0-or-later
"""Virtuoso Open Source 7.2.17 adapter (Homebrew build, native arm64).

    python virtuoso_adapter.py load  STORE_DIR FILE   create the database, bulk load FILE, checkpoint, print one JSON line
    python virtuoso_adapter.py start STORE_DIR        start virtuoso-t (SQL port 1111, HTTP port 8890)
    python virtuoso_adapter.py one   STORE_DIR        run {"sparql","repeats","cap"} from stdin over HTTP
    python virtuoso_adapter.py stop  STORE_DIR

Settings, changed from the template that ships with the formula (which has NumberOfBuffers 10000, "very little memory"):
NumberOfBuffers 1360000 and MaxDirtyBuffers 1000000 (the values Virtuoso's documentation gives for 16 GB, about 11 GB of
buffers), ResultSetMaxRows 1000000000 and MaxQueryExecutionTime 60 s in [SPARQL]. Everything else is the template.
A query without FROM reads all graphs, which is the union default graph the other stores use. Virtuoso's own system
graphs (listed from the empty database in system_graphs.json) are excluded with define input:default-graph-exclude and
define input:named-graph-exclude, so the data is the same as in the other stores. A query that names a graph (GRAPH <iri>) gets no pragma: with it Virtuoso
returns no rows, and a named graph cannot be a system graph anyway.
N-Quads keep their own graph. N-Triples are loaded into the graph urn:benchmark:default.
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

BREW = "/opt/homebrew/Cellar/virtuoso/7.2.17"
TEMPLATE = BREW + "/var/lib/virtuoso/db/virtuoso.ini"
VT = "/opt/homebrew/bin/virtuoso-t"
ISQL = "/opt/homebrew/bin/isql"
HTTP_PORT, SQL_PORT = 8890, 1111
NAME = "virtuoso"
LOADERS = 4                                          # parallel rdf_loader_run() sessions, as Virtuoso's bulk load guide suggests


def write_ini(store_dir, data_dir):
    text = open(TEMPLATE).read()
    text = text.replace(BREW + "/var/lib/virtuoso/db", os.path.abspath(store_dir))
    text = re.sub(r"(?m)^NumberOfBuffers\s*=.*$", "NumberOfBuffers = 1360000", text)
    text = re.sub(r"(?m)^MaxDirtyBuffers\s*=.*$", "MaxDirtyBuffers = 1000000", text)
    text = re.sub(r"(?m)^DirsAllowed\s*=\s*(.*)$", lambda m: "DirsAllowed = %s, %s" % (m.group(1).strip(), os.path.abspath(data_dir)), text, count=1)
    text = re.sub(r"(?m)^;ResultSetMaxRows.*$", "ResultSetMaxRows = 1000000000", text)
    text = re.sub(r"(?m)^;MaxQueryExecutionTime.*$", "MaxQueryExecutionTime = 60", text)
    open(os.path.join(store_dir, "virtuoso.ini"), "w").write(text)


MARK = "   ; bench one-thread mode"
OFF = ";bench-off "


def set_threads(store_dir, threads):
    """One-thread mode: ThreadsPerQuery = 1 in [Parameters]. Without it the template's own setting is restored."""
    ini = os.path.join(store_dir, "virtuoso.ini")
    lines = [x for x in open(ini).read().split("\n") if not x.endswith(MARK)]
    lines = [x[len(OFF):] if x.startswith(OFF) else x for x in lines]
    if threads == 1:
        lines = [OFF + x if re.match(r"\s*ThreadsPerQuery\s*=", x) else x for x in lines]
        at = lines.index("[Parameters]") + 1
        lines.insert(at, "ThreadsPerQuery = 1" + MARK)
    open(ini, "w").write("\n".join(lines))


def isql(statement, timeout=None):
    return subprocess.run([ISQL, str(SQL_PORT), "dba", "dba", "exec=" + statement], capture_output=True, text=True, timeout=timeout)


def boot(store_dir):
    stop(store_dir)
    store_dir = os.path.abspath(store_dir)
    subprocess.Popen([VT, "-f", "-c", os.path.join(store_dir, "virtuoso.ini")], cwd=store_dir, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    for _ in range(240):
        if sc.pid_on_port(SQL_PORT) and sc.pid_on_port(HTTP_PORT):
            return sc.pid_on_port(SQL_PORT)
        time.sleep(0.5)
    raise SystemExit("virtuoso-t did not start, see virtuoso.log")


def load(store_dir, source):
    os.makedirs(store_dir, exist_ok=True)
    write_ini(store_dir, os.path.dirname(os.path.abspath(source)))
    pid = boot(store_dir)
    # Virtuoso keeps system graphs of its own (DAV, virtrdf and others). Note them now, before any data is loaded, so that
    # queries can leave them out and every store answers over the same data.
    found = isql("sparql select distinct ?g where { graph ?g { ?s ?p ?o } };").stdout.split()
    json.dump(sorted({x for x in found if x.startswith(("http:", "https:", "urn:", "nodeID:", "file:"))}), open(os.path.join(store_dir, "system_graphs.json"), "w"))
    cpu0, start = sc.cpu_seconds(pid), time.perf_counter()
    directory, name = os.path.dirname(os.path.abspath(source)), os.path.basename(source)
    graph = "urn:benchmark:default"
    p = isql("ld_dir('%s', '%s', '%s');" % (directory, name, graph))
    runners = [subprocess.Popen([ISQL, str(SQL_PORT), "dba", "dba", "exec=rdf_loader_run();"], stdout=subprocess.PIPE, stderr=subprocess.PIPE) for _ in range(LOADERS)]
    for r in runners:
        r.wait()
    isql("checkpoint;")
    seconds, cpu = time.perf_counter() - start, sc.cpu_seconds(pid) - cpu0
    state = isql("select ll_state, ll_error from DB.DBA.load_list;").stdout.strip()[-300:]
    rows = isql("sparql select count(*) where { graph ?g { ?s ?p ?o } };").stdout.strip().splitlines()
    peak = sc.rss_mb(pid)
    stop(store_dir)
    print(json.dumps({"store": NAME, "version": "7.2.17", "file": name, "load_seconds": round(seconds, 1), "load_cpu_seconds": round(cpu, 1),
                      "disk_bytes": sc.folder_bytes(store_dir), "rss_mb_after_load": peak, "load_list_state": state, "count_line": rows[-3:]}))


def start(store_dir):
    set_threads(store_dir, sc.threads())
    pid = boot(store_dir)
    sc.wait_for("http://localhost:%d/sparql" % HTTP_PORT)
    print(json.dumps({"store": NAME, "pid": pid, "http_port": HTTP_PORT, "NumberOfBuffers": 1360000}))


def stop(store_dir):
    if sc.pid_on_port(SQL_PORT) and os.path.exists(ISQL):
        try:
            isql("checkpoint; shutdown;", timeout=60)
        except Exception:
            pass
    sc.stop_port(SQL_PORT)
    sc.stop_port(HTTP_PORT)


def one(store_dir):
    try:
        system = json.load(open(os.path.join(store_dir, "system_graphs.json")))
    except OSError:
        system = []
    pragma = "".join("define input:default-graph-exclude <%s> define input:named-graph-exclude <%s> " % (g, g) for g in system)
    sc.run_queries("http://localhost:%d/sparql" % HTTP_PORT, True, "*/*", {"format": "text/tab-separated-values"}, HTTP_PORT,
                   transform=lambda q: q if "GRAPH <" in q else pragma + q)


def http(store_dir):
    try:
        system = json.load(open(os.path.join(store_dir, "system_graphs.json")))
    except OSError:
        system = []
    pragma = "".join("define input:default-graph-exclude <%s> define input:named-graph-exclude <%s> " % (g, g) for g in system)
    sc.run_json("http://localhost:%d/sparql" % HTTP_PORT, HTTP_PORT, transform=lambda q: q if "GRAPH <" in q else pragma + q,
                extra={"format": sc.JSON}, accept="*/*")


if __name__ == "__main__":
    {"load": load, "start": start, "stop": stop, "one": one, "http": http}[sys.argv[1]](*sys.argv[2:])
