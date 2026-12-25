#!/bin/sh
# Copyright (c) 2026 Rajat Kumar Mondal. SPDX-License-Identifier: AGPL-3.0-or-later
# The fourth WGPB run, 2026-12-15 (PROTOCOL.md, entry "a fourth WGPB run"): the third run again with two stores set
# up correctly and with a second timing by a public harness. Oxigraph is loaded anew and optimized, Fluree is loaded anew from a folder of pieces (both through
# their corrected adapters), TriGraph 0.2.31 (frozen build 0b7ed92c) loads again; the other seven stores answer from
# their databases of 2026-12-10. Same 85 queries as the third run (queries/wgpb-85c.jsonl), limit 30 s for one run.
# Run from benchmark/:
#     nohup caffeinate -i -s sh bench_wgpb4.sh > results/bench-wgpb4.out 2>&1 &
# Nothing in any store is changed during this run. Problems are written down only.
# What differs from bench_wgpb3.sh:
# - the tag, and the stores that load (oxigraph fluree trigraph2); the databases the third run used are moved
#   aside first, not deleted;
# - the hashes of the two corrected adapters are written to the log;
# - the wait: first 10 minutes of rest, then up to 5 minutes until the one-minute load is below 1.5, then the session
#   starts at once, and the load and the busiest processes are written at that moment (the third run waited first
#   and rested after, so the load it wrote down was 10 minutes old when a session began);
# - after each session of our harness the same stores and queries are timed a second time by IGUANA 4.1.1, a public
#   benchmark runner (iguana_session.py says what it does and what IGUANA does), with the same seed;
# - the photo analysis service of macOS, which came back during the third run, is paused (STOP) for the length of
#   the run and let go on (CONT) at its end.
cd ~/trigraph/benchmark
ulimit -n 65536
P=/Library/Frameworks/Python.framework/Versions/3.14/bin/python3
export TRIGRAPH2_HOME=$HOME/trigraph/trigraph-0.2.31
TAG=wgpb4
LIMIT=30
DATA=$PWD/data/wgpb/wikidata-wcg-filtered.valid.nt
Q=queries/wgpb-85c.jsonl
DB=wgpb
STORES="oxigraph jena qlever virtuoso rdf4j fluree millenniumdb qendpoint blazegraph trigraph2"
LOG=results/bench-$TAG.log
step() { echo "$(date '+%F %T') $*" >> $LOG; }
step "start, open file limit $(ulimit -n), limit $LIMIT s, trigraph2 home $TRIGRAPH2_HOME, source $(cd $TRIGRAPH2_HOME && cat src/*.rs src/eval/*.rs src/builder/*.rs python/trigraph/*.py Cargo.toml | shasum -a 256 | cut -c1-16), wheel $(shasum -a 256 $TRIGRAPH2_HOME/wheel/*.whl | cut -c1-16), version $($TRIGRAPH2_HOME/.venv/bin/python -c 'import trigraph; print(trigraph.__version__, "threads", trigraph.threads(), "default memory MB", trigraph.default_memory_mb())')"
step "harness: $(shasum -a 256 run10.py adapters/server_common.py adapters/trigraph2_adapter.py report10.py load_all.py canonical.py | cut -c1-12 | tr '\n' ' ')"
step "corrected adapters: $(shasum -a 256 adapters/oxigraph_http_adapter.py adapters/fluree_adapter.py | cut -c1-12 | tr '\n' ' ')"
step "IGUANA: jar $(shasum -a 256 tools/iguana/iguana.jar | cut -c1-16), iguana_session.py $(shasum -a 256 iguana_session.py | cut -c1-12), $($PWD/stores/jena/jdk-21.0.13+9/Contents/Home/bin/java -version 2>&1 | head -1)"
step "queries: $(shasum -a 256 $Q | cut -c1-16) $Q, $(wc -l < $Q | tr -d ' ') queries"
step "data: $(shasum -a 256 $DATA | cut -c1-16) $DATA"
step "machine: $(sysctl -n machdep.cpu.brand_string), $(sysctl -n hw.ncpu) cores, $(($(sysctl -n hw.memsize) / 1073741824)) GB, macOS $(sw_vers -productVersion), load $(sysctl -n vm.loadavg)"

busiest() { ps -Ao pcpu,rss,comm -r | sed -n 2,5p | awk '{n=split($3,a,"/"); printf "%s%% %d MB %s; ", $1, $2/1024, a[n]}'; }
pkill -STOP -f "MediaAnalysis.framework/Versions/A/mediaanalysisd"; pkill -STOP -f mediaanalysisd-access
step "photo analysis service paused (STOP) for the run"

