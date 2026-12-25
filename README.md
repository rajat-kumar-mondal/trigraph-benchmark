<!-- Copyright (c) 2026 Rajat Kumar Mondal. SPDX-License-Identifier: AGPL-3.0-or-later -->
# TriGraph benchmark: WGPB, timed by IGUANA

These are the files behind the benchmark table in the README of
[TriGraph](https://github.com/rajat-kumar-mondal/trigraph): what IGUANA wrote during the run, which
answers were right, and the scripts that made the run. With them the table can be worked out again, and the run
can be read line by line.

The run was made on 2026-12-15 with TriGraph 0.2.31 and nine other stores.

## The table, worked out again

```bash
python3 table.py
```

It needs Python 3.9 or newer and nothing else. It reads only the files in `results/` and prints this:

| Store | Version | Right answers of 85 | Shortest time on | Within 1.5 times of the shortest | Median time, ms | Query mixes per hour | Queries per second, average |
|---|---|---|---|---|---|---|---|
| TriGraph | 0.2.31 | 85 | 62 | 79 | 0.62 | 27,700 | 1,466 |
| MillenniumDB | 1.0.0 | 85 | 14 | 43 | 1.09 | 17,985 | 998 |
| Virtuoso | 7.2.17 | 85 | 5 | 17 | 2.72 | 1,589 | 530 |
| Fluree | 4.2.7 | 83 | 4 | 12 | 3.34 | 2,500 | 448 |
| qEndpoint | 2.5.4 | 85 | 0 | 0 | 3.37 | 2,836 | 286 |
| QLever | 0.6.0 | 85 | 0 | 1 | 9.65 | 3,923 | 119 |
| Jena | 6.2.0 | 85 | 0 | 0 | 12.9 | 408 | 107 |
| RDF4J | 6.1.0 | 85 | 0 | 0 | 15.6 | 388 | 76 |
| Blazegraph | 2.1.6 RC | 85 | 0 | 0 | 20.5 | 777 | 48 |
| Oxigraph | 0.5.13 | 85 | 0 | 0 | 29.7 | 123 | 59 |

The versions are not in the result files; the script prints the other columns. It also prints the table of the
session with one thread for each store, and on which queries TriGraph does not have the shortest time.

How each number is made:

- A query's time in a session is the middle of the ten passes IGUANA recorded for it. Over the three sessions with
  all cores it is the middle of those three.
- A store has the shortest time on a query when no store with a right answer has a lower time.
- The median time is the middle of a store's 85 query times.
- Query mixes per hour and average queries per second are IGUANA's own figures (`worker-summary.csv`), each the
  middle of the three sessions. A query mix is the 85 queries asked once each.

## What is in this folder

| Path | What it holds |
|---|---|
| `table.py` | Works out the table from `results/`. |
| `results/iguana/RUN/STORE/` | What IGUANA 4.1.1 wrote for each store in each session: its configuration (`suite.yml`), the order of the queries (`query-order.txt`), its log, and its result files. `each-execution-worker-0.csv` has every single time. |
| `results/answers.csv` | For each query and store: the number of rows the store gave, the number taken as right, and whether the answer counts as right. |
| `results/run.log` | The log of the run: when each step began, the load of the machine and its busiest programs at that moment. |
| `run/` | The scripts of the run, the 85 queries, and for each store the file that loads and starts it (`run/adapters/`). |

The four runs are `wgpb4-iguana-s1`, `-s2` and `-s3` (all cores) and `wgpb4-iguana-t1` (one thread for each
store). The folder `trigraph2` is TriGraph: that is the name of its file in `run/adapters/`.

In `each-execution-worker-0.csv`, `queryID` is a place in `query-order.txt`, counted from 0.

## How the run was made

| Part of the run | How it was |
|---|---|
| Benchmark | The Wikidata Graph Pattern Benchmark (Hogan, Riveros, Rojas, Soto, ISWC 2019), [Zenodo record 4035223](https://doi.org/10.5281/zenodo.4035223). |
| Data | Its Wikidata file, 81,469,120 different triples. 25 lines that are not valid N-Triples were taken out first (`run/data/check_nt.py`). Every store loaded the same file. |
| Queries | 85 of its 850: lines 11 to 15 of each of its 17 query files (`run/queries/make_wgpb.py`). Each is a join of 2 to 4 triple patterns that ends in LIMIT 1000. |
| Harness | [IGUANA 4.1.1](https://github.com/dice-group/IGUANA) (Conrads and others, ISWC 2017), the released `iguana.jar`, on OpenJDK 21. |
| Timing | One client. A pass asks every query once, in one shuffled order. One pass is not recorded, then ten are. A query over 30 seconds would be stopped; none was. IGUANA does not read the answers (`parseResults: false`, as its documentation advises for timing). |
| Order | The order of the stores and of the queries is shuffled anew for each session (seeds 1, 2, 3, and 4 for the one-thread session). |
| Machine | Mac Studio, Apple M2 Max, 12 cores, 64 GB, macOS 15.2. |

`run/bench_wgpb4.sh` is the whole run. For each session it starts one store, lets `run/iguana_session.py` write
IGUANA's configuration and call IGUANA, stops the store, and goes on to the next. Each store's server is started
new for each session.

Before each IGUANA session, the same stores answered the same queries once more through `run/run10.py`. That
script keeps every answer, and `results/answers.csv` comes from it.

### Settings of the stores

Each store runs with its own defaults, with these exceptions. The first lines of each file in `run/adapters/`
give the settings in full.

- **Memory.** Stores that have a memory setting were given 16 GB: a Java heap of 16 GB (Jena, RDF4J, Blazegraph,
  qEndpoint), 16 GB for queries in QLever, buffers for 16 GB in Virtuoso and in MillenniumDB, and 16 GB for
  Fluree's import. TriGraph's own default is a limit of 16 GB for one query.
- **QLever's result cache is switched off,** so that a query asked again is worked out again.
- **The default graph is every graph,** set so in Oxigraph and Fluree. Virtuoso reads every graph without a
  setting; its own system graphs are left out.
- **One thread.** In the one-thread session each store is limited in the way its file says. For some stores this
  may not cover every thread.

### When each store was loaded

Seven stores answered from databases loaded on 2026-12-10 from the same file. Oxigraph, Fluree and TriGraph were
loaded anew on the day of the run. For Oxigraph and Fluree the reason is that this project had set them up wrongly
before: Oxigraph had not been optimized after its bulk load, and Fluree had taken in only a part of the file. Both
setups were corrected for this run, and the log calls them "corrected adapters".

### Right and wrong answers

An answer counts as right when it has the number of rows that most stores give. The rows themselves are not
compared in `answers.csv`: without ORDER BY, any 1,000 of the true rows are a right answer to a query that ends in
LIMIT 1000, so two right stores can give different rows.

Fluree gave no row on two queries (`wgpb-S2-11`, `wgpb-S2-13`) where the nine other stores gave one. Every other
answer of every store has the same number of rows in all four sessions.

## What is not here

- **The times of this project's own harness.** `run/run10.py` also takes times. They are not published; the table
  rests on IGUANA's times only.
- **Loading time, size on disk and memory.** IGUANA does not measure them.
- **The data file and the programs of the stores.** The data is at Zenodo. Each store comes from its own project,
  in the version of the table.
- **TriGraph as a package.** It is at [github.com/rajat-kumar-mondal/trigraph](https://github.com/rajat-kumar-mondal/trigraph),
  as version 0.2.31. After the run, licence
  lines, texts, a few error messages and the `example` command with its data were added to it. Nothing that
  answers a query was changed.
- **`PROTOCOL.md`.** Comments in the scripts name it. It is this project's working note on the terms of its runs.
  The terms that hold for this run are the ones on this page.

## What this does not show

- It is one benchmark on one machine, and one kind of query.
- The stores were set up, and the run was made, by this project. Nobody from the other projects has looked at
  their setups. Two of them were wrong before this run, as said above.
- The machine was in use during the run, by a browser and the screen. The log shows it. That falls on every
  store alike, and the order of the stores is shuffled in each session.
- These 85 queries were not known while TriGraph was built, but the benchmark's 17 join shapes were. Two earlier
  runs, with other queries of this benchmark on the same data, were made while TriGraph was built, and what the
  first one showed was used to make the engine faster.
- Each query is asked eleven times. TriGraph works it out each time, and QLever's result cache was off. What the
  caches of the other stores gave them was not measured.
- Newer versions of the other stores may exist.

## To make the run again

Nothing here has been run on another machine, and the scripts use tools as macOS has them (`ps`, `sysctl`,
`lsof`, `split`, `caffeinate`).

1. Fetch the data and the queries from Zenodo, take out the invalid lines with `run/data/check_nt.py`, and make
   the 85 queries with `run/queries/make_wgpb.py` (the file made is also here: `run/queries/wgpb-85c.jsonl`).
2. Install the nine other stores in the versions of the table, each under `stores/NAME/`. How each was fetched
   and built is not written as a script; the first lines of each file in `run/adapters/` say what it expects.
3. Install TriGraph, and put `iguana.jar` of IGUANA 4.1.1 into `tools/iguana/`.
4. Run `bench_wgpb4.sh`. It expects the content of `run/` in `~/trigraph/benchmark` and TriGraph's source in the
   folder it names. It takes about 4 hours 15 minutes. Its last two lines call `report10.py`, which writes this
   project's own report and is not here.

The times will not be the same to the digit. What should hold again: the number of rows of every answer, and
about how the stores stand to each other.

Three things differ between the scripts here and the ones that ran: each has a copyright line at its top, the
folder path of the machine's user is written as `HOME/trigraph`, and one line for a store that took no part in
this run is taken out of `iguana_session.py`. The copies here were not run again after that.

## Use of AI

The scripts were written, and the stores were set up and run, with an AI assistant (Claude by Anthropic, through
Claude Code) at my direction. I checked the setup and the results myself.

## Author and licence

Rajat Kumar Mondal (rajatmondal925@gmail.com). Copyright (c) 2026 Rajat Kumar Mondal.

| Part | Terms |
|---|---|
| The scripts (`run/`, `table.py`) | Free software under the GNU Affero General Public License, version 3 or later ([`LICENSE`](LICENSE)), with no warranty. |
| The results (`results/`) and this page | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/): use them for anything, and name the source. |
| The 85 queries (`run/queries/wgpb-85c.jsonl`) | Not mine. They are from the Wikidata Graph Pattern Benchmark by Aidan Hogan, Cristian Riveros, Carlos Rojas and Adrián Soto ([Zenodo record 4035223](https://doi.org/10.5281/zenodo.4035223)), under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Changed: 85 of the 850 were taken, and each got a name and the name of its shape. The text of a query is as it was. |
