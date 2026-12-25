# Copyright (c) 2026 Rajat Kumar Mondal. SPDX-License-Identifier: AGPL-3.0-or-later
"""Take out of an N-Triples file the lines a strict parser refuses, so that every store can load the same file.

    stores/oxigraph/venv/bin/python data/check_nt.py IN.nt OUT.nt REJECTED.nt [PROCESSES]

The judge is the N-Triples parser of Oxigraph (pyoxigraph), which follows the RDF 1.1 rules for IRIs and literals
strictly. A line it refuses is written to REJECTED.nt with nothing changed; every other line goes to OUT.nt in the
order of the input. No line is rewritten. The file is cut into pieces at line ends and the pieces are checked by
several processes; a piece is first parsed whole, and only when that fails line by line.
"""
import io
import json
import multiprocessing as mp
import os
import sys

import pyoxigraph as ox

PIECE = 64 << 20


def fine(data):
    try:
        for _ in ox.parse(input=io.BytesIO(data), format=ox.RdfFormat.N_TRIPLES):
            pass
        return True
    except Exception:  # noqa: BLE001
        return False


def check(job):
    path, start, end, out, rej = job
    kept = bad = 0
    with open(path, "rb") as f, open(out, "wb") as o, open(rej, "wb") as r:
        f.seek(start)
        lines = f.read(end - start).splitlines(keepends=True)
        for a in range(0, len(lines), 20000):
            block = lines[a:a + 20000]
            data = b"".join(block)
            if fine(data):
                o.write(data)
                kept += len(block)
                continue
            for line in block:
                if fine(line):
                    o.write(line)
                    kept += 1
                else:
                    r.write(line)
                    bad += 1
    return kept, bad


if __name__ == "__main__":
    src, out, rej = sys.argv[1:4]
    procs = int(sys.argv[4]) if len(sys.argv) > 4 else 10
    size = os.path.getsize(src)
    cuts = [0]
    with open(src, "rb") as f:
        while cuts[-1] < size:
            f.seek(min(cuts[-1] + PIECE, size))
            f.readline()
            cuts.append(min(f.tell(), size))
    jobs = [(src, a, b, "%s.part%05d" % (out, i), "%s.part%05d" % (rej, i)) for i, (a, b) in enumerate(zip(cuts, cuts[1:]))]
    with mp.Pool(procs) as pool:
        counts = pool.map(check, jobs)
    for target, k in ((out, 3), (rej, 4)):
        with open(target, "wb") as t:
            for j in jobs:
                with open(j[k], "rb") as p:
                    while True:
                        b = p.read(8 << 20)
                        if not b:
                            break
                        t.write(b)
                os.remove(j[k])
    print(json.dumps({"lines_kept": sum(c[0] for c in counts), "lines_rejected": sum(c[1] for c in counts), "pieces": len(jobs)}))
