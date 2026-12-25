# Copyright (c) 2026 Rajat Kumar Mondal. SPDX-License-Identifier: AGPL-3.0-or-later
"""RDF4J over HTTP, through the official rdf4j-server.war (from the RDF4J 6.1.0 SDK) in Apache Tomcat 11.0.29. Harness v10.

    python rdf4j_http_adapter.py start STORE_DIR     start Tomcat on port 8080 with STORE_DIR as a repository
    python rdf4j_http_adapter.py http  STORE_DIR     run {"sparql","repeats","hash"} from stdin over HTTP
    python rdf4j_http_adapter.py stop  STORE_DIR

Load with rdf4j_adapter.py load: it writes a NativeStore with RDF4J's default indexes (spoc,posc). That folder becomes
the repository: it is linked into the server's data folder, and a config.ttl with the same NativeStore settings is
written next to the data. Settings: Java 25, -Xmx16g (the 16 GB allowance of PROTOCOL.md), everything else default.
The default graph of a query is every graph, which is RDF4J's own default.
One-thread mode: -XX:ActiveProcessorCount=1.
"""
import json
import os
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import server_common as sc  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
STORES = os.path.abspath(os.path.join(HERE, "..", "stores"))
JAVA_HOME = os.path.join(STORES, "jdk25", "jdk-25.0.5+8", "Contents", "Home")
TOMCAT = os.path.join(STORES, "tomcat", "apache-tomcat-11.0.29")
WAR = os.path.join(STORES, "rdf4j", "eclipse-rdf4j-6.1.0", "war", "rdf4j-server.war")
APPDATA = os.path.join(STORES, "rdf4j", "server-appdata")
PORT = 8080
NAME = "rdf4j"
HEAP = "-Xmx16g"
CONFIG = """@prefix rep: <http://www.openrdf.org/config/repository#> .
@prefix sr: <http://www.openrdf.org/config/repository/sail#> .
@prefix sail: <http://www.openrdf.org/config/sail#> .
@prefix ns: <http://www.openrdf.org/config/sail/native#> .
[] a rep:Repository ;
   rep:repositoryID "%s" ;
   rep:repositoryImpl [
      rep:repositoryType "openrdf:SailRepository" ;
      sr:sailImpl [ sail:sailType "openrdf:NativeStore" ; ns:tripleIndexes "spoc,posc" ]
   ] .
"""


def repo_id(store_dir):
    return os.path.basename(os.path.abspath(store_dir))


def start(store_dir):
    stop(store_dir)
    store_dir = os.path.abspath(store_dir)
    rid = repo_id(store_dir)
    webapp = os.path.join(TOMCAT, "webapps", "rdf4j-server.war")
    if not os.path.exists(webapp):
        shutil.copy(WAR, webapp)
    repos = os.path.join(APPDATA, "server", "repositories")
    os.makedirs(repos, exist_ok=True)
    link = os.path.join(repos, rid)
    if os.path.islink(link) or os.path.exists(link):
        os.remove(link)
    os.symlink(store_dir, link)
    open(os.path.join(store_dir, "config.ttl"), "w").write(CONFIG % rid)
    opts = HEAP + " -Dorg.eclipse.rdf4j.appdata.basedir=" + APPDATA
    if sc.threads() == 1:
        opts += " -XX:ActiveProcessorCount=1"
    env = dict(os.environ, JAVA_HOME=JAVA_HOME, CATALINA_HOME=TOMCAT, CATALINA_BASE=TOMCAT, CATALINA_OPTS=opts)
    log = open(store_dir + ".server.log", "w")
    subprocess.Popen([os.path.join(TOMCAT, "bin", "catalina.sh"), "run"], env=env, stdout=log, stderr=log, start_new_session=True)
    url = "http://127.0.0.1:%d/rdf4j-server/repositories/%s?query=ASK%%7B%%7D" % (PORT, rid)
    if not sc.wait_for(url, 300):
        raise SystemExit("Tomcat with rdf4j-server did not start, see " + log.name)
    print(json.dumps({"store": NAME, "pid": sc.pid_on_port(PORT), "port": PORT, "repository": rid, "catalina_opts": opts}))


def stop(store_dir):
    sc.stop_port(PORT)


def http(store_dir):
    sc.run_json("http://127.0.0.1:%d/rdf4j-server/repositories/%s" % (PORT, repo_id(store_dir)), PORT)


if __name__ == "__main__":
    {"start": start, "stop": stop, "http": http}[sys.argv[1]](*sys.argv[2:])