# The databases the third run used are kept, not deleted (load_all.py removes what stands in the place).
keep() {   # keep STORE FOLDER
  if [ -e stores/$1/db/$DB ] && [ ! -e stores/$1/$2/$DB ]; then
    mkdir -p stores/$1/$2 && mv stores/$1/db/$DB stores/$1/$2/$DB
    [ -e stores/$1/db/$DB.load.log ] && mv stores/$1/db/$DB.load.log stores/$1/db/$DB.server.log stores/$1/$2/ 2>/dev/null
    step "the database of $1 from the third run is moved to stores/$1/$2/$DB"
  fi
}
keep oxigraph db-wgpb3
keep fluree db-wgpb3
keep trigraph2 db-wgpb3

step "busiest: $(busiest)"
step "load start"
# LOAD_STORES: the stores still to load when the loads are taken up again after a stop (the others keep the
# database they loaded from the same file). RDF4J loads with its IRI syntax check off (see adapters/java/Rdf4jBench.java).
export RDF4J_NO_IRI_CHECK=1
step "loading: ${LOAD_STORES:-oxigraph fluree trigraph2}"
$P -B load_all.py results/loads-$TAG.jsonl $DATA $DB 4 ${LOAD_STORES:-oxigraph fluree trigraph2} >> results/bench-$TAG.out 2>&1
step "load done"

args=""
for s in $STORES; do
  if [ ! -e stores/$s/db/$DB ]; then step "skip $s: no database"; continue; fi
  if grep "\"store\": \"$s\", \"db\": \"$DB\"" results/loads-$TAG.jsonl | tail -1 | grep -qE '"error"|"timeout_hours"'; then
    step "skip $s: load failed"; continue
  fi
  args="$args $s:stores/$s/db/$DB"
done
step "stores in the sessions:$args"

quiet() {
  n=0
  while [ $n -lt 10 ]; do
    l=$(sysctl -n vm.loadavg | awk '{print $2}')
    if [ "$(echo "$l < 1.5" | bc)" = 1 ]; then step "quiet: load $l"; return; fi
    n=$((n + 1)); sleep 30
  done
  step "not quiet after 5 minutes: load $(sysctl -n vm.loadavg); going on, the state is recorded"
}

iguana() {   # iguana SEED NAME [--threads 1]: the same stores and queries, timed by IGUANA
  seed=$1; name=$2; shift 2
  step "rest 10 min before IGUANA session $name"
  sleep 600
  quiet
  step "IGUANA session $name start, load $(sysctl -n vm.loadavg), busiest: $(busiest)"
  $P -B iguana_session.py $TAG-iguana-$name $args --queries $Q --seed $seed --timeout $LIMIT --passes 10 --warm 1 "$@" >> results/bench-$TAG.out 2>&1
  step "IGUANA session $name done"
  step "IGUANA-$name-DONE"
}

for seed in 1 2 3; do
  step "rest 10 min before session $seed"
  sleep 600
  quiet
  step "session $seed start, load $(sysctl -n vm.loadavg), busiest: $(busiest)"
  $P -B run10.py $TAG-s$seed wgpb $args --queries $Q --seed $seed --session $seed --timeout $LIMIT >> results/bench-$TAG.out 2>&1
  step "session $seed done"
  step "SESSION-$seed-DONE"
  iguana $seed s$seed
done
step "rest 10 min before the one-thread session"
sleep 600
quiet
step "one-thread session start, load $(sysctl -n vm.loadavg), busiest: $(busiest)"
$P -B run10.py $TAG-t1 wgpb $args --queries $Q --seed 4 --session 4 --threads 1 --timeout $LIMIT >> results/bench-$TAG.out 2>&1
step "one-thread session done"
iguana 4 t1 --threads 1
pkill -CONT -f "MediaAnalysis.framework/Versions/A/mediaanalysisd"; pkill -CONT -f mediaanalysisd-access
step "photo analysis service let go on (CONT)"
$P report10.py results/$TAG-s1.jsonl results/$TAG-s2.jsonl results/$TAG-s3.jsonl > results/$TAG-report.md 2>> results/bench-$TAG.out
$P report10.py results/$TAG-t1.jsonl > results/$TAG-t1-report.md 2>> results/bench-$TAG.out
step "reports written"
step "BENCH-DONE"
