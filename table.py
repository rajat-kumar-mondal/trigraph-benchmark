#!/usr/bin/env python3
# Copyright (c) 2026 Rajat Kumar Mondal. SPDX-License-Identifier: AGPL-3.0-or-later
"""table.py: the benchmark table of TriGraph's README, worked out again from the files in results/.

    python3 table.py

It reads only:
- results/iguana/RUN/STORE/: the files IGUANA 4.1.1 wrote (every single time, and its own summary figures);
- results/answers.csv: which store answered which query right (a check by this project; IGUANA does not look at
  answers).

How a number is made:
- A query's time in a session is the middle (median) of the passes IGUANA recorded for it. Over the three
  sessions with all cores it is the middle of those three.
- A store has the shortest time on a query when no store with a right answer has a lower time. A wrong answer is
  never counted.
- Query mixes per hour (QMPH) and average queries per second (AvgQPS) are IGUANA's own figures from
  worker-summary.csv; the middle of the three sessions is shown.
It needs Python 3.9 or newer and nothing else.
"""
import collections
import csv
import glob
import os
import re
import statistics

HERE = os.path.dirname(os.path.abspath(__file__))
RUNS = os.path.join(HERE, "results", "iguana")
ALL_CORES = ["wgpb4-iguana-s1", "wgpb4-iguana-s2", "wgpb4-iguana-s3"]
ONE_THREAD = "wgpb4-iguana-t1"
LIMIT_MS = 30000.0
NAMES = {"trigraph2": "TriGraph", "millenniumdb": "MillenniumDB", "virtuoso": "Virtuoso", "fluree": "Fluree",
         "qendpoint": "qEndpoint", "qlever": "QLever", "jena": "Jena", "rdf4j": "RDF4J", "blazegraph": "Blazegraph",
         "oxigraph": "Oxigraph"}


def ms_of(iso):                                     # PT0.000507291S, PT1M2.5S
    m = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:([\d.]+)S)?", iso)
    return (int(m.group(1) or 0) * 3600 + int(m.group(2) or 0) * 60 + float(m.group(3) or 0)) * 1000


def one(pattern):
    found = glob.glob(pattern)
    if len(found) != 1:
        raise SystemExit("expected one file for %s, found %d" % (pattern, len(found)))
    return found[0]


def session(run):
    """(store, query) -> middle time in ms of the recorded passes; and store -> IGUANA's own summary row."""
    times, own = {}, {}
    for folder in sorted(glob.glob(os.path.join(RUNS, run, "*"))):
        store = os.path.basename(folder)
        ids = open(os.path.join(folder, "query-order.txt")).read().split()
        passes = collections.defaultdict(list)
        for r in csv.DictReader(open(one(os.path.join(folder, "results", "*", "task-0", "each-execution-worker-0.csv")))):
            if r["success"] == "true":
                passes[ids[int(r["queryID"])]].append(ms_of(r["time"]))
        for q in ids:
            times[(store, q)] = statistics.median(passes[q]) if passes[q] else LIMIT_MS
        own[store] = next(csv.DictReader(open(one(os.path.join(folder, "results", "*", "task-0", "worker-summary.csv")))))
    return times, own


def show(x):
    return "%.2f" % x if x < 10 else "%.1f" % x if x < 100 else "{:,.0f}".format(x)


def table(sessions, wrong, stores, ids):
    time = {k: statistics.median(s[k] for s in sessions) for k in sessions[0]}
    best = {q: min(time[(s, q)] for s in stores if (s, q) not in wrong) for q in ids}
    rows = []
    for s in stores:
        mine = [q for q in ids if (s, q) not in wrong]
        rows.append((s, len(mine), sum(1 for q in mine if time[(s, q)] <= best[q] * 1.0000001),
                     sum(1 for q in mine if time[(s, q)] / best[q] <= 1.5), statistics.median(time[(s, q)] for q in mine)))
    return time, best, sorted(rows, key=lambda r: (-r[2], r[4]))


def main():
    wrong, ids = set(), []
    for r in csv.DictReader(open(os.path.join(HERE, "results", "answers.csv"))):
        if r["query"] not in ids:
            ids.append(r["query"])
        if r["right"] != "yes":
            wrong.add((r["store"], r["query"]))
    read = [session(run) for run in ALL_CORES]
    stores = sorted({s for s, _ in read[0][0]})
    time, best, rows = table([t for t, _ in read], wrong, stores, ids)
    print("All cores, three sessions, %d queries\n" % len(ids))
    print("| Store | Right answers of %d | Shortest time on | Within 1.5 times of the shortest | Median time, ms | "
          "Query mixes per hour | Queries per second, average |" % len(ids))
    print("|---|---|---|---|---|---|---|")
    for s, right, first, near, median in rows:
        qmph = statistics.median(float(own[s]["QMPH"]) for _, own in read)
        qps = statistics.median(float(own[s]["AvgQPS"]) for _, own in read)
        print("| %s | %d | %d | %d | %s | %s | %s |" % (NAMES.get(s, s), right, first, near, show(median),
                                                    "{:,.0f}".format(qmph), "{:,.0f}".format(qps)))
    t = "trigraph2"
    lost = [q for q in ids if time[(t, q)] > best[q] * 1.0000001]
    who = collections.Counter(min((s for s in stores if (s, q) not in wrong), key=lambda s: time[(s, q)]) for q in lost)
    ratios = [time[(t, q)] / best[q] for q in lost]
    print("\nTriGraph does not have the shortest time on %d of %d queries: %s." % (
        len(lost), len(ids), ", ".join("%s on %d" % (NAMES.get(s, s), n) for s, n in who.most_common())))
    print("On %d of them the other store is faster by 1.25 times or more; at the worst by %.1f times." % (
        sum(1 for r in ratios if r >= 1.25), max(ratios)))
    _, _, rows1 = table([session(ONE_THREAD)[0]], wrong, stores, ids)
    print("\nOne thread for each store, one session\n")
    print("| Store | Right answers of %d | Shortest time on | Within 1.5 times of the shortest | Median time, ms |" % len(ids))
    print("|---|---|---|---|---|")
    for s, right, first, near, median in rows1:
        print("| %s | %d | %d | %d | %s |" % (NAMES.get(s, s), right, first, near, show(median)))


if __name__ == "__main__":
    main()
