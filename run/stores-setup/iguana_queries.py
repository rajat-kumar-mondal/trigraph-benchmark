# Copyright (c) 2026 Rajat Kumar Mondal. SPDX-License-Identifier: AGPL-3.0-or-later
"""iguana_queries.py QUERIES.jsonl OUT_FOLDER [fluree|virtuoso VIRTUOSO_STORE_DIR]

Write the queries of a harness query file as one file each, for IGUANA's "folder" format. The files sort in the
order of the query file (IGUANA reads a folder sorted by name), and a list of names is written beside the folder
(OUT_FOLDER.ids.txt), because IGUANA numbers queries and does not keep their names.

Without a third argument the text of a query is written unchanged. Two stores need the same lines in front of a
query that this harness's own adapters put there, and nothing else:
  fluree     the line "# PRAGMA union-default-graph: true" (adapters/fluree_adapter.py)
  virtuoso   the "define input:..." lines that leave out Virtuoso's own system graphs (adapters/virtuoso_adapter.py)
Prints counts only, never a query.
"""
import json
import os
import shutil
import sys


def main():
    source, out = sys.argv[1], sys.argv[2].rstrip("/")
    kind = sys.argv[3] if len(sys.argv) > 3 else ""
    front = ""
    if kind == "fluree":
        front = "# PRAGMA union-default-graph: true\n"
    elif kind == "virtuoso":
        try:
            system = json.load(open(os.path.join(sys.argv[4], "system_graphs.json")))
        except OSError:
            system = []
        front = "".join("define input:default-graph-exclude <%s> define input:named-graph-exclude <%s> " % (g, g) for g in system)
    elif kind:
        raise SystemExit("unknown kind: " + kind)
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out)
    ids = []
    for n, line in enumerate(open(source)):
        q = json.loads(line)
        ids.append(q["id"])
        with open(os.path.join(out, "q%04d.rq" % n), "w") as f:
            f.write(front + q["sparql"])
    open(out + ".ids.txt", "w").write("\n".join(ids) + "\n")
    print("wrote %d queries to %s (%s)" % (len(ids), out, kind or "unchanged"))


if __name__ == "__main__":
    main()
