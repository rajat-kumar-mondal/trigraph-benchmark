# Copyright (c) 2026 Rajat Kumar Mondal. SPDX-License-Identifier: AGPL-3.0-or-later
"""Make queries/wgpb-85.jsonl from the published WGPB query archive (zenodo.org record 4035223, wgpb-queries.zip).

    python3 -I queries/make_wgpb.py data/wgpb/download/wgpb-queries.zip queries/wgpb-85.jsonl [FIRST] [COUNT]

The archive has 17 files, one for each join shape, with 50 queries each, one on a line. Taken: the first 5 lines of
each file, the files in the order of their names. This rule was fixed before any query was read. The text of a query
is not changed in any way. The script prints counts only, never a query.

FIRST and COUNT (default 1 and 5) take other lines: 6 and 5 give lines 6 to 10 of each file, the queries of the
second run (PROTOCOL.md, 2026-12-11). A query's name carries its line number.
"""
import collections
import hashlib
import json
import sys
import zipfile

first_line = int(sys.argv[3]) if len(sys.argv) > 3 else 1
count = int(sys.argv[4]) if len(sys.argv) > 4 else 5
z = zipfile.ZipFile(sys.argv[1])
names = sorted(n for n in z.namelist() if n.endswith(".txt"))
out, facts = [], collections.Counter()
for n in names:
    shape = n.rsplit("/", 1)[-1][:-4]
    lines = [l.strip() for l in z.read(n).decode("utf-8").splitlines() if l.strip()]
    for k, text in enumerate(lines[first_line - 1:first_line - 1 + count], first_line):
        out.append({"id": "wgpb-%s-%d" % (shape, k), "group": shape, "sparql": text})
        facts["with PREFIX"] += "PREFIX" in text.upper()
        facts["with full IRIs"] += "<http" in text
        facts["ending in LIMIT 1000"] += text.upper().endswith("LIMIT 1000")
        facts["SELECT"] += text.upper().startswith("SELECT")
        for word in ("FILTER", "OPTIONAL", "UNION", "ORDER BY", "DISTINCT", "GRAPH"):
            facts["with " + word] += word in text.upper()
with open(sys.argv[2], "w") as f:
    for q in out:
        f.write(json.dumps(q) + "\n")
print("files", len(names), [n.rsplit("/", 1)[-1][:-4] for n in names])
print("queries", len(out), dict(facts))
print("sha256", hashlib.sha256(open(sys.argv[2], "rb").read()).hexdigest())
